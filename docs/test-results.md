# Test results · 23 November 2026

## Environment

Apple Silicon macOS (ARM64). The workspace started with IntelliJ metadata and
no Git repository. TCP ports 8080, 11112 and 11113 were free. No Docker CLI,
Compose plugin, daemon socket or desktop runtime was present on the host.
The test used Lima 2.3.0 with Virtualization.framework, Ubuntu 26.04 ARM64,
Docker Engine 29.10.0 rootless and Compose v5.8.0. The VM had four vCPUs, 6 GiB
of memory and a 25 GiB virtual disk. The published archive, LDAP and database
manifests included Linux AMD64 and ARM64. These runs used native ARM64 images
with no emulation.

The shell sandbox initially could not resolve public hosts. Upstream browsing
and the approved public downloads succeeded. The temporary VM's Ubuntu
package source had to be switched from HTTP to HTTPS to finish Docker
provisioning. No production endpoints or KHEOPS configuration were used.

## Commands and results

Commands below are shown using a local Docker CLI. During this session Docker
ran inside Lima. See [the S3 procedure](s3.md) for exact LDAP, bucket and SQL
commands.

| Command or check | Observed result |
| --- | --- |
| `docker compose config --quiet` and `docker compose up -d --wait --wait-timeout 180` | LDAP seed entry, PostgreSQL archive schema and archive QIDO health checks passed |
| `.venv/bin/python scripts/demo.py ready` | C-ECHO and study QIDO-RS passed through host loopback |
| `demo.py ingest`, `search`, `restore` on the filesystem project | Three successful C-STORE responses, one study and three indexed instances, three filesystem objects, source files deleted, three WADO parts and three successful C-STORE responses from the separate SCP |
| `dciodvfy <file>` on all three instances in the final S3 fixture | Recognized the Secondary Capture IOD, exited successfully with no errors. Warned about empty Laterality, which is unknown for these synthetic test patterns |
| `docker compose -f compose.yaml -f compose.s3.yaml config --quiet` and `up -d --wait` | S3 project healthy, private bucket created and jclouds descriptor applied |
| S3 catalogue query, `mc cat`, then `demo.py verify` | Three PostgreSQL location keys each resolved to a DICOM object in `sphinx-dicom`. The objects passed manifest verification. The S3 project's filesystem storage volume contained its setup marker and no DICOM files |
| S3 `restart arc`, `up -d --wait`, `demo.py ready`, `demo.py restore` | After readiness returned, source files were deleted. QIDO found the same study and three instances, WADO returned three objects and the independent SCP accepted all three |
| `docker compose down` for filesystem and S3 projects | Reproducible container/network teardown with the named volumes retained |
| `docker compose up -d --wait` and `demo.py search data/run-gr6rq77t` after filesystem shutdown | The original filesystem study and all three indexed instances survived Compose teardown. A fresh study also passed source-loss recovery |
| Host listener check after the final recovery | Only `127.0.0.1:8080` and `127.0.0.1:11112` remained published for SPHINX. The temporary SCP exited |

Each command above using `demo.py` ran through `.venv/bin/python scripts/demo.py`.
Recovery artifacts are under Git-ignored `data/`. Final filesystem run
`run-xaimi34o` and S3 run `run-m68c8m13` retain manifests and receiver output.
The S3 run also retains the three catalogue keys and direct S3 downloads.

| Object comparison | Study, series and SOP UIDs, original attributes and pixel bytes | Full dataset attributes and pixel bytes | Original transfer syntax | Identical Part 10 file SHA-256 |
| --- | ---: | ---: | ---: | ---: |
| Filesystem WADO and receiver (each) | 3/3 | 0/3 | 3/3 | 0/3 |
| Direct S3 downloads | 3/3 | 3/3 | 3/3 | 0/3 |
| S3 WADO and receiver (each) | 3/3 | 0/3 | 3/3 | 0/3 |

The transfer syntax was Explicit VR Little Endian (`1.2.840.10008.1.2.1`).
WADO added Issuer of Patient ID (`0010,0021`) under the default archive
configuration. The receiver preserved that additional attribute. File
identity and dataset equality were measured separately.

## Failures encountered and corrected

- The first DICOM smoke test assumed pynetdicom associations were context
  managers. The runner now releases the association explicitly. The rerun
  obtained three C-STORE success responses and verified all three outputs.
- The initial C-ECHO offered Explicit VR Little Endian only. The archive's
  verification context accepted Implicit VR Little Endian. The corrected
  C-ECHO passed on the archive and separate SCP. Compose now waits on a QIDO
  check as well.
- The first fixture missed Laterality. The validator diagnosed it and the
  final fixture encodes an empty value for unknown laterality.
