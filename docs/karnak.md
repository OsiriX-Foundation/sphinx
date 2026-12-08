# Optional Karnak ingestion and validation

This local Phase 1 extension sends each synthetic C-STORE instance through
Karnak to dcm4chee and to Karnak's native DICOM Validator. dcm4chee indexes
the instance in PostgreSQL and writes the DICOM object to Silo. The validator
collects conformance findings for the study and emails an HTML report to
Mailpit. Search, retrieval, S3 recovery and independent restoration use the
same archive and tools as the existing demonstrator.

## Start the isolated project

Prepare Python and the base `.env` as in the [README](../README.md), and add
the two non-empty local S3 values from the [S3 runbook](s3.md). From the
repository root, create a private env file for Karnak once.

```sh
if [ ! -e .env.karnak ]; then
  (umask 077
   for name in DB_PASSWORD DB_KEY ADMIN_PASSWORD; do
     printf 'SPHINX_KARNAK_%s=%s\n' "$name" "$(openssl rand -hex 24)"
   done > .env.karnak)
fi

kcompose() {
  docker compose -p sphinx-karnak-demo --env-file .env --env-file .env.karnak \
    -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml -f compose.karnak.yaml "$@"
}
kcompose config --quiet
kcompose up -d --wait --wait-timeout 240
kcompose ps
```

