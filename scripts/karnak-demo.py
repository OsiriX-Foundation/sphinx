#!/usr/bin/env python3
"""Exercise the synthetic Karnak path and verify independent evidence."""

import argparse
from collections import Counter
import json
import os
import re
import subprocess
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import urlopen

from pydicom import dcmread
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage

# Use the isolated S3 deployment's loopback ports when reusing the archive client.
os.environ.setdefault("SPHINX_HTTP_PORT", "29080")
os.environ.setdefault("SPHINX_DICOM_PORT", "41112")
import demo

GATEWAY_AE = "SPHINX_KARNAK"
GATEWAY_PORT = 11119
SOURCE_AE = "SPHINX_SOURCE"
MAILPIT = "http://127.0.0.1:28025"
CONVERSION_TYPE = "(0008,0064)"
COMPOSE = [
    "docker", "compose", "-p", "sphinx-karnak-demo", "--env-file", ".env", "--env-file", ".env.karnak",
    "-f", "compose.yaml", "-f", "compose.s3.yaml", "-f", "compose.deploy.yaml",
    "-f", "compose.karnak.yaml",
]


def make_fixture(issue, single):
    run = Path(tempfile.mkdtemp(prefix="run-karnak-", dir=demo.DATA))
    source = run / "source"
    source.mkdir()
    study = demo.make_source(source, multi_series=True)
    for count, path in enumerate(demo.files(source), 1):
        if single and count > 1:
            path.unlink()
            continue
        ds = dcmread(path)
        ds.IssuerOfPatientID = "SPHINX"
        ds.DateOfSecondaryCapture = ds.ContentDate
        ds.TimeOfSecondaryCapture = ds.ContentTime
        ds.add_new_private("SPHINX TEST", 0x0011, 0x01, "synthetic audit marker", "LO")
        if issue:
            del ds.ConversionType
        ds.save_as(path, enforce_file_format=True)
    instances = {item["sop"]: item for item in map(demo.fingerprint, demo.files(source))}
    (run / "manifest.json").write_text(json.dumps({
        "study": study, "instances": instances, "missing_conversion_type": issue,
    }, indent=2) + "\n")
    return run


def send(run, manifest, expected_status):
    datasets = [dcmread(path) for path in demo.files(run / "source")]
    demo.check_objects(demo.files(run / "source"), manifest["instances"], "Synthetic source")
    context = (SecondaryCaptureImageStorage, ExplicitVRLittleEndian)
    responses = []
    with demo.association(GATEWAY_PORT, GATEWAY_AE, [context], SOURCE_AE,
                          dimse_timeout=80) as assoc:
        if not any((cx.abstract_syntax, cx.transfer_syntax[0]) == context
                   for cx in assoc.accepted_contexts):
            raise RuntimeError("Karnak did not negotiate the fixture's transfer syntax")
        for ds in datasets:
            response = getattr(assoc.send_c_store(ds), "Status", None)
            label = "no response" if response is None else f"0x{response:04X}"
            print(f"Karnak C-STORE response {ds.SOPInstanceUID}: {label}", flush=True)
            responses.append(label)
            if not assoc.is_established:
                break
    with (run / "cstore.log").open("a") as log:
        log.write("\n".join(responses) + "\n")
    if responses != [f"0x{expected_status:04X}"] * len(datasets):
        raise RuntimeError(f"Expected C-STORE status 0x{expected_status:04X}")


class ReportRows(HTMLParser):
    """Extract table cells from the pinned release's native report."""

    def __init__(self, html):
        super().__init__()
        self.rows = []
        self.open_rows = {}
        self.open_cells = {}
        self.depth = 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
        elif tag == "tr":
            self.open_rows[self.depth] = []
        elif tag == "td" and self.depth in self.open_rows:
            self.open_cells[self.depth] = []

    def handle_data(self, data):
        for cell in self.open_cells.values():
            cell.append(data)

    def handle_endtag(self, tag):
        if tag == "table":
            self.depth -= 1
        elif tag == "td" and self.depth in self.open_cells:
            cell = self.open_cells.pop(self.depth)
            self.open_rows[self.depth].append(" ".join(" ".join(cell).split()))
        elif tag == "tr":
            row = self.open_rows.pop(self.depth, [])
            if row:
                self.rows.append(row)


