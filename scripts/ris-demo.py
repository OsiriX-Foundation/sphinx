#!/usr/bin/env python3
"""Send one finalized synthetic examination to the loopback SPHINX STOW endpoint."""

import argparse
import base64
from http.client import HTTPException, HTTPSConnection
import json
import netrc
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
from urllib.parse import urlencode

from pydicom import dcmread
from pydicom.uid import generate_uid

import demo
from s3_verify import dataset_bytes, verify_s3

HOST = "127.0.0.1"
STOW = "/dicomweb/studies"


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def prepare():
    from interop import image, report_objects, stow_multipart

    run = Path(tempfile.mkdtemp(prefix="run-ris-", dir=demo.DATA))
    source = run / "source"
    source.mkdir()
    study, series, frame = generate_uid(), generate_uid(), generate_uid()
    images = [image(study, series, 1, number, frame, "CT") for number in (1, 2, 3)]
    pdf, _ = report_objects(study, images[0])
    accession = f"RIS-{study[-12:]}"
    instances = {}
    for number, ds in enumerate([*images, pdf], 1):
        ds.AccessionNumber = accession
        path = source / f"{number}.dcm"
        ds.save_as(path, enforce_file_format=True)
        for keyword in ("StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID", "SOPClassUID"):
            if not getattr(ds, keyword).is_valid:
                raise ValueError(f"Invalid source {keyword}")
        item = demo.fingerprint(path)
        item.update(
            sop_class=str(ds.SOPClassUID),
            dataset_sha256=demo.digest(dataset_bytes(path)),
            decoded_pixel_sha256=demo.digest(ds.pixel_array.tobytes()) if "PixelData" in ds else None,
            report_sha256=demo.digest(ds.EncapsulatedDocument) if "EncapsulatedDocument" in ds else None,
        )
        if item["sop"] in instances:
            raise ValueError("Duplicate SOP Instance UID in the source examination")
        instances[item["sop"]] = item

    manifest = {
        "study": study, "accession": accession, "patient_id": pdf.PatientID,
        "issuer": pdf.IssuerOfPatientID, "series": sorted({item["series"] for item in instances.values()}),
        "expected_count": len(instances), "instances": instances,
    }
    write_json(run / "manifest.json", manifest)
    body, headers = stow_multipart(path.read_bytes() for path in demo.files(source))
    (run / "stow.multipart").write_bytes(body)
    (run / "stow-headers.txt").write_text("".join(f"{key}: {value}\n" for key, value in headers.items()))
    return run, manifest


class Gateway:
    def __init__(self, port, secrets, timeout):
        self.port = port
        self.timeout = timeout
        self.context = ssl.create_default_context(cafile=str(secrets / "tls.pem"))
        credentials = netrc.netrc(str(secrets / "client.netrc")).authenticators(HOST)
        if not credentials:
            raise ValueError("Expected loopback credentials in client.netrc")
        user, _, password = credentials
        self.authorization = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    def connect(self):
        return HTTPSConnection(HOST, self.port, context=self.context, timeout=self.timeout)

    def request(self, method, path, body=None, headers=None, *, auth=True):
        headers = dict(headers or {})
        if auth:
            headers["Authorization"] = self.authorization
        connection = self.connect()
        try:
            connection.request(method, path, body, headers)
            with connection.getresponse() as response:
                return response.status, response.headers, response.read()
        finally:
            connection.close()


def value(dataset, tag):
    return next(iter(dataset.get(tag, {}).get("Value", [])), None)