This starts `sphinx-karnak-demo` with its own volumes and leaves the
filesystem and S3 service deployments available on their existing ports.
The existing S3 initialization jobs create the bucket and configure LDAP
before dcm4chee starts. The extension adds `nroduit/karnak:v2.0.1`,
`postgres:17.9-alpine`, `redis:7.4.8-alpine` and `axllent/mailpit:v1.34.1`.
Karnak's dedicated PostgreSQL volume stores the gateway configuration.
Keep `SPHINX_KARNAK_DB_PASSWORD` and `SPHINX_KARNAK_DB_KEY` with that volume.
Redis provides a cache. Mailpit uses local capture without relay or forwarding
configuration. Its SMTP port, Redis and both database ports are internal.
The local demo uses synthetic data only. [Karnak installation](https://karnak.weasis.org/en/installation/) · [Mailpit](https://github.com/axllent/mailpit/releases/tag/v1.34.1)

| Endpoint | Local address | Internal route |
| --- | --- | --- |
| Karnak management | `http://127.0.0.1:28080`, user `admin` | `karnak:8080` |
| Karnak C-STORE | `SPHINX_KARNAK` at `127.0.0.1:11119` | `karnak:11119`, calling AE `SPHINX_SOURCE` |
| Archive C-STORE | `DCM4CHEE` at `127.0.0.1:41112` | `arc:11112` |
| Archive DICOMweb | `http://127.0.0.1:29080/dcm4chee-arc/aets/DCM4CHEE/rs` | `arc:8080` |
| Mailpit | `http://127.0.0.1:28025` | SMTP `mailpit:1025` |
| Independent receiver | `SPHINX_RESTORE` at `127.0.0.1:11113` during restore | Host-side test process |

## Configure routing

Run the setup once after Compose reports the service ready. At the password
prompt, use the value of `SPHINX_KARNAK_ADMIN_PASSWORD` from `.env.karnak`.
The script uses the v2.0.1 OpenAPI with built-in admin authentication. It
creates missing entries and verifies matching entries on repeat runs. It
reports differences so they can be reviewed in the portal.

```sh
.venv/bin/python scripts/configure-karnak.py
kcompose restart karnak
kcompose up -d --wait --wait-timeout 120 karnak
.venv/bin/python scripts/configure-karnak.py --check
.venv/bin/python scripts/karnak-demo.py ready
```

The restart after creating routes matters in v2.0.1. In the first test, the
API listed both destinations but DICOM associations aborted at the first
C-STORE. After restart the gateway loaded the persisted routes and forwarded
successfully. For later sessions with existing routes, start the project and
run the two readiness checks. The release API exposes routing CRUD, plus
profile import and export. The demo uses routing CRUD for reproducibility.
[Release OpenAPI](https://github.com/nroduit/karnak/blob/v2.0.1/api-collection/karnak-api.openapi.yaml)

In the portal, the equivalent configuration is under **Gateway**. Create a
forward node with AE `SPHINX_KARNAK` and add a source with AE
`SPHINX_SOURCE`, leaving hostname validation off for local testing. Add two
enabled DICOM destinations.

- **SPHINX_ARCHIVE** is the description of the `DCM4CHEE` destination on
  `arc:11112`. Leave transfer syntax at **Keep original**, concurrent
  connections at 1 and C-STORE response timeout at the upstream default
  (60 seconds). Leave conditions, SOP filters, notifications, reports,
  tag morphing, and de-identification disabled. Karnak negotiates transfer
  syntax with the destination. The preservation check covers Explicit VR
  Little Endian accepted by both hosts.
- **SPHINX_VALIDATION** is the description of the virtual destination.
  The DICOM addressing placeholders are `SPHINX_VALIDATE` at
  `127.0.0.1:9`. Enable **Virtual destination (report only, discard DICOM)**,
  enter `validation@sphinx.test` under conformance report recipients and
  enable **Check value content conformity** and **Deep sequence validation**.
  The recursion limit is the upstream default of 8. Leave OCR, conditions,
  SOP filters, notifications, tag morphing and de-identification off.
  The virtual route validates the received dataset and generates no
  outgoing DICOM transfer. [Gateway](https://karnak.weasis.org/en/userguide/gateway/) · [Destinations](https://karnak.weasis.org/en/userguide/gateway/destinations/)

Karnak sends native HTML from `karnak@sphinx.test`. The Compose override uses
the documented report idle threshold of 5 seconds for the short synthetic
fixture. The pinned release scans idle studies about once a minute, so test
polling allows 95 seconds. Upstream defaults are a 300-second idle threshold
and a four-hour maximum batch lifetime. A later arrival can generate a
follow-up report. Mailpit is a testing inbox. The verifier obtains the actual
HTML through the Mailpit API and saves a local copy with the synthetic fixture.
[Reporting](https://karnak.weasis.org/en/userguide/conformancereport/) ·
[Release report scheduler](https://github.com/nroduit/karnak/blob/v2.0.1/src/main/java/org/karnak/backend/service/ConformanceReportService.java) ·
[Mailpit API](https://mailpit.axllent.org/docs/api-v1/)

## Demonstrate archive, conformance and restore

```sh
.venv/bin/python scripts/karnak-demo.py ingest
# Substitute the printed run directory.
run=data/run-karnak-REPLACE_ME
.venv/bin/python scripts/karnak-demo.py s3 "$run"
.venv/bin/python scripts/karnak-demo.py report "$run"
kcompose stop karnak
SPHINX_HTTP_PORT=29080 SPHINX_DICOM_PORT=41112 \
  .venv/bin/python scripts/demo.py restore "$run"
kcompose up -d --wait --wait-timeout 120 karnak
```

Open the matching message in Mailpit or the saved `conformance.html` in the
run directory. The report check matches the full Study Instance UID, series
UIDs and counts, instance total, SOP class, transfer syntax and error
details. The S3 check separately queries QIDO, downloads the study's objects
directly from the bucket and compares original attributes (including Patient
ID, issuer and a private element), pixel bytes, transfer syntax, complete
files and the encoded datasets after Part 10 file meta. Run S3 verification
before `restore` deletes the source. Use `--keep-source` to retain the
synthetic files.

Repeat with `ingest --issue` to omit the Type 1 **Conversion Type**
`(0008,0064)` from all three instances. The files retain the transport
identifiers and pixel data. The reference fixture includes the date and time
of secondary capture, which are applicable Type 3 attributes for these
synthetic captures. [DICOM PS3.3 C.8.6](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.6.html)

## Interpret and reproduce failure checks

Treat source acknowledgment, verified archive completeness, conformance and
mail delivery as separate observations. For this single archive route,
Karnak v2.0.1 waits for the destination C-STORE response. The release
normalizes destination warnings to success, maps destination out-of-resources
or a response timeout to `0xA700`, and maps other DIMSE errors to `0x0110`.
Use QIDO and direct S3 reads to verify the complete expected instance set.
Karnak's report covers the instances observed by its virtual route.
[Upstream C-STORE status mapping](https://karnak.weasis.org/en/userguide/gateway/destinations/#what-the-source-receives)

- **SMTP failure**. Stop only `mailpit` in this project, send a fresh study
  and run the S3 check. In `kcompose logs karnak`, wait for
  `Cannot send the conformance report of study` for that exact UID. Bring
  Mailpit back with `kcompose up -d --wait mailpit` and run
  `scripts/karnak-demo.py report "$run" --absent --timeout 75` using the
  virtual environment. The bounded check observes the inbox after recovery.
- **Archive unreachable**. Stop only `arc`, run
  `scripts/karnak-demo.py ingest --single --status 0110` with the virtual
  environment and check the report separately. Bring the archive back with
  `kcompose up -d --wait arc`. Query the failed study UID in QIDO before
  retrying. Run `scripts/karnak-demo.py resend "$run"` to send the same
  source instance again, then verify its QIDO and S3 presence. Retain the
  source until the archive succeeds.
- **Storage refusal**. With the archive running, stop only `s3` in the
  disposable project. Send a fresh single instance as in the archive-outage
  check. Observe dcm4chee's C-STORE response in `kcompose logs karnak` and
  compare it to the response at the source. Start Silo again with
  `kcompose up -d --wait s3` and check the valid fixture's report separately.
- **Persistence**. Stop `karnak`, restart `karnak-db` and `karnak-cache`,
  then start `karnak` with `up -d --wait`. Run the configuration check and
  send a fresh study. Confirm the archive and report independently.

See [test results](test-results.md#karnak-integration--8-december-2026) for
observed outcomes and [open checks](blockers.md) for the remaining limits.
The deployment has no SPHINX retry queue. A sender should retain its objects
until it can reconcile delivery. A mail error can leave the verified backup
intact with no report. A report can arrive when the archive failed.

## RIS and shutdown

The gateway receives inbound DIMSE C-STORE and can forward outbound DIMSE
C-STORE or outbound STOW-RS. The official v2.0.1 gateway interfaces
describe a DICOM listener for ingestion. The outbound STOW-RS destination
does not establish an inbound STOW-RS endpoint. The proposed Global Access
RIS path can POST directly to dcm4chee's STOW-RS resource and share the same
archive and recovery process. It bypasses the native validation path in
this configuration. Confirm the report encoding, signing, linkage,
authentication, and retry contract with Global Access before connecting it.
[Karnak gateway protocols](https://karnak.weasis.org/en/index.html) ·
[dcm4chee STOW-RS](https://github.com/dcm4che/dcm4chee-arc-light/wiki/Store-objects-with-STOW-RS)

```sh
kcompose down
```

Shutdown retains the archive and Karnak named volumes. Mailpit's inbox is
disposable when the container is removed. Synthetic downloads, manifests
and report HTML are under Git-ignored `data/`.
