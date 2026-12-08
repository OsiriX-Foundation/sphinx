# Optional OHIF archive viewer

OHIF displays synthetic studies from dcm4chee for the Phase 1 demo and for
visual checks after recovery. The optional [Compose overlay](../compose.ohif.yaml)
uses the official `ohif/app:v3.13.18` image pinned by multi-architecture digest.
This release was run on Linux ARM64 on an Apple Silicon Mac. The image also
publishes Linux AMD64. [OHIF release](https://github.com/OHIF/Viewers/releases/tag/v3.13.18) ·
[OHIF DICOMweb configuration](https://docs.ohif.org/configuration/datasources/dicom-web/)

## Start and open a study

From the repository root, after [local setup](../README.md#prerequisites-and-setup):

```sh
docker compose -f compose.yaml -f compose.ohif.yaml config --quiet
docker compose -f compose.yaml -f compose.ohif.yaml up -d --wait --wait-timeout 240
.venv/bin/python scripts/demo.py ingest
```

Open [the viewer](http://127.0.0.1:3000). Set `SPHINX_OHIF_PORT` to a free port
if needed. Use the worklist filters and open a study. In the viewer, double-click
a series thumbnail and scroll over the viewport to change slices. Use the
Window Level, Zoom and Pan toolbar buttons and drag within the viewport.

Use the same Compose project, env files and storage overlays for an existing
archive. Append `-f compose.ohif.yaml` at the end of the Compose options. The
first start with the overlay can recreate the archive container to attach one
extra network. Existing named volumes are reused.

```sh
# Isolated Silo and Karnak project, after its normal setup.
silo_viewer() {
  docker compose -p sphinx-karnak-demo --env-file .env --env-file .env.karnak \
    -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml \
    -f compose.karnak.yaml -f compose.ohif.yaml "$@"
}
silo_viewer up -d --wait --wait-timeout 240

# Dedicated SOS project, in the shell configured by the SOS runbook.
export SPHINX_OHIF_PORT=3301
sos_viewer() {
  docker compose -p sphinx-sos-test --env-file .env --env-file .env.karnak \
    -f compose.yaml -f compose.karnak.yaml -f compose.sos.yaml -f compose.ohif.yaml "$@"
}
sos_viewer up -d --wait --wait-timeout 240
```

[Silo and Karnak setup](karnak.md#start-the-isolated-project) · [SOS setup](exoscale-sos.md#configure-and-start)

Generate the representative CT and MR studies with the
[interoperability dependencies](test-results.md#dicom-interoperability-and-preservation--8-december-2026).
In the shell for the selected backend, run:

```sh
.venv/bin/python scripts/interop.py --route karnak
run=data/run-interop-REPLACE_ME
viewer=http://127.0.0.1:3301  # Use port 3000 for Silo.
.venv/bin/python scripts/ohif-smoke.py "$viewer" "$run"
uid="$(jq -er .study "$run/manifest.json")"
printf '%s/viewer?StudyInstanceUIDs=%s\n' "$viewer" "$uid"
```

The smoke test checks QIDO identifiers, WADO metadata, multipart instance and
frame retrieval, the pixel BulkDataURI when present, and blocked write/admin
requests. Open the printed URL in a browser to verify actual rendering.

## Replay a study and open the recovered archive

This example uses the folder of DICOM objects independently downloaded by
`karnak-demo.py s3 "$run"`. Select the exact `S3 evidence` directory printed
for that run. Use a fresh project name and free ports. Keep the saved fixture
manifest to validate the rebuilt catalogue and the independent receiver.

```sh
downloaded=data/run-interop-REPLACE_ME/karnak-s3-REPLACE_ME
objects="$(mktemp -d "$run/replay-input.XXXXXX")"
cp "$downloaded"/*.dcm "$objects/"
uid="$(jq -er .study "$run/manifest.json")"
project="sphinx-ohif-replay-$(date +%Y%m%d%H%M%S)"
replay() {
  SPHINX_OHIF_PORT=3302 docker compose -p "$project" --env-file .env \
    -f compose.yaml -f compose.recovery.yaml -f compose.ohif.yaml "$@"
}
replay up -d --wait --wait-timeout 240
SPHINX_HTTP_PORT=18080 SPHINX_DICOM_PORT=21112 \
  .venv/bin/python scripts/demo.py reingest "$run" "$objects"
SPHINX_HTTP_PORT=18080 SPHINX_DICOM_PORT=21112 \
  .venv/bin/python scripts/demo.py restore "$run" --keep-source
.venv/bin/python scripts/ohif-smoke.py http://127.0.0.1:3302 "$run"
printf 'http://127.0.0.1:3302/viewer?StudyInstanceUIDs=%s\n' "$uid"
```

The recovered dcm4chee supplies DICOMweb. The separate `SPHINX_RESTORE`
receiver verifies the restored objects via C-STORE. Use the terminal integrity
checks for preservation and the viewer for visual inspection.

## Configuration and security

The image's nginx serves the mounted [runtime configuration](../config/ohif/app-config.js)
and [reverse proxy](../config/ohif/nginx.conf). Its entrypoint is bypassed so
it cannot replace the mounted files. The only configured source is
`SPHINX Archive`. OHIF uses QIDO include fields, lazy series metadata,
server-rendered JPEG thumbnails and WADO-RS frames. The frame request
prefers original JPEG 2000 Lossless and JPEG-LS Lossless, with a raw-frame
fallback. dcm4chee handles media negotiation on retrieval.

nginx forwards the canonical `/dcm4chee-arc/aets/DCM4CHEE/rs/` paths to
`arc:8080` with the original host and query string. dcm4chee can therefore
generate absolute, same-origin BulkDataURIs. The proxy accepts GET and HEAD
on the selected QIDO/WADO study, series, instance, metadata, bulk-data,
frame and thumbnail/rendered paths. STOW-RS, legacy WADO-URI and archive
management are unavailable through the viewer. COOP and COEP enable
cross-origin isolation for the bundled decoders. No CORS overrides are needed.

The viewer has a dedicated Compose network shared with the archive and
receives no storage credentials. Silo and SOS are served through the same
DICOMweb configuration. Keep the service on loopback with synthetic data.
Production use would require authentication, authorization, encrypted
transport and appropriate audit controls. This viewer has no clinical
diagnostic certification as part of SPHINX.

## Verified viewer behavior

Chrome on Apple Silicon opened synthetic CT and MR on Silo, SOS and a
local catalogue-free replay archive. Both slices of each compressed series
rendered with their original JPEG 2000 Lossless or JPEG-LS Lossless frames
and local WebAssembly decoders. The default raw-frame request had previously
caused dcm4chee to decompress on retrieval. Independent SOS and receiver
verification checked the original encoded pixels and transfer syntaxes.

The tested Encapsulated PDF rendered in Chrome. The Basic Text SR fixture
was listed and preserved, but its OHIF view failed on an undefined
`ConceptNameCodeSequence` for the IMAGE content item. Use archive retrieval
for this SR. Multiplanar reconstruction and other browsers were untested.
[Detailed results and local evidence paths](test-results.md#ohif-viewer-and-recovery--8-december-2026)

## Stop

Use the same Compose command and options used at startup, for example
`sos_viewer stop ohif` or `replay stop ohif`. This stops the viewer alone.
Archive ingestion, retrieval and independent recovery use their existing
interfaces. Use `replay down` when finished with the isolated recovery
project to remove its containers and keep its volumes.
