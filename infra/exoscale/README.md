# Foundation-owned Exoscale infrastructure

This Terraform root proposes one dedicated Swiss VM, security group,
allowlisted IPv4 rules and a persistent block volume attached through the
Compute resource. The existing SOS bucket, backups, DNS and certificate
issuance are external dependencies. Provider `0.78.1` is pinned and locked.
No backend service is required. Review this plan before any expenditure.

## Local validation

```sh
terraform -chdir=infra/exoscale fmt -check -recursive
terraform -chdir=infra/exoscale init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/exoscale validate
```

## After explicit approval

On a trusted workstation in the Foundation's SPHINX organization, set
`umask 077`. Copy `terraform.tfvars.example` to an operator-owned directory
outside Git, such as `$HOME/.config/sphinx/exoscale-integration.tfvars`, and
set the real public key and admin CIDRs. Confirm zone, template, quota and
instance type in the SPHINX account, and the same zone as SOS where
available. Supply short-lived or restricted `EXOSCALE_API_KEY` and
`EXOSCALE_API_SECRET` from an approved credential store. Scope them to
instance, template lookup, volume and security group operations.
Begin with `global_access_cidrs = []`.

```sh
umask 077
vars="$HOME/.config/sphinx/exoscale-integration.tfvars"
plan="$HOME/.config/sphinx/exoscale-integration.tfplan"
terraform -chdir=infra/exoscale init -input=false -lockfile=readonly
terraform -chdir=infra/exoscale plan -input=false -var-file="$vars" -out="$plan"
terraform -chdir=infra/exoscale show "$plan"
# Execute only after the saved plan and expenditure have been approved.
terraform -chdir=infra/exoscale apply "$plan"
terraform -chdir=infra/exoscale output
unset EXOSCALE_API_KEY EXOSCALE_API_SECRET
```

Protect local state, lock, plan and backup files with workstation ACLs and
encrypted disk. Keep one state owner and the approved encrypted off-host
state backup. Plans/state contain IDs, IPs, SSH public material and bootstrap
content. Export neither plans nor state to CI or application backup logs.
Require peer review of changes. Validate that only the dedicated security
group is associated with the VM. Enforce SSH key rotation via the guest
account with a tested second session. Terraform guards deletion of the VM
and volume. Provider-side VM protection adds a separate gate. A VM replacement,
zone change or detach/reattach is a planned maintenance operation with a
recent recoverable backup, explicit volume ID check and deliberate state
reconciliation. Removing the resource block removes its Terraform lifecycle
guard. Never initialize a replacement volume unless it is new and designated.

## Bootstrap and attach the state filesystem

`cloud-init` updates Ubuntu, creates the key-only `sphinx-admin` sudo
account, disables root/password SSH and uses Docker's signed Ubuntu APT
repository. It installs diagnostics, time sync and bounded Docker/journal logs.
Application files are staged separately by the operator. On the new VM
verify the SSH host key out of band and then run:

```sh
sudo cloud-init status --wait --long
sudo docker version
sudo docker compose version
sudo sshd -T | grep -E 'passwordauthentication|kbdinteractiveauthentication|permitrootlogin|allowusers'
timedatectl
lsblk -o NAME,PATH,SIZE,TYPE,FSTYPE,UUID,SERIAL,MOUNTPOINTS
findmnt /
ls -l /dev/disk/by-id
```

Match the dedicated Exoscale attachment ID to the guest serial/by-id path.
Confirm the device and all child devices have no filesystems, mounted data
or partition tables. Inspect with `sudo wipefs -n "$device"` and
`sudo blkid -p "$device"`. An empty result is expected for a new disk.
If identity or signatures are uncertain, stop and investigate. Only after
explicit approval to initialize that **new** volume, run
`sudo mkfs.ext4 -L sphinx-state "$device"`. For a retained volume instead
obtain its known UUID and mount it directly. Do not copy the commands below
until `device` names the verified by-id path.

```sh
uuid=$(sudo blkid -s UUID -o value "$device")
test -n "$uuid"
sudoedit /etc/fstab
# Add exactly one entry, substituting the verified UUID:
# UUID=<uuid> /srv/sphinx ext4 defaults,nofail,nodev,nosuid 0 2
sudo systemctl daemon-reload
sudo mount /srv/sphinx
printf '%s\n' "$uuid" | sudo install -m 0600 /dev/stdin /etc/sphinx/state.uuid
sudo findmnt --mountpoint /srv/sphinx
```

Transfer the approved, exact repository revision by a trusted mechanism
and install it root-owned under `/opt/sphinx/application`, including Git
revision metadata for backup auditing. Keep runtime secrets under
`/etc/sphinx`. Finish before enabling any service:

```sh
cd /opt/sphinx/application
sudo ./scripts/sphinx-exoscale.sh prepare-state
sudo install -D -m 0644 infra/exoscale/docker-state.conf /etc/systemd/system/docker.service.d/60-sphinx-state.conf
sudo install -m 0644 infra/exoscale/sphinx.service /etc/systemd/system/sphinx.service
sudo systemctl daemon-reload
sudo systemctl restart docker
```

Leave the mode 0700 root-disk mountpoint empty. The Docker unit checks the
mounted UUID even after Engine restart, before Docker restart policies can
start containers. Compose also refuses to create missing host data paths.
Use this Docker host for SPHINX only. For a replacement VM, attach the retained
data volume after fencing the old VM, re-establish the UUID/fstab binding,
reinstall the approved revision and unit, recover protected host configuration,
and follow the [recovery runbook](../../docs/disaster-recovery.md).
[Official Ubuntu Docker installation](https://docs.docker.com/engine/install/ubuntu/) ·
[Exoscale block storage](https://community.exoscale.com/product/storage/block-storage/overview/)
