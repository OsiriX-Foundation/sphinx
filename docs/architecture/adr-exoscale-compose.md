# ADR · Docker Compose before Exoscale SKS

**Status** · Proposed for the synthetic integration environment, 11 December 2026.

Use one Ubuntu VM, the existing Compose graph, dedicated persistent block
storage, SOS, and a narrow STOW-RS gateway. A small team can reproduce the
current application topology and rehearse recovery with the tooling it
already operates. The VM, ingress, volume and local database are single
points of failure.

| Topic | Compose VM | A future SKS deployment |
| --- | --- | --- |
| Release and scaling | Pinned layers, one deployment host and one replica. Maintenance windows are explicit. | Can orchestrate independent rollouts and replicas after proving archive and Karnak semantics for shared state and concurrent work. |
| PostgreSQL | Both databases locally on the protected volume with logical dumps. | Evaluate managed PostgreSQL first using verified TLS, runtime roles and migration tests. Karnak DB and Redis need their own availability and recovery designs. |
| LDAP and volumes | One persistent volume and matching init/restore operations. | CSI/PVC lifecycle, zone and attach constraints, identity, directory replication or a supported external directory and backups need deliberate designs. |
| DICOMweb and DIMSE | Existing Nginx route allowlist and separate SSH viewer boundary. DIMSE internal. | Dedicated ingress and carefully scoped TCP routing. Streaming, timeouts, source IP fidelity, TLS, DIMSE transport and PACS allowlists need dedicated testing. |
| Secrets and operations | Root-owned files, systemd ordering, off-host encrypted exports and operator checks. | Workload identity and external secret delivery, image policies, upgrade ownership, private observability and alerting. Restore DB, LDAP, Karnak, Redis, configuration and SOS separately on every rollout model. |
| Availability and cost | Single-VM estimate CHF 149.96/month for synthetic integration. | Small estimated baseline CHF 278.48/month, plus Pro, additional zones, replicas, redundancy and operations as required. Control plane availability alone does not make LDAP, application workers or single-writer storage highly available. |

Revisit SKS when approved availability objectives require elimination of
the VM single point of failure, measured capacity requires multiple
application replicas, multiple persistent environments or release cadence
make VM operations materially harder, or independent rollout/scale control
justifies the added engineering and infrastructure cost. Before migration,
demonstrate the archive and Karnak replica model, DB/network compatibility,
resilience by zone, safe ingress and recovery under failure. Managed
PostgreSQL or separate ingress can be evaluated before SKS. The SOS
interface, gateway contract and dataset reconciliation provide migration
boundaries. See the [cost model](exoscale-cost.md).
