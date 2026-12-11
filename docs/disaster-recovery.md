# Integration backup and disaster recovery

The persistent disk keeps state across normal lifecycle events. Loss of
that disk requires an independently stored, restorable backup. The
existing [fresh-environment drill](recovery-drill.md) and
[SOS replay procedure](exoscale-sos.md) cover DICOM recovery.

| Dependency | Backup and recovery |
| --- | --- |
| Archive PostgreSQL | `/srv/sphinx/postgresql`. Custom-format `pg_dump` plus role/global metadata. Restore into the matching pinned PostgreSQL image and reconcile catalogue rows and SOS object keys. |
| OpenLDAP | `ldap-data` and `ldap-config` on the block mount. Cold config and data LDIFs preserve AE, schema, directory configuration and SOS storage mappings, including secrets. Restore both into empty paths. |
| WildFly and archive storage | `wildfly` and `archive-storage`. Cold tar preserves ownership and runtime/configuration state including pending files present at the checkpoint. Review deployment/temporary files and spool completeness. SOS is the DICOM archive backend. |
| Karnak | `karnak-postgresql` contains routes, settings, users and other persisted state. Restore its dump and retain the original app encryption key. Redeploy the pinned app image. |
| Redis | `karnak-redis` cold tar includes persisted AOF/runtime data. Restore along with the matched Karnak database and key. |
| Deployment | Application revision, Compose, proxy/viewer config and protected host deployment settings are in the encrypted bundle. Reinstall unit and bootstrap files from that revision. Reconcile fstab and UUID with the actual replacement host. Keep Terraform state, recovery private key and SSH host-key trust in the separate authorized custody process. |
| Validation reports | Mailpit is transient. Save any approved synthetic report separately with its fixture evidence. Temporary fixture files and local logs are outside the application backup. |

## Create and verify a recovery point

Proposed cadence for approval is nightly while actively ingesting, and before
every state-changing update, with a starting review window of seven daily and
four weekly recovery points. Verify each upload and rehearse a restore
monthly during integration. Agree retention and off-host custody before
relying on these recovery points. This procedure does not expire remote
objects or modify Object Lock, versioning or existing policies.

Generate a dedicated age keypair under the Foundation's recovery custody.
Install only its **public** recipient line(s) in
`/etc/sphinx/backup-recipients.txt`. Hold private keys in approved escrow
outside the VM. Backups contain TLS private keys, passwords, role verifiers,
LDAP secrets and possibly pending DICOM, so control access accordingly.