def check_report(message, manifest):
    subject = message["Subject"]
    counts = re.fullmatch(
        r"\[Karnak\] DICOM conformance report - (PASSED|FAILED) \((\d+) errors, (\d+) warnings\) - Study .*",
        subject,
    )
    if not counts or message["From"]["Address"] != "karnak@sphinx.test" or not any(
        item["Address"] == "validation@sphinx.test" for item in message["To"]
    ):
        raise ValueError(f"Unexpected conformance message: {subject}")
    rows = ReportRows(message["HTML"]).rows
    series = Counter(item["series"] for item in manifest["instances"].values())
    if not any(row[:2] == ["Study UID", manifest["study"]] for row in rows):
        raise ValueError("Report has the wrong Study Instance UID")
    content = f"{len(series)} series, {sum(series.values())} instance(s), modalities: OT"
    if not any(row[:2] == ["Content", content] for row in rows):
        raise ValueError("Report totals do not match the manifest")
    for uid, count in series.items():
        if [uid, "OT", str(SecondaryCaptureImageStorage), str(count)] not in rows:
            raise ValueError(f"Report does not cover the expected instances for series {uid}")
    if not any(len(row) == 2 and row[1] == ExplicitVRLittleEndian for row in rows):
        raise ValueError("Report did not identify Explicit VR Little Endian")
    intended = [
        row for row in rows
        if row[:3] == ["ERROR", "Type 1 missing", CONVERSION_TYPE]
    ]
    if manifest["missing_conversion_type"]:
        if counts[1] != "FAILED" or not any(
            "Conversion Type" in row[3] and row[-1] == str(sum(series.values())) for row in intended
        ):
            raise ValueError(f"Report did not identify the intended missing Conversion Type: {subject}")
    elif counts[1] != "PASSED" or counts[2] != "0":
        raise ValueError(f"Reference fixture did not pass the native validator: {subject}")
    print(f"Native report: {subject}")
    for row in rows:
        if len(row) == 7 and row[0] in {"ERROR", "WARNING"}:
            print("  " + " | ".join(row))


def mailpit_json(path):
    with urlopen(MAILPIT + "/api/v1/" + path, timeout=5) as response:
        return json.load(response)


def wait_report(run, manifest, timeout, absent):
    deadline = time.monotonic() + timeout
    study_prefix = manifest["study"][:30]
    while True:
        # The subject abbreviates the UID. Verify the complete UID in the HTML.
        for summary in mailpit_json("messages?limit=100")["messages"] or []:
            if study_prefix not in summary["Subject"]:
                continue
            message = mailpit_json(f"message/{summary['ID']}")
            if manifest["study"] not in (message.get("HTML") or ""):
                continue
            if absent:
                raise RuntimeError("The study's report arrived during the absence observation")
            (run / "conformance.html").write_text(message["HTML"])
            check_report(message, manifest)
            print(f"Mailpit message ID: {summary['ID']}")
            return
        if time.monotonic() >= deadline:
            if absent:
                print(f"No matching report observed for {timeout} seconds")
                return
            raise RuntimeError(f"No matching native HTML report within {timeout} seconds")
        time.sleep(2)


def dataset_bytes(path):
    with path.open("rb") as stream:
        metadata = dcmread(stream, stop_before_pixels=True).file_meta
        # The fixture and archive both write the Part 10 group length at byte 132.
        # Its value counts the file meta elements following the 12-byte UL element.
        stream.seek(144 + metadata.FileMetaInformationGroupLength)
        return stream.read()


