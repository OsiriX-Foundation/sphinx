#!/usr/bin/env bash
# Generate a fresh loopback-only certificate and a synthetic RIS identity.
set -euo pipefail
set +x
umask 077
cd "$(dirname "$0")/.."

# Keep generated material under the repository's ignored data directory.
directory=${1:-data/dicomweb}
if [[ ! "$directory" =~ ^data/dicomweb(-[a-z0-9]+)*$ || -L data ]]; then
    printf 'Use data/dicomweb or a suffixed path such as data/dicomweb-test.\n' >&2
    exit 2
fi
if ! mkdir "$directory"; then
    printf 'Use a fresh directory to rotate credentials.\n' >&2
    exit 1
fi

trap 'rm -f -- "$directory/tls.pem" "$directory/tls.key" "$directory/htpasswd" "$directory/client.netrc"; rmdir -- "$directory"' EXIT
openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 90 -subj '/CN=SPHINX local DICOMweb' \
    -addext 'subjectAltName=IP:127.0.0.1' -keyout "$directory/tls.key" -out "$directory/tls.pem" 2>/dev/null
password=$(openssl rand -hex 32)
hash=$(printf '%s\n' "$password" | openssl passwd -apr1 -stdin)
printf 'ris:%s\n' "$hash" > "$directory/htpasswd"
printf 'machine 127.0.0.1 login ris password %s\n' "$password" > "$directory/client.netrc"
# The unprivileged Nginx worker reads this hash via a single-file bind mount.
# On the host, the enclosing directory is accessible only by its owner.
chmod 644 "$directory/htpasswd"
trap - EXIT
printf 'Generated certificate and synthetic RIS credentials in %s\n' "$directory"
