# Local SPHINX service deployment

The `sphinx-s3-local` Compose project runs dcm4chee Archive 5, PostgreSQL,
OpenLDAP and Silo. Assemble it using the base, S3 and deployment files in
that order. The one-shot `bucket-init` and `storage-init` services prepare
the bucket and LDAP descriptor before the archive starts.

## Start

Use a local Docker engine and Compose 2.24.4 or newer. Set up the
[database and LDAP credentials](../README.md#prerequisites-and-setup) and
[local S3 credentials](s3.md#start) in `.env`.

```sh
archive() {
  docker compose -p sphinx-s3-local -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml "$@"
}
archive up -d --wait
archive ps --all
```

The four persistent services should report healthy. The two initialization
services should exit successfully. Use `archive logs --tail=80 storage-init arc`
if startup fails. `archive stop` stops the stack and preserves named volumes.
Run the same startup command to resume it.

| Interface | Address |
| --- | --- |
| DICOM DIMSE | `127.0.0.1:31112`, called AE `DCM4CHEE` |
| DICOMweb | `http://127.0.0.1:19080/dcm4chee-arc/aets/DCM4CHEE/rs` |
| PostgreSQL, OpenLDAP, Silo API | Compose network only |

The deployed archive accepts synthetic data on the local machine. Local
DICOM and HTTP endpoints are unauthenticated.

## Use the archive directly

Use any DICOM storage client against AE `DCM4CHEE` for C-STORE. A DICOMweb
client can find and retrieve a study from the base URL above. For a known
synthetic Study Instance UID:

```sh
base=http://127.0.0.1:19080/dcm4chee-arc/aets/DCM4CHEE/rs
curl --fail --get -H 'Accept: application/dicom+json' \
  --data-urlencode "StudyInstanceUID=$study_uid" "$base/studies"
curl --fail -H 'Accept: multipart/related; type="application/dicom"; transfer-syntax=*' \
  "$base/studies/$study_uid" -o data/study.multipart
```

The deployment starts and serves these protocols without running the fixture
or recovery harness. The [architecture](architecture.md) and
[recovery drill](recovery-drill.md) describe the persistence and backup paths.

## Verification

On the local native ARM64 Docker VM, both initialization jobs exited with
code 0 and all four services became healthy. Standalone `echoscu` and
`storescu` confirmed C-ECHO and three successful C-STORE responses. Direct
QIDO and WADO requests returned the synthetic study and all three expected
instances. The private bucket contained three objects. QIDO and WADO passed
again after restarting the archive and rerunning Compose startup.

## Optional DICOMweb ingress

Use Docker Engine 28 or newer, the Silo credentials above and Python 3.13
with the interoperability dependencies. On the rehearsal Mac, select the existing Lima Docker context
with `. data/demo-session.sh` first. From the repository root:

```sh
.venv/bin/python -m pip install -r requirements-interop.txt
bash scripts/setup-dicomweb.sh
export COMPOSE_PROJECT_NAME=sphinx-s3-local
export COMPOSE_FILE=compose.yaml:compose.s3.yaml:compose.deploy.yaml:compose.ohif.yaml:compose.dicomweb.yaml
export COMPOSE_ENV_FILES=.env
export SPHINX_S3_BACKEND=silo SPHINX_HTTP_PORT=19080 SPHINX_DICOM_PORT=31112
docker compose up -d --wait --wait-timeout 240
curl --noproxy '*' --cacert data/dicomweb/tls.pem --fail https://127.0.0.1:8443/healthz
.venv/bin/python scripts/ris-demo.py accept
```

This publishes `POST https://127.0.0.1:8443/dicomweb/studies`.
Keep the generated files under the ignored `data/dicomweb/` directory.
The TLS key and client netrc are owner-only. Nginx reads a separately
mounted password hash from the private directory. For rotation, generate
new material with `bash scripts/setup-dicomweb.sh data/dicomweb-next`,
export `SPHINX_DICOMWEB_SECRETS=./data/dicomweb-next`, recreate the
gateway with `docker compose up -d --no-deps --force-recreate dicomweb`,
and distribute the new client netrc and trusted certificate privately.
Use the same loopback IP for TLS verification. The
[integration contract](global-access-integration.md) has the curl request,
tunable limits and acknowledgement handling.

`docker compose ps dicomweb` shows readiness from the internal QIDO probe.
The HTTPS liveness endpoint checks Nginx independently. A healthy probe
does not verify that storage is writable. The native archive and viewer host
ports remain local operator interfaces and should stay on loopback.
The Compose environment above is also used by the acceptance client
for direct reads of the catalogue's object locations.

### Disposable Silo acceptance and failure tests

Use a dedicated shell and free ports 29080, 41112, 3000, 8443, 28080,
11119, 28025 and 11113. Stop any previous profile using these ports.
Generate `.env.karnak` as described in the [Karnak runbook](karnak.md#start-the-isolated-project).
From the repository root:

```sh
bash scripts/setup-dicomweb.sh data/dicomweb-test
export COMPOSE_PROJECT_NAME=sphinx-dicomweb-test
export COMPOSE_FILE=compose.yaml:compose.s3.yaml:compose.deploy.yaml:compose.karnak.yaml:compose.ohif.yaml:compose.dicomweb.yaml
export COMPOSE_ENV_FILES=.env,.env.karnak
export SPHINX_DICOMWEB_SECRETS=./data/dicomweb-test SPHINX_DICOMWEB_MAX_BODY=1m
export SPHINX_S3_BACKEND=silo SPHINX_HTTP_PORT=29080 SPHINX_DICOM_PORT=41112
docker compose up -d --wait --wait-timeout 240
.venv/bin/python tests/dicomweb-acceptance.py
docker compose stop
```

Skip credential generation if the named directory was already prepared.
The suite checks the disposable project and Silo configuration before it
stops containers or sends conflicting datasets. It runs the nominal path
twice, restarting Karnak after the test. The browser check is described
in the [demo runbook](demo-runbook.md#optional-ris-stow-rs-demonstration).
If Docker's local address pools are exhausted, use an additional local-only
Compose override with unused subnets for `default`, `viewer`, `dicomweb`
and `dicomweb-edge`.

### Nominal Exoscale SOS acceptance

Use a dedicated shell, AWS CLI v2 and the existing restricted credentials.
Follow the [SOS setup](exoscale-sos.md#configure-and-start) and use only
the confirmed `osirix-sphinx` test bucket and authorized prefix. If the
existing SOS profile is using port 39080 or 51112, stop that profile first
or override the two loopback ports for the new project and update the
Python environment to match.

```sh
# Source only the trusted private SOS configuration.
set +x
set -a
. "${SPHINX_SOS_ENV:-$HOME/.config/sphinx/sos.env}"
set +a
test "$SPHINX_SOS_BUCKET" = osirix-sphinx &&
  test "$SPHINX_SOS_CONFIRMED_BUCKET" = osirix-sphinx &&
  test -n "$SPHINX_SOS_PREFIX" || exit 1

bash scripts/setup-dicomweb.sh data/dicomweb-sos
export COMPOSE_PROJECT_NAME=sphinx-dicomweb-sos
export COMPOSE_FILE=compose.yaml:compose.sos.yaml:compose.ohif.yaml:compose.dicomweb.yaml
export COMPOSE_ENV_FILES=.env
export SPHINX_DICOMWEB_SECRETS=./data/dicomweb-sos SPHINX_DICOMWEB_PORT=9443
export SPHINX_S3_BACKEND=sos SPHINX_HTTP_PORT=39080 SPHINX_DICOM_PORT=51112 SPHINX_OHIF_PORT=3303
docker compose up -d --wait --wait-timeout 240
.venv/bin/python scripts/ris-demo.py accept
docker compose stop
```

Run only the nominal client against this configuration. It downloads
the exact catalogued objects via the restricted AWS CLI configuration.
The remote test objects stay in the authorized prefix.

## Exoscale integration preparation

For the proposed single-VM integration deployment and the post-approval
startup procedure, see [Exoscale integration deployment](deployment-exoscale.md).
