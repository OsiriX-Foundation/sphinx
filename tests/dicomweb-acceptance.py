#!/usr/bin/env python3
"""Exercise the gateway and inject failures in the disposable local Silo stack."""

from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import ssl
import subprocess
import sys
from urllib.parse import urlencode

from pydicom import dcmread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import demo
from interop import stow_multipart
from s3_verify import verify_s3

ris = runpy.run_path(str(ROOT / "scripts/ris-demo.py"))
ohif = runpy.run_path(str(ROOT / "scripts/ohif-smoke.py"))
COMPOSE = ["docker", "compose"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def compose(*args):
    subprocess.run([*COMPOSE, *args], check=True, timeout=250)


def disposable_stack():
    config = json.loads(subprocess.check_output([*COMPOSE, "config", "--format", "json"], timeout=20))
    services = config["services"]
    archive = services.get("arc", {})
    storage = services.get("storage-init", {}).get("environment", {})
    require(config.get("name") == "sphinx-dicomweb-test" and
            os.environ.get("SPHINX_S3_BACKEND") == "silo" and "s3" in services and
            storage.get("SPHINX_S3_ENDPOINT", "http://s3:9000") == "http://s3:9000" and
            storage.get("SPHINX_S3_BACKEND", "silo") == "silo" and
            {"karnak", "ohif", "dicomweb"} <= services.keys(),
            "Use the documented disposable local Silo project with Karnak and OHIF")
    require(services["dicomweb"]["environment"]["SPHINX_DICOMWEB_MAX_BODY"] == "1m",
            "Set SPHINX_DICOMWEB_MAX_BODY=1m for the request limit test")
    require({(p["host_ip"], int(p["published"]), p["target"]) for p in archive["ports"]} ==
            {("127.0.0.1", demo.HTTP_PORT, 8080), ("127.0.0.1", demo.ARCHIVE_PORT, 11112)},
            "Archive probe ports must match this Compose project")
    port = services["dicomweb"]["ports"][0]
    bound = subprocess.check_output([*COMPOSE, "port", "dicomweb", "8443"], text=True).strip()
    require(bound == f"127.0.0.1:{port['published']}", "Expected the disposable gateway port on loopback")
    return int(port["published"]), int(services["ohif"]["ports"][0]["published"])


def nominal(gateway, viewer):
    run, manifest = ris["prepare"]()
    print(f"Acceptance evidence: {run}", flush=True)
    ris["accept"](gateway, run, manifest)
    ohif["verify"](viewer, manifest)


def multipart(gateway, directory, objects, expected, *, chunked=False):
    directory.mkdir()
    payload, headers = stow_multipart(objects)
    body = (payload[offset:offset + 4096] for offset in range(0, len(payload), 4096)) if chunked else payload
    return ris["capture"](directory, gateway.request("POST", ris["STOW"], body, headers), expected)


def absent(manifest):
    query = urlencode({"StudyInstanceUID": manifest["study"]})
    require(not demo.qido(f"/studies?{query}"), "Rejected or interrupted study was indexed")


def check_boundary(gateway, run, manifest):
    path = ris["STOW"]
    content_type = "multipart/related; type=application/dicom; boundary=broken"
    payload = {"body": b"no multipart boundaries", "headers": {"Content-Type": content_type}}

    def expect(code, label, method="POST", target=path, **kwargs):
        status, headers, _ = gateway.request(method, target, **kwargs)
        require(status == code, f"{label}: expected HTTP {code}, got {status}")
        print(f"{label}: HTTP {status}")
        return headers

    expect(204, "Gateway liveness", "GET", "/healthz", auth=False)
    challenge = expect(401, "Missing authentication", **payload, auth=False)
    require(challenge.get("WWW-Authenticate", "").startswith("Basic "), "Missing Basic challenge")
    expect(401, "Invalid authentication", body=payload["body"], auth=False,
           headers={**payload["headers"], "Authorization": "Basic cmlzOmludmFsaWQ="})
    for method in ("GET", "HEAD", "OPTIONS", "PUT", "DELETE", "PATCH"):
        require(expect(405, f"Unsupported {method}", method).get("Allow") == "POST", "Missing Allow: POST")
    for target in ("/dcm4chee-arc/ui2/", "/management", "/dicomweb/studies/2.25.0",
                   "/dicomweb/studies/", "/dicomweb/%73tudies", "/dicomweb/../dicomweb/studies", "/readyz"):
        expect(404, f"Disallowed {target}", "POST", target, **payload)
    expect(415, "Unsupported content type", headers={"Content-Type": "application/dicom"})
    expect(413, "Request above 1 MiB",
           headers={**payload["headers"], "Content-Length": str(1024 * 1024 + 1)})
    malformed = run / "malformed"
    malformed.mkdir()
    ack = ris["capture"](malformed, gateway.request("POST", path, **payload), manifest["instances"])
    require(ack["http_status"] == 500 and not ack["successful"],
            "Expected the native dcm4chee HTTP 500 for this malformed multipart fixture")

    # Send only the beginning of the first part over authenticated TLS.
    request = (run / "stow.multipart").read_bytes()
    with closing(gateway.connect()) as connection:
        connection.connect()
        sock = connection.sock
        sock.sendall((
            f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{gateway.port}\r\n"
            f"Authorization: {gateway.authorization}\r\nContent-Length: {len(request)}\r\n"
            + (run / "stow-headers.txt").read_text().replace("\n", "\r\n") + "\r\n"
        ).encode() + request[:256])
    absent(manifest)
    print("Interrupted TLS upload: client disconnected before the first full part, study absent")

    # A different trust store must reject the local demonstration certificate.
    trusted = gateway.context
    try:
        gateway.context = ssl.create_default_context()
        try:
            gateway.request("GET", "/healthz", auth=False)
        except ssl.SSLCertVerificationError:
            print("Default CA store rejected the local certificate")
        else:
            raise ValueError("The demonstrator certificate unexpectedly trusted by the default CA store")
    finally:
        gateway.context = trusted


def mixed_and_duplicates(gateway, run, manifest):
    first, second, *_ = demo.files(run / "source")
    good, bad = dcmread(first), dcmread(second)
    instances = manifest["instances"]
    good_uid, bad_uid = str(good.SOPInstanceUID), str(bad.SOPInstanceUID)

    # Keep a valid SOP UID so dcm4chee can associate the refusal with this part.
    del bad.SeriesInstanceUID
    stream = BytesIO()
    bad.save_as(stream, enforce_file_format=True)
    mixed = multipart(gateway, run / "mixed", [first.read_bytes(), stream.getvalue()],
                      {uid: instances[uid] for uid in (good_uid, bad_uid)}, chunked=True)
    require(mixed["http_status"] == 202 and set(mixed["successful"]) == {good_uid} and
            set(mixed["failed"]) == {bad_uid}, "Expected one success and one identified failure")
    require(ris["catalogue"](manifest["study"])["instances"] ==
            [{"sop": good_uid, "series": instances[good_uid]["series"]}], "Mixed request catalogue mismatch")

    expected = {good_uid: instances[good_uid]}
    subset = {"study": manifest["study"], "instances": expected}
    before = verify_s3(run, subset, compose=COMPOSE)
    duplicate = multipart(gateway, run / "duplicate", [first.read_bytes()], expected)
    require(ris["clean_ack"](duplicate), "Identical retransmission did not receive a clean acknowledgement")

    good.PixelData = bytes([good.PixelData[0] ^ 1]) + good.PixelData[1:]
    stream = BytesIO()
    good.save_as(stream, enforce_file_format=True)
    conflict = multipart(gateway, run / "conflict", [stream.getvalue()], expected)
    exported = run / "after-conflict"
    exported.mkdir()
    demo.retrieve(manifest["study"], exported)
    recovered = dcmread(demo.files(exported)[0])
    require(conflict["http_status"] == 200 and ris["clean_ack"](conflict) and
            recovered.PixelData == dcmread(first).PixelData, "Conflict outcome differs from the Phase 1 baseline")
    demo.check_objects(demo.files(exported), expected, "WADO after conflict")
    after = verify_s3(run, subset, compose=COMPOSE)
    require((before / "keys.txt").read_bytes() == (after / "keys.txt").read_bytes(),
            "The catalogued object key changed after retransmission")
    print("Identical and conflicting retransmissions acknowledged; original pixels and one S3 location retained")


def archive_down(gateway):
    run, manifest = ris["prepare"]()
    compose("stop", "arc")
    try:
        require(gateway.request("GET", "/healthz", auth=False)[0] == 204, "Gateway should remain live")
        probe = subprocess.run([*COMPOSE, "exec", "-T", "dicomweb",
                                "wget", "-q", "-T", "4", "-O", "/dev/null",
                                "http://127.0.0.1:8081/readyz"], timeout=10)
        require(probe.returncode != 0, "Gateway should become unready without the archive")
        result = ris["send"](gateway, run, manifest)
        require(result["http_status"] in (502, 504) and not result["successful"],
                "Unavailable archive should produce HTTP 502 or 504 and zero acknowledgements")
    finally:
        compose("up", "-d", "--wait", "--wait-timeout", "180", "dicomweb")
    absent(manifest)


def main():
    port, viewer_port = disposable_stack()
    secrets = Path(os.environ.get("SPHINX_DICOMWEB_SECRETS", "data/dicomweb"))
    gateway = ris["Gateway"](port, secrets, 30)
    viewer = f"http://127.0.0.1:{viewer_port}"
    running = subprocess.check_output([*COMPOSE, "ps", "--status", "running", "--services"], text=True).split()
    require("karnak" in running, "Start the disposable stack with Karnak running")
    nominal(gateway, viewer)
    compose("stop", "karnak")
    try:
        nominal(gateway, viewer)
        run, manifest = ris["prepare"]()
        print(f"Failure evidence: {run}", flush=True)
        check_boundary(gateway, run, manifest)
        mixed_and_duplicates(gateway, run, manifest)
        archive_down(gateway)
    finally:
        compose("start", "karnak")
    print("Disposable Silo acceptance passed with Karnak running and stopped")


if __name__ == "__main__":
    main()