def outcomes(body, expected):
    result = {"successful": {}, "failed": {}, "warned": {}, "unknown": sorted(expected),
              "unexpected": [], "unassigned": [], "retrieve_urls": []}
    try:
        dataset = json.loads(body)
        references = []
        urls = []
        for sequence, category, reason in (("00081199", "successful", "00081196"),
                                           ("00081198", "failed", "00081197")):
            for item in dataset.get(sequence, {}).get("Value", []):
                code = value(item, reason)
                outcome = "warned" if category == "successful" and code is not None else category
                references.append((value(item, "00081155"), value(item, "00081150"), outcome, code))
                if isinstance(url := value(item, "00081190"), str) and url:
                    urls.append(url)
        if isinstance(url := value(dataset, "00081190"), str) and url:
            urls.append(url)
    except (UnicodeError, ValueError, AttributeError, TypeError) as error:
        result["response_parse_error"] = str(error)
        return result

    seen = set()
    for uid, sop_class, outcome, code in references:
        if not isinstance(uid, str) or not uid:
            result["unassigned"].append({"outcome": outcome, "reason": code})
            continue
        if uid not in expected:
            result["unexpected"].append(uid)
        if uid in seen:
            for category in ("successful", "failed", "warned"):
                result[category].pop(uid, None)
            result["unassigned"].append({"duplicate_acknowledgement": uid})
            continue
        seen.add(uid)
        if uid in expected and sop_class != expected[uid]["sop_class"]:
            result["unassigned"].append({"sop_class_mismatch": uid, "reason": code})
            continue
        result[outcome][uid] = code
    result["unknown"] = sorted(expected.keys() - result["successful"].keys()
                               - result["failed"].keys() - result["warned"].keys())
    result["unexpected"] = sorted(set(result["unexpected"]))
    result["retrieve_urls"] = sorted(set(urls))
    return result


def capture(directory, response, expected):
    status, headers, body = response
    (directory / "response.body").write_bytes(body)
    result = outcomes(body, expected)
    result.update(http_status=status, content_type=headers.get("Content-Type"), expected=sorted(expected))
    write_json(directory / "acknowledgement.json", result)
    print(f"STOW HTTP {status} | " + " | ".join(
        f"{len(result[key])} {key}" for key in ("successful", "failed", "warned", "unknown", "unexpected")
    ), flush=True)
    return result


def send(gateway, run, manifest):
    headers = dict(line.split(": ", 1) for line in (run / "stow-headers.txt").read_text().splitlines())
    body = (run / "stow.multipart").read_bytes()
    expected = manifest["instances"]
    try:
        response = gateway.request("POST", STOW, body, headers)
    except (OSError, HTTPException) as error:
        result = outcomes(b"{}", expected)
        result.update(http_status=None, transport_error=str(error), expected=sorted(expected))
        write_json(run / "acknowledgement.json", result)
        raise
    return capture(run, response, expected)


def clean_ack(ack):
    return (ack["http_status"] == 200 and bool(ack["successful"]) and
            not any(ack[key] for key in ("failed", "warned", "unknown", "unexpected", "unassigned",
                                         "response_parse_error") if key in ack))


def catalogue(study):
    query = urlencode({"StudyInstanceUID": study})
    studies = demo.qido(f"/studies?{query}")
    series = demo.qido(f"/studies/{study}/series")
    instances = demo.qido(f"/studies/{study}/instances")
    return {
        "studies": [value(row, demo.STUDY_UID) for row in studies],
        "series": [value(row, demo.SERIES_UID) for row in series],
        "instances": [{"sop": value(row, demo.SOP_UID), "series": value(row, demo.SERIES_UID)}
                      for row in instances],
    }


