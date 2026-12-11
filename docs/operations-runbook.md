# SPHINX integration operations

Run these commands only on the dedicated deployment VM after the
[infrastructure and persistent mount](../infra/exoscale/README.md) are ready.
The [local demo](demo-runbook.md) uses its own runner and environment.

## Configure and start

```sh
cd /opt/sphinx/application
sudo install -m 0600 infra/exoscale/deployment.env.example /etc/sphinx/deployment.env
sudoedit /etc/sphinx/deployment.env
```

Generate distinct PostgreSQL, LDAP directory/configuration and Karnak DB/admin
passwords using the approved password store. Generate the Karnak database
encryption key in the form required by [the Karnak setup](karnak.md), and
keep the same key with the database backups. Use high-entropy values, single
quote values with Compose interpolation characters and keep the file
`root:root` mode `0600`. Keep `/etc/sphinx` and its certificate directory
`0700`. Docker inspect and the Compose model can reveal environment-backed
secrets to privileged operators. Redirect plain `compose config` output away
from operator consoles and CI. The wrapper validates without printing the
rendered model. The pinned dependent images consume credentials via their
existing environment interfaces. Nginx reads mounted TLS and password files.
An external secret manager can replace manual distribution when justified.

Use the Foundation's approved S3 application identity for the single existing
bucket and a unique stable prefix `phase1/exoscale-integration/<deployment-id>`. Use lowercase letters, digits
and hyphens in the deployment ID.
Confirm IAM allows necessary listing and archive PUT/GET (including multipart
operations required by the client), and review allowed delete operations and
lifecycle expectations with the bucket owner before exposure. Use an
independent read-only verifier with list/get and version-read permissions as
approved. Keep administrative, retention, legal-hold, bucket-creation and
version-deletion privileges out of application credentials. The existing IAM
and bucket settings require separate approval for any change. Never point a
fresh archive at another running project's prefix.

Install `tls.pem` (full chain), `tls.key` (`0600`) and `htpasswd` (readable by
the Nginx worker via a bind, `0644` inside the host directory `0700`) under
`/etc/sphinx/certificates`. Set `SPHINX_DICOMWEB_SECRETS` to use another
root-owned mode `0700` direct subdirectory of `/etc/sphinx`. Keep the hostname configured via
`SPHINX_PUBLIC_HOSTNAME`. Have a designated certificate owner maintain
renewal, for example ACME DNS-01 with a narrowly scoped DNS token held
outside the VM. Leave port 80 closed. For a synthetic tunnel-only test on the
VM, replace the example DNS name with the configured hostname and run:

```sh
sudo sh -ec '
  umask 077
  cd /etc/sphinx/certificates
  test ! -e tls.key && test ! -e tls.pem && test ! -e htpasswd
  openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 7 \
    -subj /CN=sphinx.example.org -addext subjectAltName=DNS:sphinx.example.org \
    -keyout tls.key -out tls.pem
  htpasswd -cB htpasswd ris-test
  chmod 0644 htpasswd
'
```

For the actual integration use the approved trust chain and a dedicated
integration credential created interactively with `htpasswd -B`.
Deliver the password and CA material privately. Store the operator's client
credential file outside Git with mode `0600`. For certificate or password
hash renewal, install new files in the protected directory, recreate the
gateway to pick up atomic file replacements, then recheck trust and access.
During credential overlap, use distinct accounts and remove the retiring
account once Global Access confirms cutover.

```sh
sx() { sudo ./scripts/sphinx-exoscale.sh "$@"; }
sx check
sx compose pull
sudo systemctl enable --now sphinx.service
sx status
python3 scripts/configure-karnak.py
sx compose restart karnak
sx compose up -d --wait --wait-timeout 120 karnak
python3 scripts/configure-karnak.py --check
```

Mailpit captures synthetic validation reports with a bounded transient
mailbox. It has no public interface and needs no credentials. Configure an
agreed SMTP service only after assessing report content, authorized
recipients, TLS, credentials and provider egress. STOW reaches the archive
directly and does not request Karnak validation. For an internal Karnak
C-STORE test, use an approved synthetic test client on the appropriate
internal Docker network.

From an approved workstation, use explicit localhost forwards:

```sh
ssh -N -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:8443:127.0.0.1:443 \
  -L 127.0.0.1:3000:127.0.0.1:3000 \
  -L 127.0.0.1:39080:127.0.0.1:39080 \
  -L 127.0.0.1:28080:127.0.0.1:28080 \
  -L 127.0.0.1:28025:127.0.0.1:28025 sphinx-admin@APPROVED_VM_IPV4
```

While the gateway binds loopback, use `curl --connect-to` to preserve the
hostname and port in the TLS request. Use the CA certificate on the
workstation for the self-signed rehearsal.

```sh
curl --fail --cacert ./test-ca.pem \
  --connect-to sphinx.example.org:443:127.0.0.1:8443 https://sphinx.example.org/healthz
```

After the DNS/certificate/CIDR approvals, publish the approved DNS A record,
install the trusted certificate, and set `SPHINX_EDGE_BIND_IP` to the approved
interface IPv4 visible in `ip -4 addr`. Run `sx check`, then recreate the gateway with
`sx compose up -d --wait --no-deps --force-recreate dicomweb`. Keep the
external security group closed until the host bind and certificate pass an
operator check, then update the saved Terraform plan with the approved
`global_access_cidrs` and review that it adds only intended ingress rules.
Use the [Global Access tests](global-access-integration.md) before releasing
credentials. The existing DNS name can be repointed after a future VM
replacement through the approved DNS control plane.

