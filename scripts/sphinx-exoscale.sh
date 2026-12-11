#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

compose() {
    env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
        docker --host unix:///var/run/docker.sock compose \
        --env-file /etc/sphinx/deployment.env -p sphinx-exoscale \
        -f compose.yaml -f compose.karnak.yaml -f compose.sos.yaml \
        -f compose.ohif.yaml -f compose.dicomweb.yaml -f compose.exoscale.yaml "$@"
}

private_file() {
    local file=$1
    [[ -f $file && ! -L $file && $(stat -c '%u:%a' "$file") == 0:600 ]]
}

check() {
    local certificates
    infra/exoscale/check-state.sh
    [[ -d /etc/sphinx && ! -L /etc/sphinx && $(stat -c '%u:%a' /etc/sphinx) == 0:700 ]]
    private_file /etc/sphinx/deployment.env
    certificates=$(compose config --format json | jq -er '
        .services["storage-init"].environment as $sos |
        .services.dicomweb.environment.SPHINX_DICOMWEB_HOST as $host |
        .services.dicomweb.ports[0].host_ip as $bind |
        [.services.dicomweb.volumes[] | select(.target | startswith("/run/sphinx/"))] as $tls |
        ($tls[0].source | split("/") | .[:-1] | join("/")) as $directory |
        if ($bind != "0.0.0.0" and ($bind | test("^[0-9.]+$"))) and
           ($host | test("^[A-Za-z0-9][A-Za-z0-9.-]*\\.[A-Za-z]{2,63}$")) and
           $sos.SPHINX_S3_BUCKET == "osirix-sphinx" and
           $sos.SPHINX_S3_CONFIRMED_BUCKET == $sos.SPHINX_S3_BUCKET and
           $sos.SPHINX_S3_ENDPOINT == ("https://sos-" + $sos.SPHINX_S3_REGION + ".exo.io") and
           ($sos.SPHINX_S3_PREFIX | length <= 127 and test("^phase1/exoscale-integration/[a-z0-9][a-z0-9-]*$")) and
           ($directory | test("^/etc/sphinx/[A-Za-z0-9][A-Za-z0-9_-]*$")) and
           ($tls | length == 3 and all(.[]; .source == ($directory + "/" + (.target | split("/") | last))))
        then $directory
        else error("Invalid SPHINX bind, hostname, SOS configuration or certificate directory")
        end
    ')
    [[ -d $certificates && ! -L $certificates && $(stat -c '%u:%a' "$certificates") == 0:700 ]]
    private_file "$certificates/tls.key"
    [[ -s $certificates/tls.pem && -s $certificates/htpasswd ]]
    openssl x509 -in "$certificates/tls.pem" -checkend 0 -noout >/dev/null
}

prepare_state() {
    infra/exoscale/check-state.sh
    chmod 0700 /srv/sphinx
    local path
    for path in postgresql ldap-data ldap-config wildfly archive-storage karnak-postgresql karnak-redis staging; do
        [[ ! -L /srv/sphinx/$path ]]
        if [[ ! -d /srv/sphinx/$path ]]; then
            install -d -m 0700 "/srv/sphinx/$path"
        fi
    done
}

backup() {
    local spool=/var/backups/sphinx name
    stage=
    pending=
    infra/exoscale/check-state.sh
    private_file /etc/sphinx/deployment.env
    [[ -s /etc/sphinx/backup-recipients.txt ]]
    [[ $(stat -c %d "$spool") != "$(stat -c %d /srv/sphinx)" ]] || {
        echo 'The backup spool must be on a different filesystem from live state.' >&2
        return 1
    }
    # Keep both DBs online for logical exports. Every other service must be stopped.
    compose ps --status running --services | sort | diff -u <(printf 'db\nkarnak-db\n') -
    trap 'if [[ -n $stage ]]; then rm -rf -- "$stage"; fi
          if [[ -n $pending ]]; then rm -f -- "$pending"; fi' EXIT
    stage=$(mktemp -d /srv/sphinx/staging/backup.XXXXXXXX)
    pending=$(mktemp "$spool/.backup.XXXXXXXX")
    compose exec -T db pg_dump -U pacs -d pacsdb -Fc >"$stage/pacsdb.dump"
    compose exec -T db pg_dumpall -U pacs --globals-only >"$stage/pacs-globals.sql"
    compose exec -T karnak-db pg_dump -U karnak -d karnak -Fc >"$stage/karnak.dump"
    compose exec -T karnak-db pg_dumpall -U karnak --globals-only >"$stage/karnak-globals.sql"
    compose exec -T db pg_restore -l <"$stage/pacsdb.dump" >/dev/null
    compose exec -T karnak-db pg_restore -l <"$stage/karnak.dump" >/dev/null
    compose run --rm --no-deps -T --entrypoint slapcat ldap -n 0 >"$stage/ldap-config.ldif"
    compose run --rm --no-deps -T --entrypoint slapcat ldap -b dc=dcm4che,dc=org >"$stage/ldap-data.ldif"
    test -s "$stage/ldap-config.ldif" && test -s "$stage/ldap-data.ldif"
    git -c safe.directory="$PWD" rev-parse HEAD >"$stage/revision"
    # Includes configuration and credentials. Only the encrypted archive leaves the VM.
    tar -c -C "$stage" . -C /srv/sphinx archive-storage wildfly karnak-redis \
        -C / etc/sphinx etc/fstab -C "$PWD" config compose.yaml compose.karnak.yaml \
        compose.sos.yaml compose.ohif.yaml compose.storage.yaml compose.dicomweb.yaml compose.exoscale.yaml |
        age -R /etc/sphinx/backup-recipients.txt -o "$pending"
    name="sphinx-$(date -u +%Y%m%dT%H%M%SZ)-${stage##*.}.tar.age"
    mv -- "$pending" "$spool/$name"
    (cd "$spool" && sha256sum "$name" >"$name.sha256")
    printf '%s\n' "$spool/$name"
}

[[ $EUID -eq 0 ]] || { echo 'Run with sudo on the dedicated deployment VM.' >&2; exit 1; }
exec 9>/run/lock/sphinx-deployment.lock
flock -x 9
case ${1:-} in
    prepare-state) prepare_state ;;
    check) check ;;
    up) check; compose up -d --wait --wait-timeout 300 ;;
    status) compose ps --all ;;
    down) compose stop -t 45 ;;
    backup)
        # Keep the temporary-path cleanup scoped to the backup action.
        (backup)
        ;;
    compose) shift; compose "$@" ;;
    *) echo 'Usage: sphinx-exoscale.sh {prepare-state|check|up|status|down|backup|compose}' >&2; exit 2 ;;
esac