- The first S3 download loop consumed its key list via Docker/SSH stdin after
  one object. Redirecting each `mc cat` call from `/dev/null` retrieved all
  three objects on the rerun.
- The former upstream MinIO binary returned HTTP 410 and image registry
  requests failed. The pinned Silo image pulled and ran successfully.
  [MinIO distribution note](https://github.com/minio/minio) · [Silo image](https://hub.docker.com/r/pgsty/silo/tags)

## Replay on this workstation

While the temporary VM exists, use the following in the repository root to
run Compose in the VM. Run the Python test commands on macOS. Only the
repository is mounted in the VM, read-only.

```sh
export LIMA_HOME=/tmp/sphinx-local-tools/vm
limactl=/tmp/sphinx-local-tools/lima/bin/limactl
docker() { "$limactl" shell sphinx-demo docker "$@"; }
docker compose ps
.venv/bin/python scripts/demo.py ready
```

The VM and its Docker volumes live under `/tmp/sphinx-local-tools`.
The filesystem project was left healthy and running. The S3 project was shut
down with its named volumes retained. The Compose files and instructions are
the reproducible deliverable.

## Fresh-environment recovery and catalogue-free replay

The archive disaster recovery drill ran on the same native ARM64 Docker
runtime. `scripts/recovery-drill.sh` used a one-study, two-series synthetic
fixture with three instances and three unique Compose projects. The filesystem
baseline stayed running on its existing ports. The drill used ports 18080 and
21112 on loopback and stopped only its own services.

| Command or check | Observed result |
| --- | --- |
| `demo.py ingest --multi-series` and baseline `restore --keep-source` | Three successful C-STORE responses, exact study/series/SOP UID coverage, three WADO objects and three receiver objects |
| `stop arc`, `pg_dump -Fc`, `slapcat -n 0` and `slapcat -b dc=dcm4che,dc=org` | Archive writes quiesced before the PostgreSQL and LDAP exports. Both LDAP configuration and directory data were captured |
| Source `stop db ldap`, then `mc find` and `mc cat` | Enumerated three keys and read three usable DICOM Part 10 objects without querying PostgreSQL |
| Fresh S3 bucket, `mc pipe` and `cmp` | All three restored keys and payloads matched the source bucket exactly |
| `pg_restore` and offline `slapadd` in the fresh project | Imported the catalogue, LDAP config and LDAP data into separate volumes. The fresh archive started with new WildFly and archive volumes |
| Rebuilt archive `ready` and `restore --keep-source` | C-ECHO passed. QIDO, WADO and the receiver each covered all three SOP Instance UIDs. All three WADO Part 10 files matched their pre-loss WADO files byte for byte |
| Clean project `reingest` and `restore --keep-source` | With the source and rebuilt projects stopped, three objects discovered by S3 listing produced three successful C-STORE responses. QIDO, WADO and independent receiver verification passed |
| Existing filesystem `ready`, `search`, and `restore --keep-source` | The earlier synthetic filesystem fixture remained discoverable and recoverable |

The final drill retained its artifacts in Git-ignored `data/archive-dr-qH5NdWO1`
and `data/run-wbd_y_7d`. The three drill projects were stopped with their
volumes intact. The first LDAP import failed without an explicit
`-F /etc/openldap/slapd.d`. The next attempt imported the LDIFs but slapd
could not read `cn=config.ldif` under its runtime UID. The successful run
applied the LDAP image's configured numeric UID/GID to both restored volumes.

### Assertion and DICOM audit

- QIDO checks the exact study match, instance count and SOP-to-series mapping.
  WADO and receiver verification reject missing, unexpected and duplicate SOP
  Instance UIDs. They also check the study and series UIDs, the consistency
  of the file-meta SOP identifiers, original dataset attribute values, and
  the SHA-256 of the pixel bytes. The drill requires transfer syntax to match
  and separately reports added tags, full dataset equality and file SHA-256
  equality.
- Direct S3 downloads kept all three source **encoded datasets** byte for
  byte. Comparing each Part 10 file by SOP UID showed differences in the
  file-meta group length, Implementation Class UID and Implementation Version
  Name. C-STORE sends the DICOM dataset, and the archive writes its own Part 10
  file meta. The source file and its stored representation therefore had
  different whole-file SHA-256 values for all three instances.
- For WADO and independent C-STORE recovery, all source attributes and pixel
  bytes matched and all three instances kept Explicit VR Little Endian.
  WADO added Issuer of Patient ID (`0010,0021`) which the receiver retained.
  Neither output matched the original source Part 10 files byte for byte.
- The default `demo.py restore` deletes files only under the generated run's
  `source/` directory. It checks accepted filenames, file types and manifest
  hashes and rejects symlinks. The new drill uses `--keep-source` and moves
  its own fixture into the evidence directory for comparison. The S3 LDAP
  setup overwrites the test project's `fs1` descriptor, so the script runs it
  only before the fresh source archive starts. The fresh target
  `pg_restore --clean` replaces the image-seeded catalogue schema in that
  target alone.

### Dependency outage checks

In a disposable S3 project holding the pilot synthetic study, `curl`
queried the study by UID and requested the WADO multipart DICOM study. The
filesystem baseline stayed available.

| Condition | QIDO | WADO |
| --- | --- | --- |
| All dependencies up | HTTP 200 | HTTP 200 |
| PostgreSQL stopped while archive running | HTTP 500 | HTTP 500 |
| PostgreSQL restarted | HTTP 200 | HTTP 200 |
| LDAP stopped while archive already initialized | HTTP 200 | HTTP 200 |
| Archive restarted with LDAP still stopped | HTTP 500 | HTTP 500 |
| LDAP restored, then archive restarted | HTTP 200 | HTTP 200 |

The cold LDAP outage logged `CommunicationException: ldap:389` and WildFly
service deployment failures. Warm LDAP outage results cover these two
requests only.

`dciodvfy` accepted all three final synthetic files. It warned about the
empty Laterality field for the test patterns, as in the original fixture.
Shell syntax checks, Python compilation and `git diff --check` also passed.

## Karnak integration · 8 December 2026

Native ARM64, Docker Engine 29.10.0 in the existing Lima VM and Compose
v5.8.0. The optional project ran Karnak v2.0.1, PostgreSQL 17.9 Alpine,
Redis 7.4.8 Alpine and Mailpit v1.34.1. Failure injection affected only
`sphinx-karnak-demo`. The shipped archive and LDAP images stayed at 5.35.2.

| Check | Observed result |
| --- | --- |
| Direct filesystem `demo.py ingest` and `restore`, before and after the integration | Both runs delivered and restored 3/3 SOP instances after simulated source loss. The two-series post-integration run passed. |
| Existing `scripts/recovery-drill.sh` | Fresh S3 archive rebuild and catalogue-free replay both restored all three instances. The copied S3 keys and object bytes matched the source bucket. |
| Compose readiness and authenticated API setup | All pinned services became healthy. Initial API-created routes were listed but the C-STORE association aborted before a status; restarting Karnak loaded the routes and resolved the issue. |
| `karnak-demo.py ingest`, `s3`, `report` | All three C-STORE responses were `0x0000`. QIDO and S3 contained the expected two series and all three SOP UIDs. The actual Mailpit HTML reported zero errors and zero warnings. |
| `karnak-demo.py ingest --issue`, `s3`, `report` | Three `0x0000` responses and complete QIDO/S3 evidence. The HTML identified Type 1 Conversion Type `(0008,0064)` missing in all three instances, with three errors and zero warnings. |
| Direct S3 dataset comparison for both studies | 6/6 preserved every dataset attribute and pixel byte, including Patient ID, issuer and the private block. All 6/6 encoded datasets were identical after skipping the Part 10 file meta. All used Explicit VR Little Endian. Complete Part 10 files matched 0/6. |
| WADO and independent C-STORE restoration with Karnak stopped | Both three-instance studies were retrieved after deleting their synthetic sources. WADO and receiver outputs each preserved 6/6 SOP UIDs, transfer syntaxes, full dataset attributes and pixel bytes. The issuer already present in these fixtures was preserved. |
| Mailpit stopped | Three `0x0000` responses and 3/3 matching objects in S3. Karnak logged a send error for the exact study. No matching mail arrived within 75 seconds after Mailpit returned. The release removes the in-memory study batch before the send attempt. |
| dcm4chee stopped | Karnak logged a connection failure and returned `0x0110`. The separate virtual report was captured. QIDO still found no study after the archive returned and before source resend. Resending the same UID returned `0x0000` and the object was verified in S3. |
| Silo stopped while dcm4chee stayed online | dcm4chee actually replied `0x0110` due to failed S3 access. Karnak returned `0x0110` and the virtual destination still sent a passing HTML report. |
| Stop and recreate Karnak after PostgreSQL and Redis restart | The API still listed the source and both destinations. Configured-AE C-ECHO passed. A fresh study returned three `0x0000` responses, matched all three S3 datasets, and produced a passing HTML report. |
| Direct synthetic STOW-RS to dcm4chee | HTTP 200 referenced three accepted instances. QIDO and direct S3 verification passed. That request used the archive endpoint and bypassed Karnak. |
| Deterministic quality checks | 16 unit tests, Python compilation, shell syntax, six Compose combinations, and the Git secret scan passed. |

The initial reference fixture lacked optional attributes from the SC Image
module and Karnak reported it missing, citing Document Class Code Sequence
and View Code Sequence. The final reference adds the applicable Type 3 Date
and Time of Secondary Capture. The altered fixture differs by removing
Type 1 Conversion Type and generating fresh identifiers. [DICOM PS3.3 C.8.6](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.6.html)

Evidence in this checkout is under `data/run-karnak-fp_hlcc3` (reference),
`data/run-karnak-vzcztunh` (missing Conversion Type),
`data/run-karnak-fcy6_ufg` (SMTP outage),
`data/run-karnak-6hzxrf87` (archive stopped),
`data/run-karnak-cbzuu8kw` (storage refusal) and
`data/archive-dr-vWL6uSMb` (existing recovery drill). These are local,
synthetic, Git-ignored artifacts. See the [runbook](karnak.md) for reproduction.

## DICOM interoperability and preservation · 8 December 2026

### Fixtures and reproduction

The interoperability runner creates original synthetic objects. CT uses
signed 12-bit samples and MR uses unsigned 12-bit samples in 16-bit pixel
containers. Each modality has two series of two single-frame 96 × 96
phantom images, with geometry and acquisition or reconstruction metadata.
One series per modality uses Explicit VR Little Endian. The other uses
JPEG 2000 Lossless for CT (`1.2.840.10008.1.2.4.90`) or JPEG-LS Lossless for
MR (`1.2.840.10008.1.2.4.80`). Source compression is tested by decoding each
fixture and comparing it to the generated array before ingest.

Each CT study also contains an original one-page synthetic Encapsulated
PDF and a Basic Text SR in separate series. The SR has a text item and an
image reference into the CT study. It has no signer. The code creates all
pixels, identifiers, private test values and report text under the
repository's [MIT license](../LICENSE). The fixture uses no external
scan, patient record, de-identified sample, or third-party PDF. Raw objects,
manifests, reports and logs are Git-ignored. These are transport and
preservation fixtures for classic DICOM IODs. Vendor acquisitions,
clinical content, enhanced or multiframe images, and signed report
preservation remain open. [DICOM CT](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.2.html) ·
[DICOM MR](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.3.html) ·
[Encapsulated documents](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.24.2.html) ·
[SR content](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.17.3.html)

Use the [local Karnak runbook](karnak.md) to start and configure the existing
`sphinx-karnak-demo` project. The optional generator dependencies use Python
3.12 or newer. The test ran on ARM64 Python 3.13.16 with the pinned codec
libraries listed in `requirements-interop.txt`.

```sh
.venv/bin/python -m pip install -r requirements-interop.txt
.venv/bin/python scripts/interop.py
# Or run just the JPEG 2000 study with the report objects through Karnak.
.venv/bin/python scripts/interop.py --study CT --route karnak
```

The runner uses fresh UIDs for each case. It retains source files for
direct comparison and saves each result under the printed run directory.
It verifies the exact SOP UID set and series relationships, checks every
original dataset attribute, compares encoded Pixel Data and hashes of
full files, and checks decoded image samples at S3, WADO and the independent
receiver. PDF bytes and the nested SR content and references are covered by
the attribute comparison. Direct S3 verification also measures raw dataset
identity after excluding the Part 10 header.

On workstations that use an `uv` virtual environment without pip, install
with `uv pip install --python .venv/bin/python -r requirements-interop.txt`.

### Observed results

| Route | CT, JPEG 2000, PDF and SR | MR and JPEG-LS |
| --- | --- | --- |
| Direct C-STORE to dcm4chee | 6/6 C-STORE success, archived and independently restored | 4/4 C-STORE success, archived and independently restored |
| C-STORE through Karnak v2.0.1 | 6/6 C-STORE success, archived and independently restored | 4/4 C-STORE success, archived and independently restored |
| Direct STOW-RS | HTTP 200 with all 6 expected SOP UIDs, archived and independently restored | HTTP 200 with all 4 expected SOP UIDs, archived and independently restored |

At each of the S3, WADO and independent receiver checkpoints, 30/30 objects
preserved the transfer syntax and original attribute values, and 24/24
images preserved encoded Pixel Data and exactly matched decoded samples.
The six report objects retained their payloads. Complete Part 10 files
matched 0/30 at each checkpoint. The tested routes produced no added or
changed dataset attributes.

Encoded datasets outside Part 10 file meta matched 27/30 at each
checkpoint. Each of the three Basic Text SR instances already differed in
its S3 copy, including on both routes that bypassed Karnak. A wire-encoding
audit showed defined-length sequences and items rewritten with undefined
lengths and delimiters. Re-encoding both forms with the same sequence
length rules made their dataset bytes identical. The text tree, image
reference, and Explicit VR Little Endian transfer syntax were preserved.
All three PDF payloads were byte-identical. No additional attribute
coercion or pixel transcoding was observed for these fixtures.

Karnak-forwarded CT and MR studies also restored with Karnak stopped.
The native MR report had zero errors and warnings. The CT study report
showed 15 errors and two warnings, all on the Basic Text SR. Examples
include graphic, temporal and measured-value attributes on content
items whose value types are CONTAINER, TEXT and IMAGE. The independent
`dciodvfy` checker from dicom3tools 20260927 found no errors in the 30 final
source objects. It warned about unknown laterality, the intentional
private marker and the local synthetic SR coding scheme. An earlier SR
fixture had two missing Type 2 sequences, which were added before the final
matrix. The remaining Karnak findings and the preservation results are
separate observations. [SR value types](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.17.3.2.html) ·
[dicom3tools](https://dclunie.com/dicom3tools.html)

The local matrix, source validation output, encoding audit, native HTML,
and restore logs are in the Git-ignored run directories and
`data/interop-evidence/`.

## Object storage portability · 8 December 2026

The [SOS overlay](exoscale-sos.md) was tested with placeholder credentials
in a disposable local OpenLDAP project. The archive was kept off for that
test. No authorized SOS test bucket or scoped key was available. Remote
TLS, signing, IAM access, storage, and recovery have no end-to-end evidence.

| Check | Observed result |
| --- | --- |
| Local OpenLDAP SOS initialization | Wrote the exact regional HTTPS descriptor with an existing-bucket flag, SigV2, virtual-host addressing, and strict hostname and certificate verification. Repeating initialization succeeded without mutation. Attempting to change the configured bucket failed. |
| Local Silo with custom bucket `sphinx-local-portability` | Fresh isolated deployment initialized the bucket. Three C-STORE successes, QIDO and direct byte-preserving S3 reads passed. After archive restart the WADO response and separate receiver each recovered all three. WADO added the previously documented issuer tag for this fixture. |
| Existing Silo and Karnak project | All six CT/MR interoperability cases passed via direct C-STORE, Karnak C-STORE and direct STOW-RS. All 30 SOP instances restored. The checks preserved the 24 encoded and decoded images and six PDF/SR objects. |
| Existing recovery drill | Fresh-environment archive reconstruction and catalogue-free replay both passed against local Silo. |
| Deterministic checks | Storage initialization rejects HTTP SOS, disabled TLS verification, zone mismatch, unrelated bucket names, and a change to an already configured bucket. The SOS verifier passes an explicit HTTPS endpoint and region to a GET-only client. Checks passed for 20 unit tests and eight Compose combinations. |

Local session logs are in Git-ignored `data/sos-evidence/`. The next remote
check is the same interoperability matrix followed by archive restart and,
if authorized, a catalogue-free replay from the dedicated SOS test bucket.

The follow-up setup checks verified an optional per-run object prefix in
disposable local LDAP. A repeat initialization preserved the same prefix.
The SOS gateway can publish separate loopback ports so the existing local
Silo gateway can keep running. The 21-test unit suite, nine Compose checks,
and the existing Silo archive, gateway and Mailpit readiness checks passed.

## Live Exoscale SOS · 8 December 2026

The isolated Compose project used dcm4chee 5.35.2, Karnak v2.0.1 and a
pre-existing private test bucket in `ch-gva-2`. The archive used
jclouds path-style SigV2 over HTTPS with certificate and hostname checks.
Independent reads used a named AWS CLI v2 profile with SigV4 and the
same authorized regional endpoint. The dedicated Exoscale CLI account,
AWS files and application environment were configured under
`~/.config/sphinx/` with owner-only permissions. Existing CLI defaults
remained in place.

| Check | Observed result |
| --- | --- |
| Connectivity and permissions | `HeadBucket` and `GetBucketLocation` both reported `ch-gva-2`. A prefix-scoped list succeeded. A conditional PUT and independent GET for one 48-byte synthetic probe matched SHA-256. |
| Bucket metadata | Versioning and Object Lock were enabled. The API returned no default retention rule. The probe returned a version ID. Bucket settings, retention, IAM and object versions were left unchanged. |
| Six-case CT/MR matrix | All 30 SOP instances passed direct C-STORE, Karnak C-STORE or direct STOW-RS, QIDO and PostgreSQL location coverage, independent SOS downloads, WADO-RS and independent restoration. |
| Original content | Transfer syntax and parsed attributes matched on 30/30 objects. All 24 images preserved encoded pixels and decoded sample values. All six PDF/SR objects retained their payloads and references. |
| Encoded identity | Full Part 10 hashes matched 0/30 on S3. Excluding file meta, dataset bytes matched 27/30. The other three objects were Basic Text SRs whose dataset bytes matched after normalizing sequence and item lengths. The PDF payload bytes matched. |
| Native HTML | The MR report had 0 errors and 0 warnings. The CT study report flagged the same 15 errors and two warnings on Basic Text SR as the local interoperability run. Archive and restore verification still passed. |
| Restart and gateway independence | After restarting the archive with Karnak stopped, WADO-RS and the independent receiver each verified all 10 SOPs from the two Karnak-forwarded studies. |
| Catalogue-free recovery | With the original archive and PostgreSQL stopped, AWS CLI discovered and downloaded all 30 objects under the run prefix. Each GET returned a version ID. Re-ingestion into a fresh filesystem archive rebuilt the catalogue, and all 30 instances passed WADO-RS and independent restoration. The fixture manifests served as comparison evidence. |

The initial ingestion wrote to date-based paths because the legacy
`dcmProperty: pathFormat` value did not set the archive's native path
formatter. The independent verifier stopped on those keys. One catalogue
query in that attempt also timed out. Setting the release's LDAP
`dcmStoragePathFormat` for the same bucket and restarting the archive
fixed prefix enforcement. The fresh matrix passed. Earlier synthetic writes
were left in place. [Pinned LDAP mapping](https://github.com/dcm4che/dcm4chee-arc-light/blob/5.35.2/dcm4chee-arc-conf-ldap/src/main/java/org/dcm4chee/arc/conf/ldap/LdapArchiveConfiguration.java)

The final 30 objects under the test prefix totalled 293,612 bytes,
plus the separate 48-byte probe. The initial six studies also wrote 30
objects outside that prefix. Using the published 128 KiB per-object
minimum, 61 small objects represent about 7.6 MiB of billable storage.
A month at published Standard Tier 1 rates is about 0.00015 in the
account's billing currency before egress. Payload egress for the successful
matrix, restart check and prefix inventory was about 1 MiB. No delete,
retention or legal-hold operations were exercised. Path-style access was
tested against SOS. Virtual-host addressing remains a local configuration
check. [Exoscale billing](https://community.exoscale.com/platform/billing/) ·
[Minimum billable object size](https://www.exoscale.com/object-storage/)

Reproduction commands are in the [SOS runbook](exoscale-sos.md). Local
evidence is under Git-ignored `data/sos-evidence/`.

## OHIF viewer and recovery · 8 December 2026

OHIF v3.13.18 and dcm4chee 5.35.2 ran on Docker Engine 29.10.0 (Linux ARM64)
and Compose v5.8.0 on Apple Silicon. Google Chrome 158.0.8127.88 was exercised
with Playwright Core on the host. Browser automation was local to the test
environment. The committed HTTP smoke test uses Python's standard library.

| Archive | Browser result | Archive or recovery verification |
| --- | --- | --- |
| Local Silo, port 3000 | Worklist, two CT and two MR image series, both slices per compressed series | HTTP smoke passed for CT (4 series, 6 instances) and MR (2 series, 4 instances) |
| Dedicated Exoscale SOS, port 3301 | Same CT/MR rendering, patient and study description filters, thumbnails, window/level, zoom and pan | AWS CLI independently downloaded 10 matching objects. Transfer syntax and original attributes matched for all objects. Encoded pixels and decoded pixel arrays matched in all 8 image instances |
| Fresh local replay, port 3302 | Recovered CT opened from the worklist, and both CT and MR rendered without Karnak | Replayed the 10 downloaded SOS objects into an empty catalogue. WADO and the independent receiver returned all 10 with matching attributes, transfer syntax and encoded pixels. The receiver's 8 decoded pixel arrays matched the sources |
| Silo with OHIF stopped | Viewer HTTP endpoint unavailable | A fresh direct C-STORE run ingested, retrieved and restored all 3 instances |
| Local recovery baseline without the overlay | No viewer in the project | `bash scripts/recovery-drill.sh` passed coordinated restore and catalogue-free replay, 3/3 instances on each path |

The browser observed same-origin QIDO and WADO requests and native frame
parts marked `image/jp2` with transfer syntax `1.2.840.10008.1.2.4.90`
and `image/jls` with `1.2.840.10008.1.2.4.80`. Both bundled WebAssembly
decoders loaded successfully. The recorded slices had distinct rendered
pixel patterns. The six image cases had no blocking JavaScript, failed
critical network requests, CORS or missing decoder errors. An earlier
raw-frame request had dcm4chee decompress the image for retrieval. The
final media preferences loaded the compressed frames in Chrome, and
the separate preservation check verified the archived DICOM objects.
Regenerated Part 10 metadata and equivalent Basic Text SR sequence encoding
accounted for previously recorded byte differences.

The SOS Encapsulated PDF displayed its one-page synthetic report. The Basic
Text SR appeared in the study, but opening it failed in the OHIF SR
component when it accessed an undefined `ConceptNameCodeSequence` on
the IMAGE content item. The archive and independent receiver preserved
the SR. Multiplanar reconstruction and additional browsers were untested.

The HTTP smoke script checked the runtime config, COOP/COEP, QIDO study,
series and instance UID sets, WADO metadata and multipart retrieval. It
followed an absolute, same-origin pixel BulkDataURI successfully and checked
blocked write methods, admin paths and upstream 404 handling. Run it as
`python3 scripts/ohif-smoke.py <viewer-origin> <synthetic-run-directory>`.
The [runbook](ohif.md) has the startup and replay commands.

Local evidence under `data/ohif-evidence/` includes `study-list.png`,
`silo-ct.png`, `silo-mr.png`, `sos-ct.png`, `sos-mr.png`,
`recovered-ct.png`, `recovered-mr.png`, `sos-pdf.png`,
`browser-final-matrix.log`, `sos-and-replay-verification.log` and
`fresh-sos-replay.log`. Screenshots and runtime files are Git-ignored.

## SPHINX integrated meeting rehearsal · 8 December 2026

The integrated runner was exercised on the Apple Silicon Mac with Docker
Engine 29.10.0, Compose v5.8.0 and Chrome 158.0.8127.88. It reused
dcm4chee 5.35.2, Karnak 2.0.1 and OHIF 3.13.18. Each profile seeded CT,
MR, reference and intentional-issue studies. A second seed run verified
and reused all four exact study UIDs in each archive.

| Check | Exoscale SOS | Local Silo |
| --- | --- | --- |
| Startup and status | Compose health, QIDO, archive C-ECHO, Karnak listener and destination C-ECHO, Mailpit, authorized SOS prefix listing and OHIF passed | Same checks using the isolated Silo bucket and cached images |
| Fresh MR through Karnak | 4/4 C-STORE success responses, 2 series, 4 standalone DICOM objects independently downloaded, 4 decoded arrays matched | 4/4 C-STORE success responses, same catalogue and object checks for a different synthetic study |
| Native MR report | Zero errors and warnings, actual message observed after 52.43 s of polling | Zero errors and warnings, actual message observed after 50.43 s of polling |
| Standard MR restore | 4/4 SOPs, 46,338 bytes received, 1.14 s of WADO, C-STORE and integrity checks | 4/4 SOPs, 46,338 bytes received, 0.67 s |
| Intentional conformance failure | Three missing Conversion Type errors, 3/3 archived and restored, 6,486 bytes received in 0.91 s | Same issue on separate UIDs, 3/3 archived and restored, 6,486 bytes received in 0.60 s |
| Browser | Worklist and seeded CT and freshly ingested MR rendered in Chrome with original JPEG 2000 and JPEG-LS frames | Seeded CT and MR rendered with both native syntaxes without SOS |
| Recovery independence | Fresh recovered archive supplied OHIF and the independent receiver without Karnak | Both Karnak and OHIF were stopped. WADO and independent restoration verified a complete four-instance MR in 0.68 s |

The new SOS CT also preserved all six instances in S3, WADO and the independent
receiver, including the Encapsulated PDF and Basic Text SR. The four decoded
image arrays and original transfer syntaxes matched. The CT report recorded
15 errors and two warnings for Basic Text SR as in the earlier matrix.
The viewer continues to have a separate Basic Text SR rendering limitation.

The first parallel rehearsal OOM-killed the SOS archive on the 5.76 GiB
Docker VM. The sender saw `0x0110` for the failed C-STORE. The isolated
Silo demo was completed and stopped, then SOS was restarted and the
rehearsal passed. The runner now checks the archive route from Karnak's
pinned C-ECHO API. The archived MRI, report and receiver timings are from
the successful rehearse-through, and the original full SOP set was
verified before counting it as stored.

The timed catalogue-free rehearsal started a fresh local archive from the
independently downloaded SOS inventory, with an empty catalogue confirmed
by QIDO. The six studies totalled 30 source objects and 293,612 bytes.
Archive startup took **26.48 s**. Re-ingestion and QIDO coverage checks
took **3.19 s**. WADO and independent C-STORE receiver checks took **5.15 s**.
All 30 SOP instances, parsed original attributes and transfer syntaxes
matched, along with encoded pixels and all 24 decoded image arrays.
Chrome rendered recovered CT and MR from the fresh DICOMweb endpoint.
The timings exclude the remote inventory and download from the earlier
catalogue-loss exercise. They apply to this fixture set and this Mac.

Local evidence under `data/demo-evidence/` includes the live rehearsal and
replay logs, overview and study list, CT and MR slices, native pass/fail
reports, and screenshots of the recorded SOS and independent receiver output.
The primary SOS project and the recovered archive were left running.

## SPHINX DICOMweb ingress · 9 December 2026

The acceptance client generated a fresh examination with three CT images and
an Encapsulated PDF, one study and two series. Python verified the certificate
and loopback IP before authenticating. dcm4chee ran release 5.35.2, with
NGINX 1.30.8 on Docker 29.10.0 and Compose 5.8.0 in the local ARM64 Lima
environment. The test stack used its own projects, volumes and unused
Docker subnets because the VM's automatic address pools were exhausted.

| Scenario | Observed result |
| --- | --- |
| Silo with Karnak running | HTTP 200, 4 successful, 0 failed, warned, unknown or unexpected. QIDO matched the study, two series and all four instances. Four independently read Silo objects, WADO objects and independent C-STORE receiver objects matched the original IDs, attributes, transfer syntax and payload. Three decoded pixel arrays matched in each set. |
| Silo with Karnak stopped | A fresh examination passed with the same counts and integrity results. |
| Authorized Exoscale SOS | Fresh four-instance examination returned HTTP 200 with four successes and zero failed, warned, unknown or unexpected. QIDO matched the hierarchy. AWS CLI independently downloaded all four catalogued objects from the authorized `osirix-sphinx` prefix. S3, WADO and the independent receiver matched the original attributes, transfer syntax and PDF. Three decoded pixel arrays matched in each set. OHIF HTTP smoke passed. |
| OHIF | Live read-only HTTP smoke passed for both Silo runs. Chrome 158 opened the three-slice CT and the PDF viewer for Silo and SOS examinations. |
| Verified-TLS curl | HTTP 200 and four Referenced SOP entries. Python rejected the loopback certificate with the default trust store. |
| Missing and invalid authentication | HTTP 401 with Basic challenge for a valid STOW media type. |
| Methods and paths | HTTP 405 with `Allow: POST` for GET, HEAD, PUT, PATCH, DELETE and OPTIONS on STOW. HTTP 404 for native archive/admin paths, retrieval, traversal-normalized and encoded aliases, and external readiness. |
| Invalid request media type or oversized request | HTTP 415 for single-part DICOM; HTTP 413 over the configured 1 MiB test limit. |
| Malformed multipart (no delimiters) | Native HTTP 500 passed through unchanged. No SOP acknowledgement. |
| Chunked mixed multipart | HTTP 202. One successful SOP and one failed SOP missing Series Instance UID, reason 272 (`0x0110`). No warnings or unknowns. QIDO and Silo contained only the successful object. |
| Client interruption | Closed authenticated TLS before completing the first part. The study was absent from QIDO. |
| Archive stopped | HTTPS liveness stayed 204. Internal readiness and STOW timed out with HTTP 504. All four expected SOPs remained unacknowledged, and the study was absent after restarting the archive. |
| Identical SOP retransmission | HTTP 200 with one success and zero failed, warned or unknown. |
| Conflicting SOP retransmission under the same UID | HTTP 200 with one success and zero failed, warned or unknown. WADO and Silo retained the original pixels and the catalogue retained its single object key. |
| Existing Karnak validation with ingress active | The C-STORE reference fixture reached the archive destination and produced native HTML in Mailpit with zero errors and warnings. |
| Existing direct C-STORE with ingress active | Three successful archive C-STORE and three independent receiver C-STORE responses. WADO and the receiver preserved the original attributes, pixels and transfer syntax. dcm4chee added Issuer of Patient ID to this separate fixture. |
| Gateway logs | No tested credentials, DICOM route targets, fixture identifiers or payload markers appeared in the Nginx container logs. |

The Silo and SOS downloads matched the encoded datasets byte for byte after
excluding Part 10 file meta. Full Part 10 file hashes differed. The
Encapsulated Document attribute matched through S3, WADO and the independent
receiver. The gateway relayed dcm4chee's HTTP native-path retrieval
references inside the STOW JSON, as shown in the
[integration contract](global-access-integration.md#acknowledgement-examples-and-reconciliation).
Warning classification was exercised in a unit test. The live archive
returned no warnings for these fixtures. IOD conformance of the STOW
fixture, signed reports, real RIS behaviour and production durability
remain untested. The SOS run used the existing bucket and restricted
credentials. Failure injection was confined to Silo. The four SOS objects
remain in the authorized prefix.
