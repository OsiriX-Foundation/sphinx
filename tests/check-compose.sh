#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Render with explicit non-secret values. Ignore any local .env file.
export POSTGRES_PASSWORD=ci-postgres-placeholder
export LDAP_ROOTPASS=ci-ldap-root-placeholder
export LDAP_CONFIGPASS=ci-ldap-config-placeholder
export SPHINX_S3_ACCESS_KEY=ci0000000000
export SPHINX_S3_SECRET_KEY=ci1111111111
export SPHINX_KARNAK_DB_PASSWORD=ci-karnak-db-placeholder
export SPHINX_KARNAK_DB_KEY=ci-karnak-key-placeholder
export SPHINX_KARNAK_ADMIN_PASSWORD=ci-karnak-admin-placeholder
export SPHINX_SOS_ENDPOINT=https://sos-ch-dk-2.exo.io
export SPHINX_SOS_REGION=ch-dk-2
export SPHINX_SOS_BUCKET=sphinx-sos-test-ci
export SPHINX_SOS_ACCESS_KEY=ci-sos-access-placeholder
export SPHINX_SOS_SECRET_KEY=ci-sos-secret-placeholder

check() {
    local http_port=$1 dicom_port=$2
    shift 2
    docker compose --env-file /dev/null "$@" config --format json |
        jq -e --arg http "$http_port" --arg dicom "$dicom_port" \
            --arg gateway_http "${SPHINX_KARNAK_HTTP_PORT:-28080}" \
            --arg gateway_dicom "${SPHINX_KARNAK_DICOM_PORT:-11119}" \
            --arg mailpit "${SPHINX_MAILPIT_HTTP_PORT:-28025}" '
            all(.services[]; .network_mode != "host") and
            ([.services | to_entries[] | .key as $service | .value.ports[]? |
                [$service, .host_ip, (.published | tostring), .target, .protocol]
            ] | sort) == (([
                ["arc", "127.0.0.1", $dicom, 11112, "tcp"],
                ["arc", "127.0.0.1", $http, 8080, "tcp"]
            ] + (if .services.karnak then [
                ["karnak", "127.0.0.1", $gateway_dicom, 11119, "tcp"],
                ["karnak", "127.0.0.1", $gateway_http, 8080, "tcp"],
                ["mailpit", "127.0.0.1", $mailpit, 8025, "tcp"]
            ] else [] end)) | sort)
        ' >/dev/null
    printf 'Validated loopback ports for %s\n' "$*"
}

check 8080 11112 -f compose.yaml
check 8080 11112 -f compose.yaml -f compose.s3.yaml
check 18080 21112 -f compose.yaml -f compose.recovery.yaml
check 18080 21112 -f compose.yaml -f compose.recovery.yaml -f compose.s3.yaml
check 19080 31112 -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml
check 29080 41112 -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml -f compose.karnak.yaml
check 39080 51112 -f compose.yaml -f compose.sos.yaml
check 39080 51112 -f compose.yaml -f compose.karnak.yaml -f compose.sos.yaml
SPHINX_KARNAK_HTTP_PORT=38080 SPHINX_KARNAK_DICOM_PORT=21119 SPHINX_MAILPIT_HTTP_PORT=38025 \
    check 39080 51112 -f compose.yaml -f compose.karnak.yaml -f compose.sos.yaml

docker compose --env-file /dev/null -f compose.yaml -f compose.sos.yaml config --format json |
    jq -e '
        .services.s3 == null and .services["bucket-init"] == null and
        .services.arc.depends_on["storage-init"].condition == "service_completed_successfully" and
        .services["storage-init"].environment.SPHINX_S3_TLS_VERIFY == "true"
    ' >/dev/null
