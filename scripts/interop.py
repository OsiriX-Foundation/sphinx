#!/usr/bin/env python3
"""Exercise the existing S3 archive with generated CT, MR and report objects."""

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.request import Request, urlopen
from uuid import uuid4

import numpy as np
from pydicom import dcmread
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import (
    BasicTextSRStorage, CTImageStorage, EncapsulatedPDFStorage, ExplicitVRLittleEndian,
    JPEG2000Lossless, JPEGLSLossless, MRImageStorage, generate_uid,
)
from reportlab.pdfgen.canvas import Canvas

sos = os.environ.get("SPHINX_S3_BACKEND") == "sos"
os.environ.setdefault("SPHINX_HTTP_PORT", "39080" if sos else "29080")
os.environ.setdefault("SPHINX_DICOM_PORT", "51112" if sos else "41112")
import demo
from s3_verify import compare_dataset_bytes, verify_s3


def instance(study, series, series_no, instance_no, sop_class, modality):
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(None, {}, file_meta=meta, preamble=bytes(128))
    ds.SOPClassUID, ds.SOPInstanceUID = sop_class, meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID, ds.SeriesInstanceUID = study, series
    ds.SeriesNumber, ds.InstanceNumber = series_no, instance_no
    ds.Modality = modality
    ds.PatientName, ds.PatientID = "SPHINX^Phantom", f"SYN-{study[-12:]}"
    ds.PatientBirthDate, ds.PatientSex, ds.IssuerOfPatientID = "", "", "SPHINX"
    ds.StudyDate, ds.StudyTime = "20260101", "120000"
    ds.StudyID, ds.AccessionNumber, ds.ReferringPhysicianName = "PHANTOM", "", ""
    ds.StudyDescription = "SPHINX interoperability phantom"
    ds.ContentDate, ds.ContentTime = ds.StudyDate, ds.StudyTime
    ds.Manufacturer = "SPHINX synthetic generator"
    ds.add_new_private("SPHINX TEST", 0x0011, 0x01, "synthetic audit marker", "LO")
    return ds


def image(study, series, series_no, slice_no, frame, modality):
    ct = modality == "CT"
    ds = instance(study, series, series_no, slice_no,
                  CTImageStorage if ct else MRImageStorage, modality)
    ds.SeriesDescription = f"{modality} phantom series {series_no}"
    ds.FrameOfReferenceUID, ds.PositionReferenceIndicator = frame, ""
    ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    ds.ImagePositionPatient = [0, 0, 2 * (slice_no - 1)]
    ds.PixelSpacing, ds.SliceThickness = [0.8, 0.8], 2
    ds.PatientPosition, ds.Laterality = "HFS", ""
    ds.ImageType = ["DERIVED", "PRIMARY", "AXIAL"] if ct else ["DERIVED", "PRIMARY", "OTHER"]
    ds.BurnedInAnnotation, ds.LossyImageCompression = "NO", "00"

    y, x = np.indices((96, 96))
    radius = (x - 48) ** 2 + (y - 48) ** 2
    pattern = (3 * x + 7 * y + 23 * slice_no + 11 * series_no) % 512
    if ct:
        ds.KVP, ds.AcquisitionNumber = 120, series_no
        ds.RescaleIntercept, ds.RescaleSlope, ds.RescaleType = 0, 1, "HU"
        pixels = np.where(radius < 35 ** 2, pattern - 96, -1000).astype("<i2")
        syntax = JPEG2000Lossless
    else:
        ds.ScanningSequence, ds.SequenceVariant, ds.ScanOptions = "SE", "NONE", ""
        ds.MRAcquisitionType, ds.EchoTrainLength = "2D", 1
        ds.RepetitionTime, ds.EchoTime, ds.MagneticFieldStrength = 500, 15, 1.5
        ds.ImagingFrequency, ds.ImagedNucleus = 63.87, "1H"
        pixels = np.where(radius < 35 ** 2, pattern + 1200, 0).astype("<u2")
        syntax = JPEGLSLossless

    ds.set_pixel_data(pixels, "MONOCHROME2", bits_stored=12, generate_instance_uid=False)
    if series_no == 2:
        ds.compress(syntax, generate_instance_uid=False)
    # Compare against the generated samples before using the encoded object as a reference.
    if not np.array_equal(ds.pixel_array, pixels):
        raise ValueError(f"{modality} source codec did not round-trip the phantom samples")
    return ds


def item(**attributes):
    ds = Dataset()
    ds.update(attributes)
    return ds


