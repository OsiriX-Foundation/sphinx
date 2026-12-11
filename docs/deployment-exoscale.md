# Exoscale integration deployment

This design gives Global Access RIS a stable HTTPS endpoint for synthetic
DICOMweb STOW-RS, with a persistent demonstrator operated by the Foundation.
The GitHub main branch already contains the DICOMweb gateway ([PR #10](https://github.com/OsiriX-Foundation/sphinx/pull/10)),
the integrated demonstrator, dcm4chee, PostgreSQL, OpenLDAP, Karnak with
its native validator, OHIF, SOS and offline Silo. The existing
[local deployment](deployment.md), [demo runner](demo-runbook.md) and
[recorded integration results](test-results.md) describe those entry points.
The new final Compose layer adds host persistence, startup guards, resource
budgets and restricted bindings to the existing pinned images.

```mermaid
flowchart LR
    RIS["Global Access RIS"] -->|"HTTPS 443, STOW only"| SG["Dedicated Exoscale security group"]
    Ops["Approved administrator / VPN"] -->|"SSH 22 + local tunnels"| SG
    subgraph VM["Swiss Ubuntu VM with Docker Compose"]
        GW["Existing Nginx gateway"] -->|"Native STOW"| ARC["dcm4chee Archive"]
        ARC --> PG["Archive PostgreSQL"]
        ARC --> LDAP["OpenLDAP"]
        K["Karnak / native validator"] -->|"Internal C-STORE"| ARC
        K --> KP["Karnak PostgreSQL + Redis"]
        K --> M["Synthetic Mailpit"]
        V["OHIF read-only"] -->|"QIDO / WADO"| ARC
        STATE["100 GiB state volume"] --- PG & LDAP & ARC & KP
    end
    SG --> GW
    SG --> T["SSH loopback tunnels"] --> V & K & M & ARC
    ARC -->|"TLS / S3"| SOS["Existing osirix-sphinx SOS bucket"]
    STATE -->|"Encrypted logical / cold exports"| B["Separate approved backup destination"]
```

| Boundary | Binding and trust |
| --- | --- |
| RIS | TCP 443 on the approved IPv4 interface after the exposure gate. Security group source allowlist plus per-RIS authentication. HTTP 80 and all external DIMSE ports closed. |
| Administration | TCP 22, approved administrator/VPN CIDRs and Ed25519 keys. Loopback OHIF `3000`, native archive `39080`, Karnak `28080` and Mailpit `28025` via SSH forwarding. Native archive is unauthenticated and write-capable inside this boundary. |
| Ingress and application | Only gateway and archive share the internal DICOMweb network. Karnak reaches the archive and Mailpit over an internal application network. OHIF uses the existing method-restricted proxy to the archive. |
| Data | Internal archive DB, directory and Karnak DB/Redis segments. The archive has an outbound route for SOS. Docker and root access grant control over the trust boundaries. |
| SOS | Existing private bucket. Its `ch-gva-2` endpoint comes from the ignored SPHINX runtime configuration and prior successful `HeadBucket` / `GetBucketLocation` rehearsal. A fresh bucket query was unnecessary for this preparation. |

```mermaid
flowchart LR
    RIS["Allowlisted RIS IPs"] -->|"443 only"| Edge["Nginx external bind"]
    Admin["Allowlisted admin IPs"] -->|"22 only"| SSH["sshd / loopback forwards"]
    Internet["Other sources"] -->|"No inbound rule"| Denied["Security group denies"]
    SSH --> Viewer["OHIF / native archive / Karnak / Mailpit"]
    Edge -->|"Isolated gateway bridge"| Arc["Archive"]
    Viewer --> Arc
    Arc --- DB["Internal PostgreSQL network"]
    Arc --- LDAP["Internal LDAP network"]
    Arc -->|"Outbound 443"| SOS["SOS"]
```

Use Exoscale security groups and explicit host bindings as the controls for
published ports. Docker may route published ports before UFW rules. Verify
from both allowed and denied sources. The VM also needs outbound DNS, NTP
and HTTPS for bootstrap, packages, images and SOS through the Foundation's
approved egress policy. A later source PACS would need a separate restricted
DIMSE design, including a VPN or agreed TLS transport and a calling-AE
policy. The current overlay publishes no DIMSE port.
[Docker packet filtering and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/)

## Sizing and rollout

Start with `standard.extra-large` (4 vCPU, 16 GB), 50 GiB local root and
100 GiB same-zone external block storage. Select Ubuntu 24.04 LTS x86-64.
The prior ARM64 rehearsal OOM-killed one archive while two complete projects
shared 5.76 GiB. During this preparation idle archives used about 708–782
MiB each, catalogue PostgreSQL 48–64 MiB, LDAP 6–10 MiB, OHIF about
5 MiB, Karnak DB 32 MiB, Redis 13 MiB and Mailpit 30 MiB. Karnak itself
was stopped during that sample. Budget initial headroom for startup and
parallel ingestion. These are integration estimates based on a different
host and light fixtures.

| Service | Initial settings |
| --- | --- |
| Archive | 4 GiB limit, 512 MiB initial heap and 2 GiB max. Budget the remainder for metaspace, native codecs, multipart and S3 buffers. |
| Karnak | 3 GiB limit, 256 MiB initial heap and 1.5 GiB max. Measure the live heap/RSS, native validator and report backlog during DIMSE tests. |
| PostgreSQL | 2 GiB archive, 1 GiB Karnak. Shared buffers 512/128 MiB, work memory 4 MiB per operation per connection, maintenance memory 64 MiB. Measure connections, WAL and query spills. |
| Redis / other services | Redis 512 MiB cap, 192 MiB dataset limit and AOF. Remaining sidecars use 256–512 MiB caps. No restrictive CPU quotas initially. Retain at least 3–4 GiB host and transient headroom and target 25% spare CPU under representative load. |
| Root / state | Allow roughly 20 GiB on root for images, unpacking and the next release, plus OS, capped logs and encrypted backup spool. Reserve at least 25 GiB on the state volume for WildFly temp files, DICOM staging and backup work, with free-space alarms on both disks. Track actual largest study and concurrent upload/spool usage. |

Prefer the 4-core 16 GB VM until measurements justify a resize. The 8 GB
option needs tighter limits or one workflow at a time. The 2-core 16 GB
memory-optimized option is cheaper, but requires CPU/load validation with
archive and validator active. Use one full environment per VM.

Follow the [infrastructure instructions](../infra/exoscale/README.md) to
prepare and attach storage, then the [operations runbook](operations-runbook.md)
for configuration, startup, updates and acceptance. Begin with the gateway
bound to loopback and an empty Global Access CIDR allowlist. Open the
approved endpoint only after the DNS/TLS, credential exchange, source
addresses, validation and backup gates are complete. See the
[integration contract](global-access-integration.md), [recovery plan](disaster-recovery.md),
[cost model](architecture/exoscale-cost.md) and [Compose/SKS decision](architecture/adr-exoscale-compose.md).

## PostgreSQL placement and migration

The pinned `dcm4che/postgres-dcm4chee:17.9-35` initializes database
`pacsdb` with `pacs` as the image bootstrap superuser. Inspection of the
running local image found `10_create-psql.sql`, `20_create-fk-index.sql`,
`30_create-case-insensitive-index.sql` and `35_set-collapse-limit.sh`.
These supply tables, sequences, constraints, indexes and planner settings;
the local database reported only `plpgsql`. Recheck extension, collation,
ownership and settings on the actual source before a move. Karnak has its
own PostgreSQL 17 image and Liquibase schema, and its own encryption key.

| | Local on block storage | Exoscale managed PostgreSQL |
| --- | --- | --- |
| Cost and duties | VM disk share, operator-managed patching, logical backups, restore and recovery tests | Startup-4 estimate CHF 98.49/mo per service, managed engine lifecycle and backups. Verify plan-specific PITR, fork, retention, storage and redundancy. |
| Versions and bootstrap | 17.9 and release-specific archive schema. Local roles and superuser available | Current API lists 15, 16, 17 and 18. Prefer 17 for first rehearsal. A managed admin has restricted privileges; recreate owners/runtime roles and grants, inspect schema/settings and check extensions. |
| Networking and recovery | Internal Docker bridge, local socket/container operations, backups independent of volume | Validate private connectivity where supported, otherwise dedicated IP filters. Require TLS with CA and hostname verification in WildFly JDBC. Test fork/PITR, app cutover and recovery separately. |

For a future migration, restore a synthetic dump into an isolated PostgreSQL
17 target, recreate ownership/privileges as approved and review the collapse
settings and archive JDBC driver and TLS configuration. Map archive admin
and runtime roles explicitly. Review Karnak Liquibase and role restrictions
if migrating it separately. Rehearse schema migration, ingest/query, SOS
reconciliation, OHIF and rollback. Backup both DBs, quiesce writers, take
final dumps, verify counts/owners/permissions, switch the tested JDBC
configuration and run the acceptance suite before reopening intake. Keep
the original DB fenced during the rollback window. Reconcile any writes
made after cutover before returning traffic. A managed service can recover
the PostgreSQL database independently of LDAP, runtime state and SOS.
[Exoscale PostgreSQL API](https://community.exoscale.com/reference/api/dbaas/dbaas-postgresql/) ·
[Exoscale PostgreSQL how-to](https://community.exoscale.com/product/dbaas/service-specific/postgresql/how-to/) ·
[dcm4chee PostgreSQL image](https://github.com/dcm4che-dockerfiles/postgres-dcm4chee)

## Preparation evidence

Local checks used an ARM64 Lima Docker runtime. All 27 unit tests, 16 Compose
matrix/static checks, ShellCheck on the deployment scripts, Terraform
format/config validation and Canonical cloud-config schema validation
passed. The existing disposable Silo gateway suite passed with Karnak
running and stopped, including unauthorized/method failures, multipart
partial responses, storage verification, OHIF HTTP smoke and restoration.
A separate local overlay rehearsal used fresh temporary bind paths and
Silo instead of SOS. It started the services and verified all four SOPs
through TLS STOW, QIDO, object retrieval, WADO and an independent receiver.
The VM boot guard, DB/control-plane connectivity, Exoscale disk attachment,
off-host backup restore and actual RIS compatibility still require
acceptance on approved infrastructure.
