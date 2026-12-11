#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n scripts/sphinx-demo.sh
bash -n scripts/setup-dicomweb.sh
for script in scripts/sphinx-exoscale.sh infra/exoscale/*.sh; do
    bash -n "$script"
done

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
            --arg mailpit "${SPHINX_MAILPIT_HTTP_PORT:-28025}" \
            --arg viewer "${SPHINX_OHIF_PORT:-3000}" \
            --arg stow "${SPHINX_DICOMWEB_PORT:-8443}" '
            all(.services[]; .network_mode != "host") and
            (if .services.ohif then
                .services.ohif.environment == null and
                .services.ohif.env_file == null and
                .services.ohif.depends_on.arc.condition == "service_healthy" and
                all(.services.ohif.volumes[]; .type == "bind" and .read_only) and
                (.services.ohif.networks | keys) == ["viewer"] and
                ([.services | to_entries[] | select((.value.networks // {}) | has("viewer"))
                    | .key] | sort) == ["arc", "ohif"]
            else true end) and
            (if .services.dicomweb then
                .networks.dicomweb.internal and
                .networks["dicomweb-edge"].driver_opts["com.docker.network.bridge.enable_ip_masquerade"] == "false" and
                .services.dicomweb.depends_on.arc.condition == "service_healthy" and
                .services.dicomweb.env_file == null and
                all(.services.dicomweb.environment | keys[]; test("^(NGINX_ENVSUBST_FILTER|SPHINX_DICOMWEB_.*)$")) and
                all(.services.dicomweb.volumes[]; .type == "bind" and .read_only) and
                ([.services | to_entries[] | select((.value.networks // {}) | has("dicomweb"))
                    | .key] | sort) == ["arc", "dicomweb"] and
                ([.services | to_entries[] | select((.value.networks // {}) | has("dicomweb-edge"))
                    | .key]) == ["dicomweb"] and
                (.services.dicomweb.networks | keys) == ["dicomweb", "dicomweb-edge"]
            else true end) and
            ([.services | to_entries[] | .key as $service | .value.ports[]? |
                [$service, .host_ip, (.published | tostring), .target, .protocol]
            ] | sort) == (([
                ["arc", "127.0.0.1", $dicom, 11112, "tcp"],
                ["arc", "127.0.0.1", $http, 8080, "tcp"]
            ] + (if .services.karnak then [
                ["karnak", "127.0.0.1", $gateway_dicom, 11119, "tcp"],
                ["karnak", "127.0.0.1", $gateway_http, 8080, "tcp"],
                ["mailpit", "127.0.0.1", $mailpit, 8025, "tcp"]
            ] else [] end) + (if .services.ohif then [
                ["ohif", "127.0.0.1", $viewer, 8080, "tcp"]
            ] else [] end) + (if .services.dicomweb then [
                ["dicomweb", "127.0.0.1", $stow, 8443, "tcp"]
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
check 29080 41112 -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml -f compose.karnak.yaml -f compose.ohif.yaml
check 29080 41112 -f compose.yaml -f compose.s3.yaml -f compose.deploy.yaml -f compose.karnak.yaml -f compose.ohif.yaml -f compose.dicomweb.yaml
SPHINX_DICOMWEB_PORT=9443 \
    check 39080 51112 -f compose.yaml -f compose.sos.yaml -f compose.dicomweb.yaml
SPHINX_OHIF_PORT=3301 \
    check 39080 51112 -f compose.yaml -f compose.karnak.yaml -f compose.sos.yaml -f compose.ohif.yaml
SPHINX_OHIF_PORT=3302 \
    check 18080 21112 -f compose.yaml -f compose.recovery.yaml -f compose.ohif.yaml

SPHINX_SOS_BUCKET=osirix-sphinx SPHINX_SOS_CONFIRMED_BUCKET=osirix-sphinx SPHINX_SOS_PREFIX=phase1/ci \
    docker compose --env-file /dev/null -f compose.yaml -f compose.sos.yaml config --format json |
    jq -e '
        .services.s3 == null and .services["bucket-init"] == null and
        .services.arc.depends_on["storage-init"].condition == "service_completed_successfully" and
        (.services["storage-init"].environment |
            .SPHINX_S3_TLS_VERIFY == "true" and
            .SPHINX_S3_BUCKET == "osirix-sphinx" and
            .SPHINX_S3_CONFIRMED_BUCKET == "osirix-sphinx" and
            .SPHINX_S3_PREFIX == "phase1/ci"
        )
    ' >/dev/null

# Render the deployment without reading local credentials or contacting SOS.
SPHINX_PUBLIC_HOSTNAME=sphinx.example.org SPHINX_EDGE_BIND_IP=192.0.2.10 \
    SPHINX_DICOMWEB_SECRETS=/etc/sphinx/certificates \
    SPHINX_SOS_BUCKET=osirix-sphinx SPHINX_SOS_CONFIRMED_BUCKET=osirix-sphinx \
    SPHINX_SOS_PREFIX=phase1/exoscale-integration/ci \
    docker compose --env-file /dev/null -f compose.yaml -f compose.karnak.yaml \
      -f compose.sos.yaml -f compose.ohif.yaml -f compose.dicomweb.yaml -f compose.exoscale.yaml \
      config --format json |
    jq -e '
        (.services | keys) == ["arc", "db", "dicomweb", "karnak", "karnak-cache",
            "karnak-db", "ldap", "mailpit", "ohif", "storage-init"] and
        all(.services[]; .network_mode != "host" and .privileged != true) and
        ([.services | to_entries[] | .key as $service | .value.ports[]? |
            [$service, .host_ip, (.published | tostring), .target, .protocol]
        ] | sort) == [
            ["arc", "127.0.0.1", "39080", 8080, "tcp"],
            ["dicomweb", "192.0.2.10", "443", 8443, "tcp"],
            ["karnak", "127.0.0.1", "28080", 8080, "tcp"],
            ["mailpit", "127.0.0.1", "28025", 8025, "tcp"],
            ["ohif", "127.0.0.1", "3000", 8080, "tcp"]
        ] and
        .services.arc.networks.default.gw_priority == 1 and
        (.services.db.networks | keys) == ["archive-db"] and .networks["archive-db"].internal and
        (.services["karnak-db"].networks | keys) == ["karnak-data"] and .networks["karnak-data"].internal and
        (.services.ldap.networks | keys) == ["directory"] and .networks.directory.internal and
        .services.dicomweb.environment.SPHINX_DICOMWEB_HOST == "sphinx.example.org" and
        .services.arc.depends_on["storage-init"].condition == "service_completed_successfully" and
        (.services["storage-init"].environment |
            .SPHINX_S3_TLS_VERIFY == "true" and .SPHINX_S3_BACKEND == "sos") and
        ([.services[].volumes[]? | select(.source | startswith("/srv/sphinx/"))] |
            # Compose v2 can omit false bind fields from the JSON model.
            length == 7 and all(.[]; .type == "bind" and (.bind.create_host_path // false) == false))
    ' >/dev/null
printf 'Validated Exoscale exposure, internal networks and persistent binds\n'