def verify_s3(run, manifest):
    demo.search(manifest)
    series = demo.qido(f"/studies/{manifest['study']}/series")
    expected_series = {item["series"] for item in manifest["instances"].values()}
    if sorted(row[demo.SERIES_UID]["Value"][0] for row in series) != sorted(expected_series):
        raise ValueError("QIDO series query did not match the manifest")
    sql = """
        SELECT l.storage_path FROM location l
        JOIN instance i ON i.pk = l.instance_fk
        JOIN series se ON se.pk = i.series_fk JOIN study st ON st.pk = se.study_fk
        WHERE st.study_iuid = :'study_uid' AND l.storage_id = 'fs1'
        ORDER BY i.sop_iuid;
    """
    keys = subprocess.check_output(COMPOSE + [
        "exec", "-T", "db", "psql", "-X", "-U", "pacs", "-d", "pacsdb", "-At",
        "-v", "ON_ERROR_STOP=1", "-v", f"study_uid={manifest['study']}",
    ], input=sql, text=True, timeout=20).splitlines()
    if len(set(keys)) != len(keys) or len(keys) != len(manifest["instances"]):
        raise ValueError(f"Unexpected S3 location count: {len(keys)}")
    s3 = Path(tempfile.mkdtemp(prefix="karnak-s3-", dir=run))
    (s3 / "keys.txt").write_text("\n".join(keys) + "\n")
    for number, key in enumerate(keys, 1):
        with (s3 / f"{number}.dcm").open("wb") as stream:
            subprocess.run(COMPOSE + [
                "exec", "-T", "s3", "sh", "-ec",
                'export MC_HOST_sphinx="http://$MINIO_ROOT_USER:$MINIO_ROOT_PASSWORD@127.0.0.1:9000"; '
                'exec mc cat "sphinx/sphinx-dicom/$1"', "sh", key,
            ], stdin=subprocess.DEVNULL, stdout=stream, check=True, timeout=20)
    objects = sorted(s3.glob("*.dcm"))
    expected = manifest["instances"]
    demo.check_objects(objects, expected, "S3 objects")
    originals = {dcmread(path).SOPInstanceUID: path for path in demo.files(run / "source")}
    if originals:
        exact = sum(dataset_bytes(originals[dcmread(path).SOPInstanceUID]) == dataset_bytes(path)
                    for path in objects)
        print(f"  Byte-identical encoded datasets, excluding Part 10 headers: {exact}/{len(objects)}")
    print(f"S3 evidence: {s3}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("ready", help="check the archive, the gateway's DICOM listener and Mailpit")
    ingest = actions.add_parser("ingest", help="generate and send a fresh synthetic fixture")
    ingest.add_argument("--issue", action="store_true", help="omit required Conversion Type")
    ingest.add_argument("--single", action="store_true", help="send only one instance")
    resend = actions.add_parser("resend", help="resend a previously generated fixture")
    report = actions.add_parser("report", help="poll Mailpit and verify the matching native HTML")
    report.add_argument("--timeout", type=int, default=95)
    report.add_argument("--absent", action="store_true", help="observe that a report does not arrive")
    s3 = actions.add_parser("s3", help="verify QIDO and independently download and compare S3 objects")
    for action in (resend, report, s3):
        action.add_argument("run")
    for action in (ingest, resend):
        action.add_argument("--status", type=lambda value: int(value, 16), default=0,
                            help="expected hex C-STORE response (default 0000)")
    args = parser.parse_args()
    try:
        if args.action == "ready":
            demo.ready()
            demo.echo(GATEWAY_PORT, GATEWAY_AE, SOURCE_AE)
            mailpit_json("messages?limit=1")
            print(f"{GATEWAY_AE} C-ECHO and Mailpit API passed")
            return
        if args.action == "ingest":
            run = make_fixture(args.issue, args.single)
            print(f"Run directory: {run}", flush=True)
            print(f"Study UID: {demo.load_run(run)[1]['study']}", flush=True)
        else:
            run = args.run
        run, manifest = demo.load_run(run)
        if args.action in {"ingest", "resend"}:
            send(run, manifest, args.status)
        elif args.action == "report":
            wait_report(run, manifest, args.timeout, args.absent)
        else:
            verify_s3(run, manifest)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{args.action} failed: {error}\n")


if __name__ == "__main__":
    main()
