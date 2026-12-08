"""Verify QIDO coverage and download an archived study directly from S3."""

from pathlib import Path
import subprocess
import tempfile

from pydicom import dcmread

import demo

KARNAK_COMPOSE = [
    "docker", "compose", "-p", "sphinx-karnak-demo", "--env-file", ".env", "--env-file", ".env.karnak",
    "-f", "compose.yaml", "-f", "compose.s3.yaml", "-f", "compose.deploy.yaml",
    "-f", "compose.karnak.yaml",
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
    for path in recovered_paths:
        recovered = dcmread(path)
        if dataset_bytes(originals[recovered.SOPInstanceUID]) != dataset_bytes(path):
            encoded_differences.append(recovered.SOPClassUID.name)
    print(f"{label}: byte-identical encoded datasets, excluding Part 10 headers: "
          f"{len(originals) - len(encoded_differences)}/{len(originals)}")
    if encoded_differences:
        print(f"  Different dataset encoding: {', '.join(sorted(encoded_differences))}")


def verify_s3(run, manifest, compose=KARNAK_COMPOSE):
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
    for number, key in enumerate(keys, 1):
        with (s3 / f"{number}.dcm").open("wb") as stream:
            subprocess.run(compose + [
                "exec", "-T", "s3", "sh", "-ec",
                'export MC_HOST_sphinx="http://$MINIO_ROOT_USER:$MINIO_ROOT_PASSWORD@127.0.0.1:9000"; '
                'exec mc cat "sphinx/sphinx-dicom/$1"', "sh", key,
            ], stdin=subprocess.DEVNULL, stdout=stream, check=True, timeout=20)
    objects = sorted(s3.glob("*.dcm"))
    expected = manifest["instances"]
    demo.check_objects(objects, expected, "S3 objects")
    originals = demo.files(run / "source")
    if originals:
        compare_dataset_bytes(originals, objects, "S3 objects")
    print(f"S3 evidence: {s3}")
    return s3
