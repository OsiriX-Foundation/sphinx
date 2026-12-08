#!/usr/bin/env python3
"""Create the two synthetic demo routes through the Karnak v2.0.1 API."""

import argparse
from base64 import b64encode
from getpass import getpass
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def configure(password, check_only):
    changed = False
    port = int(os.environ.get("SPHINX_KARNAK_HTTP_PORT", "28080"))
    headers = {
        "Accept": "application/json;version=1",
        "Content-Type": "application/json",
        "Authorization": "Basic " + b64encode(f"admin:{password}".encode()).decode(),
    }

    def request(path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        with urlopen(Request(f"http://127.0.0.1:{port}{path}", data, headers), timeout=15) as response:
            return [] if response.status == 204 else json.load(response)

    def ensure(path, key, settings):
        nonlocal changed
        matches = [item for item in request(path) if item[key] == settings[key]]
        if not matches and not check_only:
            matches = [request(path, settings)]
            changed = True
        if len(matches) != 1 or any(matches[0].get(k) != v for k, v in settings.items()):
            raise ValueError(f"{path}: missing, duplicate or different configuration for {settings[key]}")
        return matches[0]["uuid"]

    root = "/api/forward-nodes"
    node = ensure(root, "fwdAeTitle", {"fwdAeTitle": "SPHINX_KARNAK"})
    sources = f"{root}/{node}/source-nodes"
    ensure(sources, "aeTitle", {
        "aeTitle": "SPHINX_SOURCE", "checkHostname": False,
    })
    if len(request(sources)) != 1:
        raise ValueError("The demo forward node has unexpected sources")
    path = f"{root}/{node}/destinations"
    defaults = {
        "destinationType": "dicom", "activate": True, "desidentification": False,
        "activateTagMorphing": False, "filterBySOPClasses": False,
        "activateNotification": False, "transferSyntax": None,
    }
    ensure(path, "description", defaults | {
        "description": "SPHINX_ARCHIVE", "aeTitle": "DCM4CHEE", "hostname": "arc",
        "port": 11112, "virtualDestination": False, "buildConformanceReport": False,
    })
    # The DICOM destination form still requires addressing fields for a virtual route.
    ensure(path, "description", defaults | {
        "description": "SPHINX_VALIDATION", "aeTitle": "SPHINX_VALIDATE",
        "hostname": "127.0.0.1", "port": 9, "virtualDestination": True,
        "buildConformanceReport": True, "checkValueConformity": True,
        "deepSequenceValidation": True, "conformanceReportNotify": "validation@sphinx.test",
    })
    destinations = request(path)
    if {item["description"] for item in destinations} != {"SPHINX_ARCHIVE", "SPHINX_VALIDATION"}:
        raise ValueError("The demo forward node has unexpected destinations")
    print("SPHINX_KARNAK source and both destinations verified")
    if changed:
        print("Karnak routes created")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify existing configuration without changing it")
    parser.add_argument("--password-env", action="store_true",
                        help="Use SPHINX_KARNAK_ADMIN_PASSWORD from the local environment")
    args = parser.parse_args()
    try:
        password = (os.environ.get("SPHINX_KARNAK_ADMIN_PASSWORD") if args.password_env
                    else getpass("Karnak admin password: "))
        if not password:
            raise ValueError("Supply the local Karnak admin password")
        configure(password, args.check)
    except HTTPError as error:
        parser.exit(1, f"Karnak API returned HTTP {error.code} for {error.url}\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Karnak setup failed: {error}\n")


if __name__ == "__main__":
    main()
