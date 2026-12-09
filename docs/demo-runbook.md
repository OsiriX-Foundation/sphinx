# SPHINX meeting runbook

Use the Exoscale SOS profile for the main demonstration and the local Silo
profile if the network is unavailable. Each has its own Compose project,
volumes, ports and synthetic study IDs. The replay archive is a separate
local project.

## Before the meeting

1. Start the Docker engine and check `docker compose version` and `docker info`.
   On the rehearsal Mac, run `. data/demo-session.sh` from the repository root
   to select the existing Docker socket and the private SOS file. That local
   file is Git-ignored. Keep the rehearsal VM running for the meeting. Host
   reboot recovery was untested. On another host, select its Docker context and set
   `SPHINX_SOS_ENV` to the private file described in the [SOS setup](exoscale-sos.md#configure-and-start).
2. Prepare `.env` and `.env.karnak` using the [base setup](../README.md#prerequisites-and-setup)
   and the [Karnak setup](karnak.md#start-the-isolated-project). Install the test
   dependencies with `.venv/bin/python -m pip install -r requirements-interop.txt`
   in a Python environment supported by those pinned packages. The rehearsal
   used Python 3.13. Install AWS CLI v2 for SOS and use Chrome for the verified viewer path.
3. While online, run `bash scripts/sphinx-demo.sh local pull` if the Docker
   images are missing. `up` uses the cached images. Prepare SOS while its
   restricted credentials are available. In the private SOS file, set both
   `SPHINX_SOS_BUCKET` and `SPHINX_SOS_CONFIRMED_BUCKET` to `osirix-sphinx`.
   Set `SPHINX_SOS_PREFIX` to the separate, authorized object key prefix
   for that bucket. Start one full profile at a time on the rehearsal Mac.

```sh
. data/demo-session.sh  # Rehearsal Mac only.
bash scripts/sphinx-demo.sh exoscale up
bash scripts/sphinx-demo.sh exoscale status
bash scripts/sphinx-demo.sh exoscale seed
```

`up` starts the project, verifies the two persisted Karnak destinations and
restarts the gateway if routes were just created or the destination echo fails.
`status` checks the Compose health of the services, archive and gateway C-ECHO,
Karnak's C-ECHO to dcm4chee, Mailpit, a scoped storage listing and a live OHIF
QIDO query. `seed` creates four small studies (CT, MR, reference and intentional
issue) on first use and reuses their exact UIDs after verifying QIDO. Keep the
ignored `data/demo-exoscale/` and `data/demo-local/` state with their generated
fixture directories. A partially archived seed fails explicitly for review.

| Service | Exoscale SOS | Local Silo |
| --- | --- | --- |
| SPHINX overview | [3301](http://127.0.0.1:3301/sphinx.html) | [3000](http://127.0.0.1:3000/sphinx.html) |
| OHIF worklist | [3301](http://127.0.0.1:3301/) | [3000](http://127.0.0.1:3000/) |
| dcm4chee DICOMweb | [39080](http://127.0.0.1:39080/dcm4chee-arc/aets/DCM4CHEE/rs/studies?limit=1) | [29080](http://127.0.0.1:29080/dcm4chee-arc/aets/DCM4CHEE/rs/studies?limit=1) |
| Karnak administration | [38080](http://127.0.0.1:38080/) | [28080](http://127.0.0.1:28080/) |
| Karnak C-STORE · `SPHINX_KARNAK` | `127.0.0.1:21119` | `127.0.0.1:11119` |
| Mailpit | [38025](http://127.0.0.1:38025/) | [28025](http://127.0.0.1:28025/) |

## Live demonstration · 5–10 minutes

Run from the same terminal. Use a single live ingestion to keep the default
run selection consistent.

```sh
bash scripts/sphinx-demo.sh exoscale status
bash scripts/sphinx-demo.sh exoscale ingest mr
bash scripts/sphinx-demo.sh exoscale verify
bash scripts/sphinx-demo.sh exoscale validate
bash scripts/sphinx-demo.sh exoscale restore
```

- Open the overview and show the selected backend and live archive query.
- `ingest mr` creates fresh UIDs and shows four successful C-STORE responses
  and four matching SOPs. In Karnak, show the real `SPHINX_ARCHIVE` route and
  the virtual `SPHINX_VALIDATION` route. Open the **OHIF study** link printed
  at ingestion. The archive is queryable before the report arrives.
- `verify` verifies two series and all four objects. It uses the PostgreSQL
  locations and downloads each object independently from SOS. Point to the
  matching transfer syntaxes, original attributes, and encoded and decoded
  pixels. The scoped readiness listing alone cannot prove storage for a study.
- `validate` waits up to 95 seconds for the actual native HTML report. While
  it waits, switch to OHIF, double-click **MR phantom series 2**, and scroll
  both slices, which use JPEG-LS Lossless. Open the printed **Mailpit report**
  link and match the full study UID. The reference MR rehearsal had zero
  errors and warnings. If SMTP is delayed, open the saved report and say it
  is from the rehearsal. Use the same `validate` command to check again.
- `restore` retrieves via WADO and sends the exact SOP set to the independent
  `SPHINX_RESTORE` receiver. Show the final `PASS` line with instance count,
  bytes and elapsed time. The validation report and recovery checks answer
  different questions. Restored datasets can preserve their contents with
  regenerated Part 10 file metadata.

For the intentional issue, use the prepared run rather than waiting for a
new report during the meeting:

```sh
issue=$(cat data/demo-exoscale/seed-issue)
bash scripts/sphinx-demo.sh exoscale validate "$issue"
bash scripts/sphinx-demo.sh exoscale restore "$issue"
```

## Optional RIS STOW-RS demonstration

Start the [local DICOMweb profile](deployment.md#optional-dicomweb-ingress)
with its own loopback TLS certificate and test password. The original meeting
script continues to operate the existing C-STORE demonstration. The new
profile can start without Karnak. A separate disposable suite verifies both
states and the negative cases.

```sh
run=$(set -o pipefail; .venv/bin/python scripts/ris-demo.py accept | tee /dev/stderr | sed -n '1p')
study_uid=$(jq -r .study "$run/manifest.json")
.venv/bin/python scripts/ohif-smoke.py http://127.0.0.1:3000 "$run"
printf 'http://127.0.0.1:3000/viewer?StudyInstanceUIDs=%s\n' "$study_uid"
```

Show `acknowledgement.json` and `reconciliation.json` in the run directory.
Open the printed URL in Chrome, display **CT phantom series 1** and
double-click **Synthetic PDF**. Show the receiver's four restored instances.
Use the [integration contract](global-access-integration.md) to discuss which
behaviours still require a test with Global Access.

## Extended demonstration · catalogue and infrastructure loss

Show the already rebuilt [OHIF worklist on 3302](http://127.0.0.1:3302/)
with the SOS study UIDs and the recorded replay result. The source catalogue
and archive were stopped during the earlier live SOS inventory drill. The
separate receiver uses DIMSE, and the recovered dcm4chee provides the DICOMweb
endpoint used by OHIF.

To repeat the timed part, use independently downloaded SOS objects from
[the live catalogue-free inventory](exoscale-sos.md#verify-and-stop), or
isolate one study from a saved `verify` output. Keep only the selected
study's DICOM files in the replay directory. Use a fresh project and the
[replay commands](ohif.md#replay-a-study-and-open-the-recovered-archive).
If port 18080, 21112 or 3302 is in use, use the already recovered project for
review or stop that replay project before starting another. No archive
catalogue, LDAP export or storage configuration is imported from SOS.

The [test record](test-results.md#sphinx-integrated-meeting-rehearsal--8-december-2026)
separates direct restoration, archive startup and reconstruction time. On
this Mac, the latest timed replay uses the previously verified independent
SOS inventory as input. The timing excludes the earlier SOS inventory and
network download. The original [Silo drill](recovery-drill.md) also tests
rebuilding from coordinated PostgreSQL, LDAP and object backups.

### Failure evidence

| Condition | What to show |
| --- | --- |
| Missing Conversion Type `(0008,0064)` | Native report flags three Type 1 errors. Three instances were acknowledged, stored and independently restored. |
| Archive unavailable or storage refusal | Karnak returned `0x0110` in the recorded tests. In the archive-outage test the object stayed absent after restart until the sender resent it. Retain the source and verify the actual archive instance set. |
| SMTP unavailable | Three successful C-STORE responses and three verified objects. A logged send failure and an empty matching inbox after the 75-second observation showed a report delivery failure. |

Show [the original failure tests](test-results.md#karnak-integration--8-december-2026)
instead of stopping a dependency in the active meeting project.

## Troubleshooting and offline fallback

- **Docker or startup.** Check the selected Docker context or source the
  Mac's `data/demo-session.sh`. Check `status` and identify a port collision
  before restarting. The rehearsal VM reported 5.76 GiB and encountered an
  archive OOM when both full profiles were exercised in parallel. Run one
  full profile at a time. Stop the replay project too if memory is tight.
- **Forwarding.** Check the reported archive-destination C-ECHO, make sure
  the peer AE is `DCM4CHEE`, and re-run `up` after correcting the archive.
  `up` checks the actual forwarding destination after the route setup.
- **SOS access.** Check the private env path, the exact bucket and test
  prefix, network availability and the restricted keys. The local profile
  uses Silo even when the private SOS file is unavailable.
- **Mail.** Wait for the bounded poll. A report names the study and counts
  independently of QIDO/SOS. Use a saved native report during an outage.
- **Viewer.** Use the exact study URL and Chrome. Open a CT/MR series rather
  than the Basic Text SR, which has a known renderer error. The PDF rendered.

```sh
bash scripts/sphinx-demo.sh exoscale down  # If the SOS profile is running.
bash scripts/sphinx-demo.sh local up
bash scripts/sphinx-demo.sh local status
bash scripts/sphinx-demo.sh local seed
bash scripts/sphinx-demo.sh local ingest mr
bash scripts/sphinx-demo.sh local verify
bash scripts/sphinx-demo.sh local validate
bash scripts/sphinx-demo.sh local restore
```

With lost Internet access and the private SOS file still available, the
`down` command only stops local containers. The fallback runs on cached
images and does not use SOS. Return to the primary profile with `local down`
and `exoscale up`. Normal start and stop preserve data and create no cloud
resources. The `down` command stops containers and retains container state,
named volumes and remote objects. No destructive reset is part of the demo.

Screenshots, native HTML files and execution logs are local and Git-ignored.
Use `data/demo-evidence/` for the meeting screenshots and logs. Seed paths
are recorded in `data/demo-<mode>/seed-ct`, `seed-mr`, `seed-reference` and
`seed-issue`. The matching native HTML report is `conformance.html` in each
verified run directory.

## Limits

This small-scale demonstrator uses synthetic data. Production security,
clinical diagnostic use and production RTO/RPO have not been certified or
established. Global Access RIS ingestion, clinical report signatures and
patient-identity reconciliation still require agreed interfaces and test
payloads. Object Lock capability alone does not establish ransomware
resilience. HTJ2K experimentation is deferred.