def accept(gateway, run, manifest):
    from interop import verify_decoded

    expected = manifest["instances"]
    report = {
        "expected": sorted(expected), "acknowledged": [], "indexed": [], "missing": None, "unexpected": [],
        "verified_stored_objects": {}, "verified_restored_instances": [],
        "transport": "pending", "catalogue": "pending", "persistence": "pending", "recovery": "pending",
        "dicom_conformance": "not evaluated by this ingress test",
    }
    failures = []
    try:
        try:
            ack = send(gateway, run, manifest)
            report["acknowledged"] = sorted(set(ack["successful"]) | set(ack["warned"]) | set(ack["failed"]))
            report["unexpected"] = ack["unexpected"]
            report["transport"] = {"http_status": ack["http_status"], "complete_success": clean_ack(ack)}
            if not clean_ack(ack):
                failures.append("STOW acknowledgement was incomplete or unsuccessful")
        except (OSError, HTTPException) as error:
            report["transport"] = {"outcome": "unknown", "error": str(error)}
            failures.append("STOW transport interrupted")

        hierarchy = catalogue(manifest["study"])
        indexed = {row["sop"]: row["series"] for row in hierarchy["instances"]}
        report.update(indexed=sorted(indexed), missing=sorted(expected.keys() - indexed.keys()),
                      unexpected=sorted(set(report["unexpected"]) | (indexed.keys() - expected.keys())),
                      catalogue=hierarchy)
        if (hierarchy["studies"] != [manifest["study"]] or sorted(hierarchy["series"]) != manifest["series"]
                or len(hierarchy["instances"]) != len(expected)
                or indexed != {uid: item["series"] for uid, item in expected.items()}):
            raise ValueError("QIDO study, series or instance hierarchy differs from the manifest")

        source = demo.files(run / "source")
        objects = verify_s3(run, manifest, compose=["docker", "compose"])
        object_paths = sorted(objects.glob("*.dcm"))
        verify_decoded(source, object_paths, "S3 objects")
        report["verified_stored_objects"] = {
            str(dcmread(path, stop_before_pixels=True).SOPInstanceUID): key
            for key, path in zip((objects / "keys.txt").read_text().splitlines(), object_paths)
        }
        report["persistence"] = "passed"
        restored = demo.restore(run, manifest, keep_source=True)
        for folder in ("exported", "received"):
            verify_decoded(source, demo.files(restored / folder), folder)
        report["verified_restored_instances"] = sorted(expected)
        report["recovery"] = "passed"
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        failures.append(str(error))
    finally:
        report["errors"] = failures
        write_json(run / "reconciliation.json", report)
    if failures:
        raise ValueError("; ".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=os.environ.get("SPHINX_DICOMWEB_PORT", "8443"))
    parser.add_argument("--secrets", type=Path, default=os.environ.get("SPHINX_DICOMWEB_SECRETS", "data/dicomweb"))
    parser.add_argument("--timeout", type=float, default=150)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("prepare", help="generate the manifest and a multipart body for curl")
    send_command = commands.add_parser("send", help="send a fresh or previously prepared examination")
    send_command.add_argument("run", nargs="?")
    commands.add_parser("accept", help="send a fresh examination and verify catalogue, S3 and receiver")
    args = parser.parse_args()
    try:
        if args.action == "accept":
            backend = os.environ.get("SPHINX_S3_BACKEND", "silo")
            if backend == "sos":
                if (os.environ.get("SPHINX_SOS_BUCKET") != "osirix-sphinx" or
                        os.environ.get("SPHINX_SOS_CONFIRMED_BUCKET") != "osirix-sphinx" or
                        not os.environ.get("SPHINX_SOS_PREFIX")):
                    raise ValueError("Use the confirmed osirix-sphinx bucket and an authorized test prefix")
            elif backend != "silo":
                raise ValueError("Acceptance requires the local Silo stack or authorized Exoscale SOS stack")
        if getattr(args, "run", None):
            run, manifest = demo.load_run(args.run)
            if not run.name.startswith("run-ris-"):
                raise ValueError("Send requires an examination generated by this client")
        else:
            run, manifest = prepare()
        print(run, flush=True)
        if args.action == "prepare":
            return
        gateway = Gateway(args.port, args.secrets, args.timeout)
        if args.action == "accept":
            accept(gateway, run, manifest)
        elif not clean_ack(send(gateway, run, manifest)):
            raise ValueError("See acknowledgement.json for all instance outcomes")
    except (OSError, HTTPException, KeyError, ValueError) as error:
        parser.exit(1, f"RIS demonstration failed: {error}\n")


if __name__ == "__main__":
    main()
