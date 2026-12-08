#!/usr/bin/env python3
"""Check a running OHIF overlay with a synthetic SPHINX fixture manifest."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

DICOMWEB = "/dcm4chee-arc/aets/DCM4CHEE/rs"
DICOM_JSON = "application/dicom+json"


def request(origin, path, *, accept="*/*", encoding="identity", method="GET", expected=200):
    req = Request(origin + path, headers={"Accept": accept, "Accept-Encoding": encoding},
                  method=method)
    try:
        with urlopen(req, timeout=15) as response:
            status, headers, body = response.status, response.headers, response.read()
    except HTTPError as response:
        with response:
            status, headers, body = response.code, response.headers, response.read()
    if status != expected:
        raise ValueError(f"{method} {path}: expected HTTP {expected}, got {status}")
    return headers, body


def dicom_json(origin, path):
    headers, body = request(origin, path, accept=DICOM_JSON)
    require(headers.get_content_type() == DICOM_JSON, f"{path}: expected DICOM JSON")
    return json.loads(body)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(origin, manifest):
    headers, html = request(origin, "/")
    require(b"app-config.js" in html, "HTML does not load the runtime configuration")
    require(headers["Cross-Origin-Opener-Policy"] == "same-origin", "Missing COOP")
    require(headers["Cross-Origin-Embedder-Policy"] == "require-corp", "Missing COEP")
    headers, config = request(origin, "/app-config.js", encoding="gzip")
    require(headers["Content-Encoding"] is None, "Runtime config served from compressed image default")
    require("SPHINX Archive" in config.decode(), "Unexpected runtime configuration")
    require("no-cache" in headers["Cache-Control"], "Runtime configuration is cacheable")

    for method in ("POST", "PUT", "DELETE", "OPTIONS"):
        request(origin, DICOMWEB + "/studies", method=method, expected=405)
    request(origin, "/dcm4chee-arc/ui2/", expected=404)
    request(origin, "/dcm4chee-arc/aets/DCM4CHEE/wado", expected=404)
    # This fixture never uses this UID. A missing instance should pass through as 404.
    request(origin, DICOMWEB + "/studies/2.25.0", expected=404)

    study_uid = manifest["study"]
    study = DICOMWEB + "/studies/" + study_uid
    rows = dicom_json(origin, DICOMWEB + "/studies?" + urlencode({
        "StudyInstanceUID": study_uid, "includefield": "00081030",
    }))
    request(origin, DICOMWEB + "/studies?" + urlencode({"StudyInstanceUID": study_uid}),
            accept=DICOM_JSON, method="HEAD")
    require([row["0020000D"]["Value"][0] for row in rows] == [study_uid], "Unexpected study UID")
    expected = {uid: item["series"] for uid, item in manifest["instances"].items()}
    series = dicom_json(origin, study + "/series")
    require(sorted(row["0020000E"]["Value"][0] for row in series) == sorted(set(expected.values())),
            "Unexpected series UID set")
    instances = dicom_json(origin, study + "/instances")
    require(len(instances) == len(expected) and
            {row["00080018"]["Value"][0]: row["0020000E"]["Value"][0] for row in instances}
            == expected, "Unexpected instance-to-series mapping")

    metadata = dicom_json(origin, study + "/metadata")
    require(sorted(row["00080018"]["Value"][0] for row in metadata) == sorted(expected),
            "Unexpected WADO metadata instance set")
    for row in metadata:
        if "7FE00010" in row:
            sop = row["00080018"]["Value"][0]
            instance = f"{study}/series/{expected[sop]}/instances/{sop}"
            headers, body = request(origin, instance,
                                    accept='multipart/related; type="application/dicom"; transfer-syntax=*')
            require(headers.get_content_type() == "multipart/related" and b"DICM" in body,
                    "Expected multipart DICOM instance")
            headers, body = request(origin, instance + "/frames/1",
                                    accept="multipart/related; type=application/octet-stream; transfer-syntax=*")
            require(headers.get_content_type() == "multipart/related" and body, "Expected multipart frame")
            bulk = row["7FE00010"].get("BulkDataURI")
            if bulk:
                uri = urlsplit(urljoin(origin, bulk))
                require((uri.scheme, uri.netloc) == (urlsplit(origin).scheme, urlsplit(origin).netloc),
                        f"Unexpected BulkDataURI origin: {uri.netloc}")
                path = uri.path + ("?" + uri.query if uri.query else "")
                _, body = request(origin, path, accept="multipart/related; type=application/octet-stream")
                require(bool(body), "Empty bulk-data response")
                print("Verified same-origin pixel BulkDataURI")
            break
    else:
        raise ValueError("The manifest must include at least one pixel-bearing instance")
    print(f"OHIF HTTP smoke passed for {study_uid} ({len(series)} series, {len(expected)} instances)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Viewer origin, e.g. http://127.0.0.1:3000")
    parser.add_argument("run", type=Path, help="Synthetic demo or interop run directory")
    args = parser.parse_args()
    try:
        manifest = json.loads((args.run / "manifest.json").read_text())
        verify(args.url.rstrip("/"), manifest)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"OHIF smoke failed: {error}\n")


if __name__ == "__main__":
    main()
