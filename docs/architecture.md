# Architecture and recoverability

## S3 service deployment

```mermaid
flowchart LR
    Source[DICOM sender] -->|C-STORE| Archive[dcm4chee Archive 5]
    Client[DICOMweb client] <-->|QIDO-RS and WADO-RS| Archive
    subgraph Compose[SPHINX Compose project]
        Archive -->|Catalogue and object locations| DB[(PostgreSQL)]
        Archive -->|AEs and storage descriptors| LDAP[(OpenLDAP)]
        Archive -->|DICOM object payloads| S3[(Silo S3)]
        Bucket[Bucket initialization] --> S3
        Storage[Storage configuration] --> LDAP
    end
```

Compose runs four persistent services and two initialization jobs. PostgreSQL
stores the catalogue. OpenLDAP supplies the archive configuration. Silo
stores the DICOM objects. dcm4chee exposes DIMSE and DICOMweb on loopback.
The startup sequence creates the private bucket, binds the archive's storage
descriptor to that bucket, and waits for dcm4chee to answer QIDO. Senders
and clients use the archive endpoints directly. [Deployment runbook](deployment.md)

The [SOS overlay](exoscale-sos.md) reuses the archive, catalogue, LDAP
initializer and optional gateway in a separate local Compose project. The
initializer points the fresh archive at an existing private SOS test bucket
using verified HTTPS. The PostgreSQL catalogue still binds object keys to
the LDAP storage ID. An independent host-side client can read those keys
directly from SOS. The live synthetic matrix verified SOS archival and
restoration across all three ingestion routes. [SOS results](test-results.md#live-exoscale-sos--8-december-2026)

## Optional Karnak gateway

```mermaid
flowchart LR
    Source[DICOM source] -->|C-STORE| Karnak[Karnak forward node]
    Karnak -->|Real C-STORE destination| Arc[dcm4chee archive]
    Arc --> DB[(Catalogue)]
    Arc --> S3[(Silo S3)]
    Karnak -->|Virtual destination| Validator[Native DICOM Validator]
    Validator -->|HTML via internal SMTP| Mailpit[Local Mailpit]
    Arc -->|WADO-RS| Client[Restore client]
    Client -->|C-STORE| Receiver[Independent receiver]
```

The optional project uses a dedicated PostgreSQL database for gateway
configuration and Redis for cache. Source DIMSE status, archive
completeness, validation findings and report delivery are separate checks.
Direct archive C-STORE and DICOMweb remain available. Retrieval and restore
use the archive, and the fresh-environment drill can recover the catalogue
and objects or replay the objects with Karnak absent. [Karnak runbook](karnak.md)

## Optional OHIF viewer

```mermaid
flowchart LR
    Browser[Local browser] --> OHIF[OHIF and nginx]
    OHIF -->|Read-only QIDO-RS and WADO-RS| Arc[dcm4chee archive]
    Arc --> DB[(Catalogue)]
    Arc --> Storage[(Filesystem, Silo or SOS)]
    Arc -->|WADO-RS| Client[Restore client]
    Client -->|C-STORE| Receiver[Independent receiver]
```

Only nginx and dcm4chee share the viewer network. nginx publishes a loopback
endpoint and forwards the archive's canonical DICOMweb paths, preserving
same-origin BulkDataURIs. OHIF uses the same interface for the original
and recovered archive. Object downloads, catalogue reconstruction and dataset
integrity verification run independently of the viewer.
[OHIF runbook](ohif.md)

## Optional DICOMweb ingress

```mermaid
flowchart LR
    Demo[Synthetic RIS client] -->|HTTPS and authenticated STOW-RS| Gateway[SPHINX Nginx ingress]
    Partner[Global Access RIS · proposed] -.->|Partner connection to agree| Gateway
    Gateway -->|Native STOW-RS| Arc[dcm4chee Archive 5]
    Arc --- DB[(PostgreSQL catalogue)]
    Arc --- LDAP[(OpenLDAP configuration)]
    Arc --> Store[(Silo or Exoscale SOS)]
    OHIF[Local OHIF] -->|Read-only QIDO and WADO| Arc
    Arc -->|WADO then independent C-STORE| Receiver[Restore receiver]
    Source[C-STORE sender] --> Karnak[Existing optional Karnak route]
    Karnak -->|Archive destination| Arc
    Karnak --> Native[Native validator and Mailpit]
    Arc -.->|Proposed asynchronous C-STORE export| Validation[Validation-only Karnak destination]
```

Solid links show the implemented paths verified with synthetic data. Dashed
links show proposed partner connectivity and the unresolved validation
design. The ingress and OHIF use separate Nginx services and separate
archive-facing Docker networks. Only ingress is attached to its loopback
HTTPS edge. The write identity can reach only the fixed STOW route. The
archive, catalogue and recovery pipeline operate independently of Karnak.
[Integration contract](global-access-integration.md) · [Validation decision](decisions.md#adr-003--validation-of-dicomweb-ingestion)

## Filesystem baseline and recovery clients

```text
Synthetic source -- C-STORE --> dcm4chee Archive 5
                                  |-- PostgreSQL catalogue
                                  |-- OpenLDAP device, AEs and storage configuration
                                  `-- named volume at /storage/fs1 (DICOM objects)

dcm4chee -- QIDO-RS / WADO-RS --> local test client -- C-STORE --> independent storescp
```

The Compose project owns separate archive, database, LDAP and WildFly volumes.
The host test client saves a manifest of identifiers and SHA-256 digests before
simulated source loss. The receiver writes its own DICOM files and has no
connection to the archive database, LDAP or storage volumes.

The [S3 test variant](s3.md) and [recovery drill](recovery-drill.md) use
independent Compose projects. They exercise the same archive and storage
components. The Python runner generates synthetic fixtures and verifies
their recovery from those services.

The [interoperability matrix](test-results.md#dicom-interoperability-and-preservation--8-december-2026)
uses the existing S3 deployment to exercise direct archive C-STORE,
Karnak C-STORE, and direct STOW-RS. It compares QIDO's instance-to-series
mapping, direct S3 objects, WADO exports and the independent receiver.
The checks measure transfer syntax, parsed attributes, encoded pixel
data, decoded image samples, and full Part 10 identity separately. An SR
can retain its complete content and references when the archive rewrites
the encoding of its sequences. Keep that distinction when choosing a
preservation check for a future signed report format.

## Catalogue and object storage

PostgreSQL links study and series records to instances and their locations.
A location records a storage ID, storage path, transfer syntax, size and
status. LDAP resolves the storage ID to a descriptor with a URI and any
provider-specific settings. For a filesystem URI, the storage path selects the
file relative to the configured root. For S3, the descriptor identifies the
endpoint and bucket and the location path identifies the object key. An
object key need not encode readable DICOM UIDs. [Location entity in 5.35.2](https://github.com/dcm4che/dcm4chee-arc-light/blob/5.35.2/dcm4chee-arc-entity/src/main/java/org/dcm4chee/arc/entity/Location.java) · [Upstream storage configuration](https://github.com/dcm4che/dcm4chee-arc-light/wiki/Generic-Storage)

If PostgreSQL is lost, normal QIDO and WADO lose the index they use to find
instances and locate the objects. With complete standalone Part 10 objects and
storage access, an operator can list and download objects, read their embedded
identifiers and re-ingest them into an empty archive. Replay creates a new
catalogue from the DICOM contents. Reconciliation would still be needed for
completeness, duplicates, rejections and metadata managed only in the old
catalogue.

Recovery of the original archive would require a coordinated backup of the
PostgreSQL database, LDAP data and configuration (including schema and storage
descriptors), required deployment settings and credentials, and the DICOM
objects. Retain the versions and verify that the database location paths
resolve to the corresponding object versions. The [recovery drill](recovery-drill.md)
quiesces writes and copies those inputs into a separate local project. The
restore relies on the database role and password, LDAP bind credentials,
and the S3 credential and store mapping in the descriptor. WildFly and archive
volumes are initialized fresh in the drill.

In the dependency outage checks, PostgreSQL loss interrupted QIDO and WADO
on the running archive. The already initialized archive answered both
requests with LDAP stopped, but a cold start required LDAP. See the
[recorded outage checks](test-results.md#dependency-outage-checks).
