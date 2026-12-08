#!/usr/bin/env python3
"""Coordinate existing SPHINX checks for the two local meeting projects."""

import argparse
from datetime import datetime, timezone
from fcntl import flock, LOCK_EX
import json
import os
from pathlib import Path
import runpy
import subprocess
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import demo
from s3_verify import check_sos, verify_s3

KINDS = ("ct", "mr", "reference", "issue")


def print_links(mode, viewer, archive, karnak, mailpit):
    print(f"SPHINX | {'Exoscale SOS' if mode == 'exoscale' else 'local Silo'}")
    print(f"  Overview    {viewer}/sphinx.html")
    print(f"  OHIF        {viewer}/")
    print(f"  dcm4chee    {archive}/studies?limit=1")
    print(f"  Karnak      {karnak}/")
    print(f"  Mailpit     {mailpit}/")


def readiness(viewer):
    for path in ("/app-config.js", "/sphinx.html"):
        with urlopen(viewer + path, timeout=5) as response:
            if response.status != 200:
                raise RuntimeError(f"OHIF {path} returned HTTP {response.status}")
    with urlopen(viewer + "/dcm4chee-arc/aets/DCM4CHEE/rs/studies?limit=1", timeout=10) as response:
        rows = [] if response.status == 204 else json.load(response)
    state = "a study is queryable through OHIF" if rows else "the archive catalogue is empty"
    print(f"READY | dcm4chee, PostgreSQL, LDAP, Karnak, Mailpit, storage and OHIF. {state.capitalize()}.")


def check_route(karnak_url):
    request = Request(karnak_url + "/api/echo/destinations?srcAet=SPHINX_KARNAK",
                      headers={"Accept": "application/json"})
    with urlopen(request, timeout=12) as response:
        routes = [] if response.status == 204 else json.load(response)["destinationEchos"]
    archive = [route["status"] for route in routes if route.get("aet") == demo.ARCHIVE_AE]
    if archive != [0]:
        raise RuntimeError(f"Karnak archive destination C-ECHO failed (statuses: {archive})")
    print("Karnak → DCM4CHEE: destination C-ECHO passed")


def fixture(kind, make_fixture):
    if kind in ("reference", "issue"):
        return demo.load_run(make_fixture(issue=kind == "issue", single=False))
    from interop import fixture as image_fixture
    return image_fixture(kind.upper(), "karnak")


def ingest(run, manifest, send_capture):
    paths = demo.files(run / "source")
    demo.check_objects(paths, manifest["instances"], "Synthetic source")
    if manifest.get("modality"):
        from interop import send_to_route
        send_to_route(paths, manifest, "karnak")
        print(f"Karnak C-STORE: {len(paths)}/{len(paths)} responses 0x0000")
    else:
        send_capture(run, manifest, expected_status=0)
    demo.search(manifest)


def write_state(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(value + "\n")
    pending.replace(path)


def show_study(viewer, run, manifest):
    print(f"Run directory: {run}")
    print(f"OHIF study: {viewer}/viewer?" + urlencode({"StudyInstanceUIDs": manifest["study"]}))


def seed(state, karnak, viewer):
    for kind in KINDS:
        pointer = state / f"seed-{kind}"
        if pointer.exists():
            run, manifest = demo.load_run(pointer.read_text().strip())
        else:
            run, manifest = fixture(kind, karnak["make_fixture"])
            # Retain this UID even if the transfer fails or is interrupted.
            write_state(pointer, str(run))
        study = manifest["study"]
        already_present = demo.qido("/studies?" + urlencode({"StudyInstanceUID": study}))
        if already_present:
            demo.search(manifest)
            print(f"Seed {kind}: reused complete archive study")
        else:
            ingest(run, manifest, karnak["send"])
            print(f"Seed {kind}: archived")
        show_study(viewer, run, manifest)


def verify_decoded(source, objects, label):
    if source:
        from interop import verify_decoded as compare
        compare(source, objects, label)


def restore(run, manifest, mode):
    start = monotonic()
    evidence = demo.restore(run, manifest, keep_source=True)
    source = demo.files(run / "source")
    for folder, label in (("exported", "WADO export"), ("received", "Independent receiver")):
        verify_decoded(source, demo.files(evidence / folder), label)
    objects = demo.files(evidence / "received")
    elapsed = monotonic() - start
    size = sum(path.stat().st_size for path in objects)
    summary = (f"PASS | {len(objects)} SOP instances, {size:,} bytes in the independent receiver, "
               f"{elapsed:.2f} s including WADO, C-STORE and integrity checks")
    (evidence / "demo-summary.txt").write_text(
        f"{datetime.now(timezone.utc).isoformat()} | {mode} | {manifest['study']}\n{summary}\n")
    print(summary)
    print(f"Restore evidence: {evidence}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("links", "storage", "readiness", "route", "seed", "ingest",
                                          "validate", "verify", "restore"))
    parser.add_argument("argument", nargs="?")
    args = parser.parse_args()
    mode = os.environ["SPHINX_DEMO_MODE"]
    viewer = "http://127.0.0.1:" + os.environ["SPHINX_OHIF_PORT"]
    karnak_url = "http://127.0.0.1:" + os.environ["SPHINX_KARNAK_HTTP_PORT"]
    mailpit = "http://127.0.0.1:" + os.environ["SPHINX_MAILPIT_HTTP_PORT"]
    try:
        if args.action == "links":
            print_links(mode, viewer, demo.DICOMWEB, karnak_url, mailpit)
            if args.argument:
                show_study(viewer, *demo.load_run(args.argument))
            return
        if args.action == "storage":
            check_sos()
            return
        if args.action == "readiness":
            readiness(viewer)
            return
        if args.action == "route":
            check_route(karnak_url)
            return
        state = demo.DATA / f"demo-{mode}"
        state.mkdir(mode=0o700, exist_ok=True)
        if args.action in ("seed", "ingest", "validate"):
            karnak = runpy.run_path(str(Path(__file__).with_name("karnak-demo.py")))
        if args.action in ("seed", "ingest"):
            check_route(karnak_url)
            with (state / "lock").open("a") as lock:
                flock(lock, LOCK_EX)
                if args.action == "seed":
                    seed(state, karnak, viewer)
                else:
                    kind = args.argument or "mr"
                    if kind not in KINDS:
                        raise ValueError(f"Choose one of {', '.join(KINDS)}")
                    run, manifest = fixture(kind, karnak["make_fixture"])
                    show_study(viewer, run, manifest)
                    ingest(run, manifest, karnak["send"])
                    write_state(state / "latest", str(run))
            return
        latest = state / "latest"
        if not (args.argument or latest.exists()):
            raise ValueError("Run ingest first or pass a synthetic run directory")
        run, manifest = demo.load_run(args.argument or latest.read_text().strip())
        if args.action == "validate":
            message_id = karnak["wait_report"](run, manifest, timeout=95, absent=False)
            print(f"Mailpit report: {mailpit}/view/{message_id}")
        elif args.action == "verify":
            objects = verify_s3(run, manifest)
            verify_decoded(demo.files(run / "source"), sorted(objects.glob("*.dcm")), "S3 objects")
            print(f"PASS | {len(manifest['instances'])} expected SOP instances verified in {mode} storage")
        elif args.action == "restore":
            restore(run, manifest, mode)
    except (OSError, KeyError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"FAIL | {args.action}: {error}\n")


if __name__ == "__main__":
    main()
