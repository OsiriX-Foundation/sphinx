# Blockers and open checks

- The [fresh-environment drill](recovery-drill.md) passed on the same local
  Docker host using new containers, volumes and an S3 bucket. Recovery on a
  separate host, loss of the object store or backup media, and restore from
  a backup taken during active ingest remain untested.
- The catalogue-free proof replayed all three objects from a bucket dedicated
  to one synthetic study. It did not demonstrate reconciliation against the
  lost catalogue, inventory at scale, duplicate/rejection handling, or
  restoration of catalogue-only metadata.
- The [Exoscale SOS overlay](exoscale-sos.md) awaits an authorized test
  bucket and restricted credentials. Runtime SOS signing, TLS, IAM and
  recovery checks are pending. Storage versioning and credential rotation
  remain untested.
- Local preservation evidence covers Secondary Capture and the synthetic
  CT/MR, JPEG 2000, JPEG-LS, PDF and SR [interoperability matrix](test-results.md#dicom-interoperability-and-preservation--8-december-2026).
  Vendor acquisitions, enhanced multiframe data, and signed report
  preservation remain open.
- See [test results](test-results.md) for the artifacts and verified outcomes.

## Karnak

- In v2.0.1 the initial REST writes persisted, but the live DICOM gateway
  aborted transfers until restarted. The [runbook](karnak.md) includes the
  restart and readiness check. Confirm the supported live reload behavior
  with the maintainer.
- Failed SMTP delivery logged an error and produced no report within the
  bounded post-outage observation. The release keeps pending report batches
  in memory and removes a batch before attempting to send. Archival remains
  independently verifiable.
- The observed archive connection failure and DIMSE refusal returned
  `0x0110`. Sender resend succeeded after service recovery. Source
  `0xA700` mapping for upstream timeouts, DICOM warning normalization,
  and a forced internal validator exception remain without runtime evidence.
- Behavior under load remains open. Global Access report format, signing,
  identifiers and interface details remain open.
