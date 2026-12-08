# Exoscale SOS for the synthetic SPHINX demo

The optional SOS overlay points dcm4chee Archive 5.35.2 at a private
pre-provisioned S3-compatible bucket. PostgreSQL, OpenLDAP and optional
Karnak run on the local Docker host. The remote overlay starts neither Silo
nor a bucket initializer. The [live SOS results](test-results.md#live-exoscale-sos--8-december-2026)
record the verified synthetic matrix and observed bucket settings.

## Bucket and authorization

Use an explicitly authorized Exoscale project and a dedicated private
SPHINX bucket in the selected zone. The default names start with
`sphinx-sos-test-`. For an existing bucket with a different name, set
`SPHINX_SOS_CONFIRMED_BUCKET` to that exact authorized name and configure a
unique test prefix. Use synthetic DICOM only. An authorized operator provisions the bucket and a dedicated
IAM key outside this repository. Leave bucket and object access private.
Use a default-deny role constrained to this exact bucket and to the needed
object operations. For the small-object fixture matrix, start with
`put-object`, `get-object` and bucket-scoped `head-*` operations. Add
`list-objects` for the optional inventory drill. The connectivity probe
also used `HeadBucket`, `GetBucketLocation`, `GetBucketVersioning`, and
`GetObjectLockConfiguration` to report available metadata. Keep bucket management,
policy changes and object deletion outside the test role. Confirm exact
permissions during the authorized run, including any client-specific
bucket metadata or multipart calls. [Exoscale SOS quick start](https://community.exoscale.com/product/storage/object-storage/quick-start/) ·
[Exoscale IAM policy guide](https://community.exoscale.com/product/security/iam/how-to/policy-guide/)

## Configure and start

Prepare the local PostgreSQL and LDAP credentials in `.env` and, for the
gateway, the values in `.env.karnak` as described in the
[Karnak runbook](karnak.md). Make a copy of
[`.env.sos.example`](../.env.sos.example) at
`~/.config/sphinx/sos.env` with mode 600 and fill in the authorized values.
Keep this file and LDAP backups private. The archive's LDAP descriptor
holds the SOS key and secret.

For named CLI profiles, keep their files in the same private configuration
directory. Invoke Exoscale with `exo --config /path/to/exo.toml --use-account NAME`
and AWS with `AWS_CONFIG_FILE`, `AWS_SHARED_CREDENTIALS_FILE` and
`aws --profile NAME --endpoint-url "$SPHINX_SOS_ENDPOINT" --region "$SPHINX_SOS_REGION"`.
This keeps account selection scoped to each command. [Exoscale CLI configuration](https://community.exoscale.com/reference/cli/exo/config/add/) ·
[AWS CLI profile files](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-files.html)

| Setting | Meaning |
| --- | --- |
| `SPHINX_SOS_REGION` | SOS zone of the pre-provisioned bucket, such as `ch-gva-2` or `ch-dk-2` |
| `SPHINX_SOS_ENDPOINT` | Official regional base endpoint, such as `https://sos-ch-gva-2.exo.io`. The zone and endpoint must agree. |
| `SPHINX_SOS_BUCKET` | Dedicated private, DNS-compatible bucket |
| `SPHINX_SOS_CONFIRMED_BUCKET` | Exact confirmation of an authorized bucket with a different naming convention. Requires `SPHINX_SOS_PREFIX`. |
| `SPHINX_SOS_ACCESS_KEY`, `SPHINX_SOS_SECRET_KEY` | Bucket-scoped test credentials |
| `SPHINX_SOS_ACCESS_MODE` | `path` (default) or `virtual` for bucket addressing |
| `SPHINX_SOS_TLS_VERIFY` | `true`. Any other value is rejected before LDAP mutation. |
| `SPHINX_SOS_PREFIX` | Optional object key prefix, for example `sphinx-phase1/<run-id>/dicom`. Choose a unique prefix for a new test project and keep it fixed across restarts. |
| `SPHINX_S3_BACKEND` | `sos` selects SOS in the host-side verification clients |
| `SPHINX_KARNAK_HTTP_PORT`, `SPHINX_KARNAK_DICOM_PORT`, `SPHINX_MAILPIT_HTTP_PORT` | Optional loopback overrides. The SOS example uses `38080`, `21119` and `38025`. |

The archive uses the pinned release's generic `jclouds:s3` adapter and
its native LDAP `dcmStoragePathFormat` attribute for the optional prefix.
SOS uses
Signature Version 2 in the archive, as documented for compatible clients
by Exoscale. The regional endpoint selects the zone. The archive explicitly
enables hostname and certificate validation using the JVM trust store.
Independent reads use AWS CLI v2 with Signature Version 4, explicit zone,
bucket addressing and HTTPS. [Pinned archive adapter](https://github.com/dcm4che/dcm4chee-arc-light/blob/5.35.2/dcm4chee-arc-storage-cloud/src/main/java/org/dcm4chee/arc/storage/cloud/CloudStorage.java) ·
[jclouds S3 properties](https://github.com/apache/jclouds/blob/rel/jclouds-2.7.0/apis/s3/src/main/java/org/jclouds/s3/reference/S3Constants.java) ·
[Exoscale signing example](https://community.exoscale.com/tutorial/rclone-migration/) ·
[Exoscale AWS CLI endpoint and region](https://community.exoscale.com/product/storage/object-storage/how-to/bucketpolicy/)

Run these commands in a dedicated shell from the repository root. The
example ports let the local Silo demo stay running alongside SOS. Reuse
`sphinx-sos-test` only with its original bucket and settings. The initializer
rejects an in-place bucket, endpoint, or configured native path format change.
Use a fresh project for any
different backend or bucket.

```sh
set -a
. "$HOME/.config/sphinx/sos.env"
set +a
sos() {
  docker compose -p sphinx-sos-test --env-file .env --env-file .env.karnak \
    -f compose.yaml -f compose.karnak.yaml -f compose.sos.yaml "$@"
}
sos config --quiet
sos up -d --wait --wait-timeout 240
.venv/bin/python scripts/configure-karnak.py
sos restart karnak
sos up -d --wait --wait-timeout 120 karnak
.venv/bin/python scripts/karnak-demo.py ready
```

For an archive-only deployment, use `compose.yaml` followed by
`compose.sos.yaml` with `.env` and the exported SOS variables. The archive
uses `DCM4CHEE` on `127.0.0.1:51112` and DICOMweb on
`http://127.0.0.1:39080/dcm4chee-arc/aets/DCM4CHEE/rs`. In the SOS example
the gateway and Mailpit use the loopback overrides above.

## Verify and stop

Set up the [optional interoperability dependencies](test-results.md#dicom-interoperability-and-preservation--8-december-2026)
and have AWS CLI v2 available on the host. The matrix runs direct C-STORE,
Karnak C-STORE and direct STOW-RS, with QIDO, PostgreSQL location and S3
object checks, WADO retrieval and independent C-STORE restoration. It
compares image metadata, encoded and decoded pixels, transfer syntax,
encapsulated PDF and SR content. Preserve the printed run directories
for verification after restart.

```sh
.venv/bin/python scripts/interop.py
sos restart arc
sos up -d --wait --wait-timeout 180 arc
.venv/bin/python scripts/karnak-demo.py ready
run=data/run-interop-REPLACE_ME
.venv/bin/python scripts/karnak-demo.py s3 "$run"
SPHINX_HTTP_PORT=39080 SPHINX_DICOM_PORT=51112 \
  .venv/bin/python scripts/demo.py restore "$run" --keep-source
```

For a catalogue-free drill, retain the fixture manifest for comparison,
then stop the SOS project's archive and PostgreSQL. Read the selected
study's DICOM objects from the dedicated bucket with an authorized
read-only client, using the saved S3 keys or a test-bucket inventory to
locate them. For the inventory test, select the explicit SPHINX profile
and its private config files and list only the test prefix.

```sh
sos stop karnak arc db
aws_sos() {
  aws --profile "$sphinx_profile" --endpoint-url "$SPHINX_SOS_ENDPOINT" \
    --region "$SPHINX_SOS_REGION" s3api "$@"
}
aws_sos list-objects-v2 --bucket "$SPHINX_SOS_BUCKET" \
  --prefix "${SPHINX_SOS_PREFIX:?Set a dedicated test prefix}/" \
  --query 'Contents[].Key'
aws_sos get-object --bucket "$SPHINX_SOS_BUCKET" --key "$key" "$local_dicom"
```

Put only that study's DICOM files in a clean local directory.
Start a fresh filesystem archive with `compose.yaml` and
`compose.recovery.yaml`, then use `demo.py reingest "$run" "$objects"`
and `demo.py restore "$run" --keep-source` with
`SPHINX_HTTP_PORT=18080` and `SPHINX_DICOM_PORT=21112`. Re-ingestion rebuilds
a fresh catalogue from the objects. The existing automated
`scripts/recovery-drill.sh` stays on local Silo.

```sh
sos down
```

Shutdown removes the local containers and retains their volumes and the
remote bucket. The SOS overlay neither provisions a bucket nor performs
bucket or object cleanup. The direct SOS verifier only reads the exact
keys selected for the study. A separately authorized operator manages any
later retention or removal using dedicated credentials. Use the
[local Silo procedures](s3.md) when working offline.

## Estimated cost

The test keeps compute local. Exoscale's published Standard Tier 1 example
lists 0.0198 CHF/EUR/USD per GiB-month stored and 0.0200 per GiB egress.
For example, budgeting for 1 GiB stored for a month plus 2 GiB egress is
about 0.06 in the account's billing currency at those rates. The current
product page specifies a minimum billed size of 128 KiB per object, which
matters for these small synthetic fixtures. Confirm the organization's
currency, rates and terms before an authorized test.
[Exoscale billing](https://community.exoscale.com/platform/billing/) ·
[Object Storage pricing details](https://www.exoscale.com/object-storage/#frequently-asked-questions-about-simple-object-storage)