## Routine checks and updates

```sh
sx status
sx compose exec -T db pg_isready -U pacs -d pacsdb
sx compose exec -T karnak-db pg_isready -U karnak -d karnak
sx compose exec -T dicomweb wget -q -O /dev/null http://127.0.0.1:8081/readyz
sx compose logs --tail=80 storage-init arc karnak
sudo journalctl -u sphinx -u docker --since today
sudo docker stats --no-stream
sudo docker system df
sudo findmnt --mountpoint /srv/sphinx
df -h / /srv/sphinx
df -i / /srv/sphinx
free -h
vmstat 1 5
sudo docker events --since 1h --until "$(date -Is)" --filter event=die --filter event=oom
sudo ls -lt /var/backups/sphinx
```

The same `sx` shell function requires the checkout directory. Restrict log
access, avoid logging DICOM payloads or credentials and keep DEBUG off.
Check WildFly and Karnak file logs as well as Docker's bounded stdout/stderr
logs. Monitor restart counts, database and proxy readiness, spool age and
the most recent verified off-host backup. Start with alerts at 75% disk
utilization and act by 85%, and investigate repeated restarts, OOM, sustained
CPU over 75%, storage or backup failures. An approved read-only SOS identity
can run the prefix inventory command from the [SOS runbook](exoscale-sos.md).
A separate synthetic canary must reconcile acknowledgements, SOP UIDs,
stored objects and recovery. HTTP and container health prove connectivity
and response only. Native validator results are separate from archive and
restore results.

Use `sudo systemctl stop sphinx` for maintenance or shutdown with state intact
and `sudo systemctl start sphinx` to bring it back. For an update, schedule a
write pause, complete and verify an encrypted off-host backup, record the
current revision and image digests, review release notes and migration SQL,
and test the change against a synthetic restored stack. Stage the reviewed
revision and pinned images, then start and re-run acceptance. There is no
automatic application update. For schema-changing updates, a rollback may
require restoring the matched database, LDAP and runtime backup and reconciling
new SOS objects. Never remove named or bind-mounted state during normal operations.
Rotate database and LDAP credentials in the persisted service as well as in
the deployment file, then recreate the affected clients in a maintenance
window. Create the successor SOS key only through the approved process. Quiesce
writers and back up both LDAP and the previous protected deployment file.
The storage initializer deliberately rejects credential changes on an existing
descriptor. With the archive stopped and LDAP running, use an approved
LDAP change to replace only the `identity` and `credential` values of
`dcmProperty` on `dcmStorageID=fs1` under the archive device. Keep the change
LDIF in a protected temporary file, feed it to `ldapmodify` without
printing it, and keep the remaining attributes and prefix identical.
Install matching successor values in the protected deployment file, run
`sx up`, then verify STOW, object persistence and retrieval before
retiring the old key. If the check fails, restore the matching previous
LDAP attributes and deployment file while intake is fenced. Recover
the original Karnak encryption key or use the application's supported key
migration process before rotating it.

Production would need external private monitoring, maintained alerts and
on-call ownership, log access/retention controls, ingress latency and
SOP-completeness metrics, automated backup age/checksum reporting, and
repeatable restore timing at actual archive sizes.

## Acceptance after provisioning

Record the tested revision, image digests, UTC timestamps, resource samples,
fixture manifest and evidence. Keep evidence private. Every item below is
pending on the Exoscale VM.

| # | Acceptance evidence |
| --- | --- |
| 1 | Cloud-init completes, correct x86-64 Ubuntu, current packages, key-only SSH and time sync. |
| 2 | Correct Exoscale attachment ID and ext4 UUID, data paths live on separate storage. On an isolated pre-ingest VM, verify Docker refuses startup without the filesystem, then reattach and restart. |
| 3 | Compose readiness, one-shot storage setup exits 0, expected service and network membership, identity scope reviewed, headroom sampled during concurrent synthetic work. |
| 4 | Verify TLS chain/SAN, expiry, TLS 1.2/1.3, expected certificate renewal/recreate, credentials and fail-closed binding. |
| 5 | Authorized STOW of a fresh synthetic multipart examination, per-SOP acknowledgements, 202/partial handling, interruptions and no automatic POST retries. |
| 6 | QIDO via tunnel matches study, series and SOP counts and UIDs. |
| 7 | Independently list/GET the approved SOS prefix and match catalogued object keys, instance UIDs, transfer syntaxes and fixture payloads. |
| 8 | Open study, CT/MR frames and PDF through tunnelled OHIF. Record the known Basic Text SR limitation separately. |
| 9 | Independently restore via WADO and C-STORE to a synthetic receiver and verify the study against its manifest. |
| 10 | Verify encrypted off-host backup, then restore both PostgreSQL DBs and LDAP/configuration into an isolated recovery target. Verify Karnak routes, key and Redis. |
| 11 | Test application container restart/replacement, Docker Engine restart and VM reboot. Test an application update on the isolated target. |
| 12 | After each lifecycle event, confirm mount, service recovery, QIDO/WADO, an existing SOS object and new synthetic ingest. Compare rates, memory and disk. |
| 13 | With original catalogue unavailable, independently enumerate and download authorized SOS objects and replay into an empty disconnected archive. |
| 14 | From trusted and untrusted networks check source filtering, direct ports, missing/invalid auth, blocked GET/HEAD STOW and native/admin routes, oversized and invalid multipart, and concurrent upload limits. |
| 15 | Global Access confirms real source IPs, TLS trust, credential handling, transfer syntax and partial/ambiguous acknowledgement behavior using synthetic data. |