1. Pause senders, confirm pending uploads and forwarding are drained, and
   inform operators of the maintenance window. Use the same `sx` function
   from the [operations runbook](operations-runbook.md#configure-and-start).
2. Keep the two DBs online for a logical export. Stop the rest of the
   writers, including the archive and Karnak, before capturing the bundle.
3. On success verify the checksum and copy the bundle and its checksum to
   the approved separate destination. Resume services promptly and verify
   readiness even if a backup command failed.

```sh
sx compose stop dicomweb ohif karnak arc mailpit karnak-cache ldap
sx backup
sx up
```

The wrapper expects exactly `db` and `karnak-db` running. It creates private
temporary plaintext on the state volume and removes it on exit. Secure
the volume and inspect / clean orphaned staging if a host crash interrupts
the export. The encrypted archive and SHA-256 manifest go to
`/var/backups/sphinx/` on the root filesystem as a spool. Use only a
designated off-host store or separately approved backup SOS bucket and
identity. A root-disk spool alone will be lost with the VM. Do not copy
backup bundles to the DICOM data bucket. The backup identity should have
only the necessary write verification rights. Restore and any retention
administration use separate authorized identities where possible.

In a trusted directory after transfer, run `sha256sum -c FILE.tar.age.sha256`
and compare with the original manifest. Use an independently verified
destination read for the check. On a recovery host, periodically use the
escrow key to test full age decryption and the archive contents. Record
revision, UTC date, object/path, size, verification result and next restore
test. Report nonzero exit, transfer failures, low free space and stale
backup age to the named integration operator. Retry in a prepared window
and retain the last verified off-host bundle. Keep sensitive outputs private.

## Restore to a fenced recovery target

1. Stop or fence writers and gateway access. Select the matching revisions,
   digests and recovery point. For VM loss with an intact block volume,
   verify its filesystem UUID and attach it to the designated replacement
   VM. Restore protected host configuration from the matching bundle, stage
   the exact revision and follow the [mount and bootstrap](../infra/exoscale/README.md).
   Use the retained databases if healthy. For disk loss or DB loss, start
   with fresh isolated bind paths and restore the matched set below.
2. On the isolated recovery host, verify checksum, decrypt and inspect.

   ```sh
   umask 077
   sha256sum -c "$backup.sha256"
   scratch=$(mktemp -d)
   age -d -i "$recovery_key" "$backup" | tar -tf -
   # Review the archive listing before extracting.
   age -d -i "$recovery_key" "$backup" | sudo tar -xpf - --numeric-owner -C "$scratch"
   ```

3. Restore `etc/sphinx` selectively with its modes, including the original
   Karnak encryption key. Set the approved bind and firewall to loopback
   and isolate the target from live writes. Keep the new mount's UUID.
   With Redis and the archive stopped, restore `wildfly`,
   `archive-storage` and `karnak-redis` from the matched export with
   preserved numeric ownership (for example `sudo cp -a "$scratch/wildfly/."
   /srv/sphinx/wildfly/`, repeated for the other two paths).
4. With fresh DB paths, start only both DBs and reinstall any reviewed
   custom roles or grants. Base `pacs` and `karnak` roles already exist.
   Review the global SQL privately and avoid replaying bootstrap role or
   credential changes blindly. Restore archive DB with the release's
   seeded schema and Karnak DB before Liquibase starts.

   ```sh
   sx compose up -d --wait db karnak-db
   sudo cat "$scratch/pacsdb.dump" | sx compose exec -T db pg_restore \
     -U pacs -d pacsdb --clean --if-exists --single-transaction --exit-on-error
   sudo cat "$scratch/karnak.dump" | sx compose exec -T karnak-db pg_restore \
     -U karnak -d karnak --clean --if-exists --single-transaction --exit-on-error
   ```

5. With LDAP still stopped, import its configuration and data into **empty**
   bind paths using the same `slapadd` commands as the local drill:

   ```sh
   sudo cat "$scratch/ldap-config.ldif" | sx compose run --rm --no-deps -T --entrypoint sh ldap -ec '
     test ! -e /etc/openldap/slapd.d/cn=config.ldif
     slapadd -F /etc/openldap/slapd.d -n 0
     chown -R "$LDAP_USER_ID:$LDAP_GROUP_ID" /etc/openldap/slapd.d
   '
   sudo cat "$scratch/ldap-data.ldif" | sx compose run --rm --no-deps -T --entrypoint sh ldap -ec '
     test ! -e /var/lib/openldap/openldap-data/data.mdb
     slapadd -F /etc/openldap/slapd.d -b dc=dcm4che,dc=org
     chown -R "$LDAP_USER_ID:$LDAP_GROUP_ID" /var/lib/openldap/openldap-data
   '
   ```

6. Keep intake fenced. Validate and reconcile the restored point against
   the authorized SOS inventory before running the production-shaped
   stack. The one-shot storage setup reapplies the configured SOS mapping
   and credentials. Do not attach a second writer to the original prefix.
   Test restores using offline Silo or read-only SOS access where suitable.
   Validate routes, QIDO/WADO, a known synthetic study, the independent
   receiver and backup timestamps. Compare new SOS objects created after
   the backup, and document any unindexed objects before approving recovery
   traffic. Dispose of plaintext recovery workspaces under approved custody.

## Recovery without a catalogue

With read-only SOS access, enumerate the authorized prefix independently of
dcm4chee, record object keys and version IDs, download object payloads and
verify integrity against available expected instance manifests. Follow the
[SOS procedure](exoscale-sos.md) to replay into a new empty isolated archive
over C-STORE, compare QIDO and WADO, and restore to an independent receiver.
Confirm expected versions before selecting payloads when there are duplicates.
Retain existing remote objects and versions.

Infrastructure recovery restores services and configuration. DICOM object
recovery restores individually verified payloads. Complete clinical archive
recovery would additionally require authoritative inventory, completeness
and clinical reconciliation of metadata, identities, audit history, access
policy and referenced content. SOS alone cannot reconstruct Karnak routing
and keys, LDAP configuration, credentials, operational history, and all
catalogue and administrative metadata. No production RTO/RPO or ransomware
protection guarantee derives from the synthetic drill.
