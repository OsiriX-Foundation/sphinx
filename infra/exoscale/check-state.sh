#!/usr/bin/env bash
set -euo pipefail

expected=$(cat /etc/sphinx/state.uuid 2>/dev/null || true)
actual=$(findmnt -rn -o UUID --mountpoint /srv/sphinx || true)
options=$(findmnt -rn -o OPTIONS --mountpoint /srv/sphinx || true)
[[ $expected =~ ^[[:xdigit:]-]{36}$ && $actual == "$expected" && ,$options, == *,rw,* ]] || {
    echo 'SPHINX state volume is missing, read-only or has the wrong filesystem UUID.' >&2
    exit 1
}
