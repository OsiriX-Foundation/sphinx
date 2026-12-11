# Proposed Global Access DICOMweb integration

The Phase 1 gateway accepts a finalized synthetic examination over HTTPS and
forwards it to dcm4chee Archive 5.35.2. The generic Python client represents
an RIS sender. Global Access has yet to confirm and exercise its interface.
See the [architecture diagram](architecture.md#optional-dicomweb-ingress) and
the [local deployment commands](deployment.md#optional-dicomweb-ingress).

## Interface

| Item | Local contract |
| --- | --- |
| Stable base | `https://127.0.0.1:8443/dicomweb` |
| Store | `POST https://127.0.0.1:8443/dicomweb/studies` |
| Request | `multipart/related; type="application/dicom"; boundary=…`, one DICOM Part 10 file per part with `Content-Type: application/dicom` |
| Response requested by the client | `Accept: application/dicom+json` |
| Archive destination | `http://arc:8080/dcm4chee-arc/aets/DCM4CHEE/rs/studies` on the isolated Compose network |
| Write access | Generated Basic credentials over TLS 1.2 or 1.3, bound to IPv4 loopback on the Docker host |
| Health | `GET` or `HEAD /healthz` returns 204 while Nginx is live. Compose readiness uses a container-local QIDO probe against the archive AE |
| Read access | The RIS identity has no QIDO or WADO route. An operator uses the existing local archive or read-only OHIF to verify the examination |

Start the stack and generate the loopback certificate and credentials using the
[deployment runbook](deployment.md#optional-dicomweb-ingress). Generate a
prepared synthetic examination and send it with curl. The netrc file keeps the
password out of the command line. The certificate is explicitly trusted and
verified for `127.0.0.1`.

```sh
run=$(.venv/bin/python scripts/ris-demo.py prepare)
curl --noproxy '*' --cacert data/dicomweb/tls.pem \
  --netrc-file data/dicomweb/client.netrc \
  --request POST -H "@$run/stow-headers.txt" \
  --data-binary "@$run/stow.multipart" \
  --output "$run/curl-response.body" --write-out 'HTTP %{http_code}\n' \
  https://127.0.0.1:8443/dicomweb/studies
```

The Python sender builds the request, checks TLS, and records the actual
response in `response.body` and `acknowledgement.json` in the printed run
directory. Each invocation without a run argument generates fresh UIDs.

```sh
.venv/bin/python scripts/ris-demo.py send
# A prepared fixture can also be sent with: .venv/bin/python scripts/ris-demo.py send "$run"
```

Nginx streams the body and response without transcoding, preserves the
query string, Content-Type and boundary, Accept, and native response status
and body. The gateway drops caller credentials and unrelated request headers
before forwarding and makes no upstream retries. Successful responses and
upstream errors pass through. The accepted route uses a fixed native AE
and path. It cannot reach archive administration, WildFly management,
PostgreSQL or LDAP.

| Variable | Default | Scope |
| --- | --- | --- |
| `SPHINX_DICOMWEB_MAX_BODY` | `256m` | Maximum total multipart request bytes, including framing |
| `SPHINX_DICOMWEB_BODY_TIMEOUT` | `60s` | Idle time between client request body reads |
| `SPHINX_DICOMWEB_CONNECT_TIMEOUT` | `5s` | Connection to the archive |
| `SPHINX_DICOMWEB_SEND_TIMEOUT` | `60s` | Idle time between writes upstream or to the client |
| `SPHINX_DICOMWEB_READ_TIMEOUT` | `120s` | Idle time between archive response reads |

These limits are distinct from a sender's overall deadline and any archive
limits. Agree practical examination and batch sizes before integration.
A streamed or interrupted request may commit some complete parts before
failing. Reconcile against source inventory before attempting a resend.
[NGINX proxy directives](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

## Acknowledgement examples and reconciliation

The synthetic Silo examination returned HTTP 200 and
`Content-Type: application/dicom+json`. The excerpt below shows the actual
DICOM JSON fields with the synthetic UIDs shortened and three entries omitted.

```json
{
  "00081190": {"vr": "UR", "Value": ["http://127.0.0.1:8443/dcm4chee-arc/aets/DCM4CHEE/rs/studies/<StudyUID>"]},
  "00081199": {"vr": "SQ", "Value": [{
    "00081150": {"vr": "UI", "Value": ["1.2.840.10008.5.1.4.1.1.2"]},
    "00081155": {"vr": "UI", "Value": ["<SuccessfulSOPUID>"]},
    "00081190": {"vr": "UR", "Value": ["http://127.0.0.1:8443/dcm4chee-arc/aets/DCM4CHEE/rs/studies/<StudyUID>/series/<SeriesUID>/instances/<SuccessfulSOPUID>"]}
  }]}
}
```

The mixed request returned HTTP 202. It included one entry in
`00081199` and the following failed entry in `00081198` with
`00081197` Failure Reason `272` (`0x0110`).

```json
{
  "00081198": {"vr": "SQ", "Value": [{
    "00081150": {"vr": "UI", "Value": ["1.2.840.10008.5.1.4.1.1.2"]},
    "00081155": {"vr": "UI", "Value": ["<FailedSOPUID>"]},
    "00081197": {"vr": "US", "Value": [272]}
  }]}
}
```

Use the Referenced SOP Sequence for successful and warned instances
(`00081196` Warning Reason) and the Failed SOP Sequence for refusals.
An omitted, ambiguous or unreadable acknowledgement leaves the instance
outcome unknown. Flag unexpected references and reconcile a missing response
or HTTP error. The pinned archive acknowledged both an identical retransmission
and a conflicting image with the same SOP UID as HTTP 200. WADO and Silo still
held the original pixel data and the catalogue retained the same single
storage key. The result is specific to the tested archive settings and fixture.
An acknowledgement therefore cannot establish which content was retained.
See the [scenario results](test-results.md#sphinx-dicomweb-ingress--9-december-2026).

dcm4chee emits HTTP retrieval URLs with the loopback authority and its native
AE path. They are informational for this write-only endpoint and the gateway
relays them unchanged. If a partner must dereference them, agree an explicitly
authorized retrieval origin first. Configure dcm4chee's HTTP listener and
trusted reverse proxy so the archive constructs URLs with that origin's scheme,
authority and routed path, or define the separate retrieval base and build
requests using the UIDs. Verify both study and instance URLs before including
them in the partner contract.

Before transfer, inventory every intended source SOP with study, series,
SOP class, syntax and hashes. The fixture links three CT images and one
Encapsulated PDF to the same Study Instance UID, Patient ID, issuer and
accession, and gives the report its own Series Instance UID. Actual reports
could be DICOM SR, Encapsulated PDF or another agreed format. The preserved
synthetic PDF provides evidence about this payload, with signed report
preservation still to be verified.

The acceptance command records expected, acknowledged, indexed, missing and
unexpected UIDs and maps verified S3 keys to SOPs. It checks study/series
association through QIDO, reads and verifies the S3 objects independently,
and compares WADO and independent C-STORE receiver content to the source
manifest. QIDO establishes catalogue presence. S3 reads establish persistence
at the time of the test. The receiver establishes recoverability for those
objects. IOD conformance and long-term durability need their own evidence.
The existing [recovery drill](recovery-drill.md) covers archive reconstruction
and catalogue-free replay.

## Decisions for Global Access · unconfirmed

| Decision | Evidence or agreement needed |
| --- | --- |
| Actual DICOMweb implementation | Confirm supported methods, media types, batch limits, status bodies and how the RIS represents partial and unknown outcomes |
| Images from the source PACS | Identify who obtains them, by which interface, with which inventory and completeness signal |
| Transfer trigger | Confirm the event, timing, and handling of late or incomplete image sets |
| Patient ID and issuer | Identify assigning authority, accession scoping and cross-system mapping |
| Report format and association | Agree SOP class or alternative, Study UID relationship, and source report identifiers |
| Digital signatures | Identify signed bytes and signature location, obtain a synthetic signed sample and define verification on restore |
| Amendments and versions | Agree how amended reports and replacement instances are identified and discoverable |
| Authentication and network | Agree protected connectivity, trusted certificates and identities, and how to rotate or revoke them |
| Retry ownership | Agree which system reconciles uncertain delivery, how duplicates and conflicts are resolved, and who approves retransmission |
| Historical and continuous backup | Agree backfill scope, checkpoints and ongoing transfer cadence |
| Validation frequency | Agree what to validate, when to run it and how to surface findings |

For a partner test, replace local Basic authentication with an agreed
machine-to-machine mechanism at the gateway. mTLS can bind a client
certificate to the same STOW route. OAuth2 client credentials can use a
trusted token verifier that checks audience and a store-only scope before
proxying. Review account or certificate rotation, network restrictions,
monitoring without patient identifiers, and the separate read authority
before connecting a partner. The local self-issued certificate, shared
test identity and loopback deployment are the current security boundary.

## Exoscale integration handoff

The proposed endpoint is `https://sphinx.example.org/dicomweb/studies`.
The actual hostname, trusted certificate chain, approved Global Access
egress CIDRs and primary/backup technical contacts need confirmation.
Keep ingress closed during a loopback-only TLS rehearsal. The
[operations runbook](operations-runbook.md) describes the tunnel and
exposure gates.

| Contract item | Proposal for confirmation |
| --- | --- |
| Operation | Only `POST /dicomweb/studies` with DICOM multipart bodies. Conform to the acknowledgement and reconciliation rules above. |
| Authentication | TLS plus one dedicated, high-entropy integration credential is available for this phase. Confirm client support. mTLS is an alternative if both sides can operate certificate issuance, renewal and revocation. OAuth2 client credentials would require an agreed issuer, token validation and audience/scope enforcement. |
| Limits | Default 256 MiB per request, 60s client body and upstream I/O idle timeouts, 5s connect and 120s response idle timeout. Four concurrent requests per source, 16 total, with 429 when the limit is reached. Confirm study sizes, multipart framing, transfer syntax, client timeout, expected concurrency and retry/backoff behavior before release. |
| Read access | OHIF QIDO/WADO and operator reconciliation use a separate SSH trust boundary. The RIS credential cannot search or retrieve. Archive acknowledgements are relayed unchanged and may contain native retrieval references. Treat those references as informational. For operator retrieval, use the OHIF localhost origin and its same-origin WADO URLs through the SSH tunnel. Any RIS read contract needs an explicitly scoped identity and authorization design. |

The proxy sets the configured hostname and HTTPS forwarding header for the
archive while passing the native acknowledgement body. It does not transcode
DICOM or retry POST. On interruption, timeout or partial acknowledgement,
reconcile the original SOP set with the archive operator before retrying,
because reported HTTP success and study completeness are separate checks.
Use the [acceptance plan](operations-runbook.md#acceptance-after-provisioning)
and approved synthetic fixtures with Global Access before declaring the
endpoint usable.
