#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=/dev/null
. /etc/os-release
[[ $ID == ubuntu && $VERSION_CODENAME == noble && $(dpkg --print-architecture) == amd64 ]]

install -d -m 0755 /etc/apt/keyrings /etc/docker /etc/systemd/journald.conf.d /opt/sphinx
install -d -m 0700 /etc/sphinx /etc/sphinx/secrets /etc/sphinx/certificates /var/backups/sphinx
if ! mountpoint -q /srv/sphinx; then
    install -d -m 0700 /srv/sphinx
fi

if [[ ! -e /etc/docker/daemon.json ]]; then
    cat >/etc/docker/daemon.json <<'JSON'
{
  "log-driver": "local",
  "log-opts": {"max-size": "20m", "max-file": "5"}
}
JSON
fi
cat >/etc/systemd/journald.conf.d/60-sphinx.conf <<'CONF'
[Journal]
Storage=persistent
SystemMaxUse=1G
CONF
systemctl restart systemd-journald
systemctl enable --now systemd-timesyncd

key=$(mktemp)
trap 'rm -f -- "$key"' EXIT
curl --proto '=https' --tlsv1.2 -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$key"
install -m 0644 "$key" /etc/apt/keyrings/docker.asc
cat >/etc/apt/sources.list.d/docker.sources <<'CONF'
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
CONF
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
