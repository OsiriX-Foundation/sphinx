# Blockers and open checks

- The [fresh-environment drill](recovery-drill.md) passed on the same local
  Docker host using new containers, volumes and an S3 bucket. Recovery on a
  separate host, loss of the object store or backup media, and restore from
  a backup taken during active ingest remain untested.
- The catalogue-free proof replayed all three objects from a bucket dedicated
  to one synthetic study. It did not demonstrate reconciliation against the
  lost catalogue, inventory at scale, duplicate/rejection handling, or
  restoration of catalogue-only metadata.
- Exoscale SOS, storage versioning, bucket ACLs and credential rotation remain
  untested. The drill reused the local configuration credentials in the fresh
  project.
- Evidence covers one synthetic study across two series of uncompressed,
  single-frame Secondary Capture images. Compressed syntaxes and other IODs
  remain untested. Source dataset bytes matched the S3 payloads after removing
  Part 10 file headers. WADO added Issuer of Patient ID, and exact original
  Part 10 preservation did not pass.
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
- The comparison covers synthetic Secondary Capture with Explicit VR
  Little Endian. Other IODs, compressed syntaxes, and behavior under load
  remain open. Direct local STOW-RS passed for synthetic images. Global
  Access report format, signing, identifiers and interface details remain
  open.
