# Exoscale integration cost model

CHF before tax, based on the official CHF rate feed checked 11 December
2026. A 720-hour month normalizes comparison. Billing follows actual usage
and month length. Reserve budget after confirming the Foundation quote.
[Exoscale pricing](https://www.exoscale.com/pricing/) ·
[CHF Compute feed](https://portal.exoscale.com/api/pricing/opencompute) ·
[Block Storage](https://portal.exoscale.com/api/pricing/blockstorage) ·
[SOS](https://portal.exoscale.com/api/pricing/sos) ·
[Network](https://portal.exoscale.com/api/pricing/network) ·
[PostgreSQL](https://portal.exoscale.com/api/pricing/dbaas-pg) ·
[SKS](https://portal.exoscale.com/api/pricing/sks)

| Component | Unit rate | 720-hour estimate |
| --- | ---: | ---: |
| Standard Large 4 vCPU / 8 GB | 0.09333/h | 67.20 |
| Standard Extra-Large 4 vCPU / 16 GB | 0.18667/h | 134.40 |
| Memory Extra-Large 2 vCPU / 16 GB | 0.14000/h | 100.80 |
| Memory Huge 4 vCPU / 32 GB | 0.28000/h | 201.60 |
| Root, 50 GiB | 0.00014/GiB-h | 5.04 per VM |
| Persistent block volume, 100 GiB | 0.00014/GiB-h | 10.08 |
| PostgreSQL Startup-4, provider lists 80 GB and 100 connections | 0.13679/h | 98.49 per service |
| IPv4 load balancer | 0.03472/h | 25.00 |
| SKS Starter control plane | 0/h | 0.00 |
| SKS Pro control plane | 0.054995/h | 39.60 |
| Standard SOS, first 512 TiB | 0.00002750/GiB-h | 0.01980/GiB |
| Public SOS egress | 0.02000/GiB | Usage |
| Compute external egress beyond eligible allowance | 0.02000/GiB | Usage |

Synthetic budget assumes 1 GiB billable DICOM SOS, 20 GiB encrypted backup
occupancy after retention in a separate Standard SOS destination, and
1 GiB direct external SOS reads per month (CHF 0.44 rounded).
Same-provider internal traffic and inbound traffic are free under the
published terms. Compute has up to 1.42 GiB/h per instance of free public
egress (about 1 TiB/month) subject to billing rules. Direct off-platform
SOS retrieval uses the SOS egress rate. Public instance IPv4 is included.
Optional Exoscale DNS single-zone package adds CHF 1/month. An optional
extra Elastic IP adds about CHF 10/month. Neither is included. The single
VM needs no load balancer. [Exoscale billing](https://community.exoscale.com/platform/billing/)

| Scenario | Base services, monthly CHF | Synthetic | 1 TB | 10 TB | 50 TB |
| --- | ---: | ---: | ---: | ---: | ---: |
| A · 8 GB VM | 82.32 | 82.75 | 107.63 | 331.84 | 1,328.36 |
| B · **16 GB VM recommended** | **149.52** | **149.96** | **174.83** | **399.05** | **1,395.56** |
| C · 32 GB memory-optimized VM | 216.72 | 217.16 | 242.03 | 466.24 | 1,462.76 |
| D · 16 GB VM + one Startup-4 | 248.01 | 248.45 | 273.32 | 497.54 | 1,494.05 |
| E · two 8 GB SKS workers, Starter, Startup-4 and one IPv4 load balancer | 278.04 | 278.48 | 303.35 | 527.57 | 1,524.08 |

E uses two 50 GiB worker roots and 100 GiB aggregate persistent volumes
for remaining state, and costs CHF 39.60 more on Pro. D and E keep the
Karnak database local to their deployment. A dedicated second Startup-4
would add CHF 98.49. A comparable 2-core 16 GB VM is CHF 115.92 before
archive and backup usage. These figures size the integration topology,
including for archive cost sensitivity. At 1, 10 or 50 TB the required
database, worker/VM, throughput and recovery capacity require separate sizing.

One decimal TB is 10^12 bytes or about 931.32 GiB. One TiB is 1,024 GiB.
For the archive columns, use Standard SOS and assume each current object
is at least 128 KiB, billable retained versions add 25% of current bytes,
and 10% of current bytes are read directly from SOS externally each month.
Thus billable DICOM occupancy is about 1,164, 11,642 and 58,208 GiB,
and monthly egress about 93, 931 and 4,657 GiB respectively.
Apply the 128 KiB floor to each separately billed object/version:
`sum(max(stored_bytes, 131072)) / 2^30`. A 32 KiB object bills as 128 KiB
before versions. Inventory and actual version churn can move this estimate
substantially. All scenarios remain under the Tier 1 threshold. No changes
to storage class, retention, versioning or Object Lock are included.

Excluded are taxes, incident/restore spikes, object-count effects beyond
the stated assumptions, larger DB tiers, extra DB storage, snapshots,
support, DNS registrar, paid certificates, external monitoring, cross-provider
backup, operator time and growth. Current SOS bucket occupancy and account
discounts were outside the cost model.
