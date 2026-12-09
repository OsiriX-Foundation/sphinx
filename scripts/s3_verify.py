"""Verify QIDO coverage and download an archived study directly from S3."""

from contextlib import contextmanager
from pathlib import Path
import os
import re
import subprocess
import tempfile

from pydicom import dcmread

import demo

KARNAK_COMPOSE = [
    "docker", "compose", "-p", "sphinx-karnak-demo", "--env-file", ".env", "--env-file", ".env.karnak",
    "-f", "compose.yaml", "-f", "compose.s3.yaml", "-f", "compose.deploy.yaml",
    "-f", "compose.karnak.yaml",
]
SOS_COMPOSE = [
    "docker", "compose", "-p", "sphinx-sos-test", "--env-file", ".env", "--env-file", ".env.karnak",
    "-f", "compose.yaml", "-f", "compose.karnak.yaml", "-f", "compose.sos.yaml",
]


def dataset_bytes(path):
    with path.open("rb") as stream:
        metadata = dcmread(stream, stop_before_pixels=True).file_meta
        # The fixture and archive both write the Part 10 group length at byte 132.
        # Its value counts the file meta elements following the 12-byte UL element.
        stream.seek(144 + metadata.FileMetaInformationGroupLength)
        return stream.read()


def compare_dataset_bytes(source_paths, recovered_paths, label):
    originals = {dcmread(path).SOPInstanceUID: path for path in source_paths}
    encoded_differences = []
    compared = 0
    for path in recovered_paths:
        recovered = dcmread(path)
        compared += 1
        if dataset_bytes(originals[recovered.SOPInstanceUID]) != dataset_bytes(path):
            encoded_differences.append(recovered.SOPClassUID.name)
    print(f"{label}: byte-identical encoded datasets, excluding Part 10 headers: "
          f"{compared - len(encoded_differences)}/{compared}")
    if encoded_differences:
        print(f"  Different dataset encoding: {', '.join(sorted(encoded_differences))}")


@contextmanager
def sos_client(keys=()):
    endpoint = os.environ.get("SPHINX_SOS_ENDPOINT", "")
    region = os.environ.get("SPHINX_SOS_REGION", "")
    bucket = os.environ.get("SPHINX_SOS_BUCKET", "")
    mode = os.environ.get("SPHINX_SOS_ACCESS_MODE", "path")
    if not re.fullmatch(r"[a-z]{2}-[a-z]{2,3}-[0-9]+", region) or endpoint != f"https://sos-{region}.exo.io":
        raise ValueError("Use the official HTTPS SOS endpoint for the selected zone")
    prefix = os.environ.get("SPHINX_SOS_PREFIX")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket) or (
        not bucket.startswith("sphinx-sos-test-")
        and (bucket != os.environ.get("SPHINX_SOS_CONFIRMED_BUCKET") or not prefix)
    ):
        raise ValueError("Confirm the authorized bucket by exact name and set a dedicated SOS test prefix")
    if mode not in {"path", "virtual"} or os.environ.get("SPHINX_SOS_TLS_VERIFY", "true") != "true":
        raise ValueError("Use path or virtual addressing and keep SOS TLS verification enabled")
    if prefix and any(not key.startswith(f"{prefix}/") for key in keys):
        raise ValueError("Catalogued object key falls outside the configured SOS prefix")
    env = {name: value for name, value in os.environ.items() if not name.startswith("AWS_")}
    auth = {
        "AWS_ACCESS_KEY_ID": os.environ.get("SPHINX_SOS_ACCESS_KEY", ""),
        "AWS_SECRET_ACCESS_KEY": os.environ.get("SPHINX_SOS_SECRET_KEY", ""),
    }
    if not all(re.fullmatch(r"[A-Za-z0-9+/_=-]+", value) for value in auth.values()):
        raise ValueError("Supply the restricted SOS credentials")
    with tempfile.TemporaryDirectory(prefix="sphinx-sos-cli-") as directory:
        config = Path(directory) / "config"
        config.write_text(f"[default]\ns3 =\n    addressing_style = {mode}\n    signature_version = s3v4\n")
        # Explicit settings keep the verifier independent of ambient AWS profiles.
        env.update(auth, AWS_CONFIG_FILE=str(config), AWS_SHARED_CREDENTIALS_FILE=os.devnull,
                   AWS_EC2_METADATA_DISABLED="true", AWS_MAX_ATTEMPTS="2")
        command = [
            "aws", "--no-cli-pager", "--endpoint-url", endpoint, "--region", region,
            "--cli-connect-timeout", "5", "--cli-read-timeout", "20", "s3api",
        ]
        yield command, env, bucket, prefix


def download_sos(keys, destination):
    with sos_client(keys) as (command, env, bucket, _):
        for number, key in enumerate(keys, 1):
            subprocess.run(command + [
                "get-object", "--bucket", bucket, "--key", key, str(destination / f"{number}.dcm"),
            ], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True, timeout=60)


def check_sos():
    with sos_client() as (command, env, bucket, prefix):
        subprocess.run(command + [
            "list-objects-v2", "--bucket", bucket, "--prefix", f"{prefix}/" if prefix else "",
            "--max-keys", "1",
        ], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True, timeout=30)
    print("Exoscale SOS: authenticated test-prefix listing passed")


def verify_s3(run, manifest, compose=None):
    backend = os.environ.get("SPHINX_S3_BACKEND", "silo")
    if backend not in {"silo", "sos"}:
        raise ValueError("SPHINX_S3_BACKEND must be silo or sos")
    if compose is None:
        compose = SOS_COMPOSE if backend == "sos" else KARNAK_COMPOSE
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
    keys = subprocess.check_output(compose + [
        "exec", "-T", "db", "psql", "-X", "-U", "pacs", "-d", "pacsdb", "-At",
        "-v", "ON_ERROR_STOP=1", "-v", f"study_uid={manifest['study']}",
    ], input=sql, text=True, timeout=20).splitlines()
    if len(set(keys)) != len(keys) or len(keys) != len(manifest["instances"]):
        raise ValueError(f"Unexpected S3 location count: {len(keys)}")
    s3 = Path(tempfile.mkdtemp(prefix="karnak-s3-", dir=run))
    (s3 / "keys.txt").write_text("\n".join(keys) + "\n")
    if backend == "sos":
        download_sos(keys, s3)
    else:
        for number, key in enumerate(keys, 1):
            with (s3 / f"{number}.dcm").open("wb") as stream:
                subprocess.run(compose + [
                    "exec", "-T", "s3", "sh", "-ec",
                    'export MC_HOST_sphinx="http://$MINIO_ROOT_USER:$MINIO_ROOT_PASSWORD@127.0.0.1:9000"; '
                    'exec mc cat "sphinx/${SPHINX_S3_BUCKET:-sphinx-dicom}/$1"', "sh", key,
                ], stdin=subprocess.DEVNULL, stdout=stream, check=True, timeout=20)
    objects = sorted(s3.glob("*.dcm"))
    expected = manifest["instances"]
    demo.check_objects(objects, expected, "S3 objects")
    originals = demo.files(run / "source")
    if originals:
        compare_dataset_bytes(originals, objects, "S3 objects")
    print(f"S3 evidence: {s3}")
    return s3
