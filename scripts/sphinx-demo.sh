#!/usr/bin/env bash
# Operate the existing isolated synthetic demonstration projects.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

usage() {
    cat <<'HELP'
Usage: bash scripts/sphinx-demo.sh {local|exoscale} COMMAND [ARGUMENT]
  up | status | down    Start, check or stop the selected stack (preserves data).
  pull                  Pre-fetch the pinned images before an offline demo.
  seed                  Prepare reusable CT, MR, reference and issue studies.
  ingest [mr|ct|reference|issue]
                        Create a fresh study through Karnak (default: MR).
  validate [RUN]        Wait for and verify the native Mailpit report.
  verify [RUN]          Verify catalogue coverage and independently read objects.
  restore [RUN]         Restore to an independent C-STORE receiver and verify.
  links [RUN]           Show the meeting links and, optionally, a study link.

For validate, verify and restore, RUN defaults to the last successful fresh
ingestion in this storage mode.
Use SPHINX_SOS_ENV for the private SOS configuration file, if needed.
HELP
}

case "${1:-}" in
    -h|--help|'') usage; exit 0 ;;
    local|exoscale) mode=$1 ;;
    *) usage >&2; exit 2 ;;
esac
action=${2:-}
case "$action" in
    up|status|down|pull|seed) [[ $# == 2 ]] || { usage >&2; exit 2; } ;;
    ingest|validate|verify|restore|links) [[ $# -le 3 ]] || { usage >&2; exit 2; } ;;
    *) usage >&2; exit 2 ;;
esac
shift 2

export SPHINX_DEMO_MODE=$mode
python=${SPHINX_PYTHON:-.venv/bin/python}
workflow() { "$python" -u scripts/demo-workflow.py "$@"; }

layers=(-f compose.yaml)
services=(arc db ldap karnak karnak-db karnak-cache mailpit ohif)
if [[ "$mode" == local ]]; then
    project=sphinx-karnak-demo
    export SPHINX_S3_BACKEND=silo SPHINX_HTTP_PORT=29080 SPHINX_DICOM_PORT=41112
    export SPHINX_KARNAK_HTTP_PORT=28080 SPHINX_KARNAK_DICOM_PORT=11119
    export SPHINX_MAILPIT_HTTP_PORT=28025 SPHINX_OHIF_PORT=3000
    layers+=(-f compose.s3.yaml -f compose.deploy.yaml -f compose.karnak.yaml)
    services+=(s3)
else
    project=sphinx-sos-test
    export SPHINX_S3_BACKEND=sos SPHINX_HTTP_PORT=39080 SPHINX_DICOM_PORT=51112
    export SPHINX_KARNAK_HTTP_PORT=38080 SPHINX_KARNAK_DICOM_PORT=21119
    export SPHINX_MAILPIT_HTTP_PORT=38025 SPHINX_OHIF_PORT=3301
    layers+=(-f compose.karnak.yaml -f compose.sos.yaml)
fi

if [[ "$action" == links ]]; then
    workflow links "$@"
    exit
fi
if [[ "$mode" == exoscale ]]; then
    sos_env=${SPHINX_SOS_ENV:-"$HOME/.config/sphinx/sos.env"}
    if [[ ! -r "$sos_env" ]]; then
        printf 'Set SPHINX_SOS_ENV to the private SOS configuration file.\n' >&2
        exit 1
    fi
    set +x
    set -a
    # Use the same trusted private shell environment as the SOS runbook.
    source "$sos_env"
    set +a
    if [[ "${SPHINX_SOS_BUCKET:-}" != osirix-sphinx ]]; then
        printf 'Set SPHINX_SOS_BUCKET=osirix-sphinx for the meeting demo.\n' >&2
        exit 1
    fi
    if [[ "${SPHINX_SOS_CONFIRMED_BUCKET:-}" != "$SPHINX_SOS_BUCKET" || -z "${SPHINX_SOS_PREFIX:-}" ]]; then
        printf 'Set SPHINX_SOS_CONFIRMED_BUCKET=osirix-sphinx and SPHINX_SOS_PREFIX to the authorized test prefix.\n' >&2
        exit 1
    fi
    # Keep the meeting port mapping independent of ambient shell settings.
    export SPHINX_S3_BACKEND=sos SPHINX_HTTP_PORT=39080 SPHINX_DICOM_PORT=51112
    export SPHINX_KARNAK_HTTP_PORT=38080 SPHINX_KARNAK_DICOM_PORT=21119
    export SPHINX_MAILPIT_HTTP_PORT=38025 SPHINX_OHIF_PORT=3301
fi

compose() {
    docker compose -p "$project" --env-file .env --env-file .env.karnak \
        "${layers[@]}" -f compose.ohif.yaml "$@"
}

status() {
    workflow links
    compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
    local service healthy
    for service in "${services[@]}"; do
        healthy=$(compose ps --status running --format '{{.Health}}' "$service")
        if [[ "$healthy" != healthy ]]; then
            printf 'Service %s is %s.\n' "$service" "${healthy:-stopped or without a health check}" >&2
            return 1
        fi
    done
    "$python" scripts/karnak-demo.py ready
    workflow route
    if [[ "$mode" == local ]]; then
        compose exec -T s3 sh -ec '
            export MC_HOST_sphinx="http://$MINIO_ROOT_USER:$MINIO_ROOT_PASSWORD@127.0.0.1:9000"
            mc ls "sphinx/$SPHINX_S3_BUCKET" >/dev/null
        '
        printf 'Silo: authenticated demo bucket listing passed\n'
    else
        workflow storage
    fi
    workflow readiness
}

case "$action" in
    up)
        compose config --quiet
        compose up -d --wait --wait-timeout 240 --pull never
        set +x
        set -a
        source .env.karnak
        set +a
        setup=$("$python" scripts/configure-karnak.py --password-env)
        printf '%s\n' "$setup"
        if [[ "$setup" == *"Karnak routes created"* ]] || ! workflow route; then
            compose restart karnak
            compose up -d --wait --wait-timeout 120 --pull never karnak
        fi
        status
        ;;
    status) status ;;
    down) compose stop ;;
    pull) compose pull ;;
    *) workflow "$action" "$@" ;;
esac