def report_objects(study, source_image):
    pdf = instance(study, generate_uid(), 3, 1, EncapsulatedPDFStorage, "DOC")
    pdf.SeriesDescription, pdf.DocumentTitle = "Synthetic PDF", "SPHINX phantom summary"
    pdf.ConversionType, pdf.BurnedInAnnotation = "WSD", "NO"
    pdf.AcquisitionDateTime, pdf.ConceptNameCodeSequence = "", []
    pdf.MIMETypeOfEncapsulatedDocument = "application/pdf"
    stream = BytesIO()
    canvas = Canvas(stream, invariant=True)
    canvas.drawString(72, 720, "SPHINX synthetic phantom report for interoperability testing")
    canvas.save()
    pdf.EncapsulatedDocument = stream.getvalue()
    pdf.EncapsulatedDocumentLength = len(pdf.EncapsulatedDocument)

    sr = instance(study, generate_uid(), 4, 1, BasicTextSRStorage, "SR")
    sr.SeriesDescription = "Synthetic Basic Text SR"
    sr.ReferencedPerformedProcedureStepSequence = []
    sr.PerformedProcedureCodeSequence = []
    sr.CompletionFlag, sr.VerificationFlag, sr.PreliminaryFlag = "COMPLETE", "UNVERIFIED", "FINAL"
    sr.ValueType, sr.ContinuityOfContent = "CONTAINER", "SEPARATE"
    sr.ConceptNameCodeSequence = [item(
        CodeValue="PHANTOM", CodingSchemeDesignator="99SPHINX", CodeMeaning="Synthetic phantom report",
    )]
    reference = item(ReferencedSOPClassUID=source_image.SOPClassUID,
                     ReferencedSOPInstanceUID=source_image.SOPInstanceUID)
    sr.ContentSequence = [
        item(RelationshipType="CONTAINS", ValueType="TEXT",
             ConceptNameCodeSequence=[item(
                 CodeValue="NOTE", CodingSchemeDesignator="99SPHINX", CodeMeaning="Synthetic note",
             )],
             TextValue="Generated phantom. No clinical observations."),
        item(RelationshipType="CONTAINS", ValueType="IMAGE", ReferencedSOPSequence=[reference]),
    ]
    sr.CurrentRequestedProcedureEvidenceSequence = [item(
        StudyInstanceUID=study,
        ReferencedSeriesSequence=[item(SeriesInstanceUID=source_image.SeriesInstanceUID,
                                       ReferencedSOPSequence=[reference])],
    )]
    return pdf, sr


def fixture(modality, route):
    run = Path(tempfile.mkdtemp(prefix=f"run-interop-{modality.lower()}-{route}-", dir=demo.DATA))
    source = run / "source"
    source.mkdir()
    study, frame = generate_uid(), generate_uid()
    datasets = []
    for series_no in (1, 2):
        series = generate_uid()
        datasets.extend(image(study, series, series_no, number, frame, modality)
                        for number in (1, 2))
    if modality == "CT":
        datasets.extend(report_objects(study, datasets[0]))
    for number, ds in enumerate(datasets, 1):
        ds.save_as(source / f"{number}.dcm", enforce_file_format=True)
    instances = {item["sop"]: item for item in map(demo.fingerprint, demo.files(source))}
    manifest = {"study": study, "instances": instances, "route": route, "modality": modality}
    (run / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return run, manifest


def stow_multipart(objects):
    boundary = uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Type: application/dicom\r\n\r\n".encode() + data + b"\r\n"
        for data in objects
    ]
    data = b"".join(parts) + f"--{boundary}--\r\n".encode()
    return data, {
        "Content-Type": f'multipart/related; type="application/dicom"; boundary={boundary}',
        "Accept": "application/dicom+json",
    }


def stow(paths, manifest):
    data, headers = stow_multipart(path.read_bytes() for path in paths)
    request = Request(demo.DICOMWEB + "/studies", data, headers)
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
        successful = result.get("00081199", {}).get("Value", [])
        failed = result.get("00081198", {}).get("Value", [])
        uids = [item["00081155"]["Value"][0] for item in successful]
        if response.status != 200 or failed or sorted(uids) != sorted(manifest["instances"]):
            raise ValueError(f"STOW-RS unexpected HTTP {response.status} or SOP results: {result}")
    print(f"STOW-RS HTTP 200: {len(uids)} expected SOP instances")


def verify_decoded(source_paths, recovered_paths, label):
    source = {}
    for path in source_paths:
        original = dcmread(path)
        if "PixelData" in original:
            source[original.SOPInstanceUID] = original.pixel_array
    count = 0
    for path in recovered_paths:
        recovered = dcmread(path)
        if recovered.SOPInstanceUID in source:
            if not np.array_equal(source[recovered.SOPInstanceUID], recovered.pixel_array):
                raise ValueError(f"{label}: decoded samples changed for {recovered.SOPInstanceUID}")
            count += 1
    if count != len(source):
        raise ValueError(f"{label}: incomplete decoded-pixel comparison")
    print(f"{label}: {count}/{len(source)} decoded pixel arrays equal")


def send_to_route(paths, manifest, route):
    if route == "direct":
        demo.send(paths, demo.ARCHIVE_PORT, demo.ARCHIVE_AE, "SPHINX_SOURCE")
    elif route == "karnak":
        port = int(os.environ.get("SPHINX_KARNAK_DICOM_PORT", "11119"))
        demo.send(paths, port, "SPHINX_KARNAK", "SPHINX_SOURCE", dimse_timeout=80)
    else:
        stow(paths, manifest)


def exercise(modality, route):
    run, manifest = fixture(modality, route)
    print(f"{modality} via {route}: {run}", flush=True)
    paths = demo.files(run / "source")
    send_to_route(paths, manifest, route)
    s3 = verify_s3(run, manifest)
    verify_decoded(paths, s3.glob("*.dcm"), "S3 objects")
    attempt = demo.restore(run, manifest, keep_source=True)
    for folder, label in (("exported", "WADO export"), ("received", "Independent receiver")):
        objects = demo.files(attempt / folder)
        verify_decoded(paths, objects, label)
        compare_dataset_bytes(paths, objects, label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", choices=("CT", "MR"), action="append", help="default: both studies")
    parser.add_argument("--route", choices=("direct", "karnak", "stow"), action="append",
                        help="default: all three ingestion routes")
    args = parser.parse_args()
    demo.ready()
    failures = []
    for route in args.route or ("direct", "karnak", "stow"):
        for modality in args.study or ("CT", "MR"):
            try:
                exercise(modality, route)
            except (OSError, KeyError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                failures.append(f"{modality} via {route}: {error}")
                print(f"FAILED: {failures[-1]}", flush=True)
    if failures:
        parser.exit(1, f"{len(failures)} interoperability case(s) failed\n")


if __name__ == "__main__":
    main()
