#!/bin/sh
# Configure only a fresh fs1 descriptor, or verify its existing exact settings.
set -eu

fail() { printf '%s\n' "$1" >&2; exit 1; }

backend=${SPHINX_S3_BACKEND:-silo}
bucket=${SPHINX_S3_BUCKET:-sphinx-dicom}
endpoint=${SPHINX_S3_ENDPOINT:-http://s3:9000}
access_mode=${SPHINX_S3_ACCESS_MODE:-path}
prefix=

case "$bucket" in
    ''|*[!a-z0-9-]*|-*|*-) fail "Use a lowercase, DNS-compatible bucket name without dots" ;;
esac
[ "${#bucket}" -ge 3 ] && [ "${#bucket}" -le 63 ] || fail "Invalid bucket name length"

case "$backend" in
    silo)
        [ "$endpoint" = "http://s3:9000" ] && [ "$access_mode" = "path" ] ||
            fail "Local Silo uses the internal HTTP endpoint and path-style access"
        for value in "$SPHINX_S3_ACCESS_KEY" "$SPHINX_S3_SECRET_KEY"; do
            case "$value" in
                ''|*[!a-zA-Z0-9-]*) fail "Use alphanumeric or hyphenated local S3 credentials" ;;
            esac
        done
        ;;
    sos)
        region=${SPHINX_S3_REGION:-}
        case "$region" in
            ''|*[!a-z0-9-]*) fail "Set the SOS zone, for example ch-gva-2" ;;
        esac
        printf '%s\n' "$region" | grep -Eq '^[a-z]{2}-[a-z]{2,3}-[0-9]+$' ||
            fail "Set the SOS zone, for example ch-gva-2"
        [ "$endpoint" = "https://sos-$region.exo.io" ] ||
            fail "Use the official HTTPS SOS endpoint for the selected zone"
        [ "${SPHINX_S3_TLS_VERIFY:-true}" = "true" ] ||
            fail "SOS requires TLS certificate and hostname verification"
        prefix=${SPHINX_S3_PREFIX:-}
        if [ -n "$prefix" ]; then
            case "$prefix" in
                *[!a-z0-9/-]*) fail "Use a short lowercase SOS prefix without leading or trailing slashes" ;;
            esac
            [ "${#prefix}" -le 127 ] && printf '%s\n' "$prefix" | grep -Eq '^[a-z0-9][a-z0-9-]*(/[a-z0-9][a-z0-9-]*)*$' ||
                fail "Use a short lowercase SOS prefix without leading or trailing slashes"
        fi
        case "$bucket" in
            sphinx-sos-test-?*) ;;
            *) [ "$bucket" = "${SPHINX_S3_CONFIRMED_BUCKET:-}" ] && [ -n "$prefix" ] ||
                   fail "Confirm the authorized bucket by exact name and set a dedicated SOS test prefix" ;;
        esac
        for value in "$SPHINX_S3_ACCESS_KEY" "$SPHINX_S3_SECRET_KEY"; do
            case "$value" in
                ''|*[!a-zA-Z0-9+/_=-]*) fail "Use a restricted SOS key and secret in their original format" ;;
            esac
        done
        ;;
    *) fail "Unknown S3 backend" ;;
esac

case "$access_mode" in
    path) virtual_host=false ;;
    virtual) virtual_host=true ;;
    *) fail "S3 access mode must be path or virtual" ;;
esac

ldap_url=${LDAP_URL:-ldap://127.0.0.1:389}
bind_dn=cn=admin,dc=dcm4che,dc=org
dn="dcmStorageID=fs1,dicomDeviceName=dcm4chee-arc,cn=Devices,cn=DICOM Configuration,dc=dcm4che,dc=org"
uri="jclouds:s3:$endpoint"
path_format="${prefix:+$prefix/}{now,date,yyyy/MM/dd}/{0020000D,hash}/{0020000E,hash}/{00080018,hash}"
storage_path_format=
[ -z "$prefix" ] || storage_path_format="$path_format"
properties=$(cat <<LDIF
dcmProperty: identity=$SPHINX_S3_ACCESS_KEY
dcmProperty: credential=$SPHINX_S3_SECRET_KEY
dcmProperty: container=$bucket
dcmProperty: containerExists=true
dcmProperty: jclouds.s3.virtual-host-buckets=$virtual_host
dcmProperty: jclouds.strip-expect-header=true
dcmProperty: pathFormat=$path_format
LDIF
)
if [ "$backend" = "sos" ]; then
    # The generic jclouds provider supports SigV2 as documented by Exoscale.
    # Its S3 API metadata relaxes hostname checks by default, so override both.
    properties="$properties
dcmProperty: jclouds.s3.signer-version=2
dcmProperty: jclouds.relax-hostname=false
dcmProperty: jclouds.trust-all-certs=false"
fi

change_descriptor() { ldapmodify -x -H "$ldap_url" -D "$bind_dn" -w "$LDAP_ROOTPASS"; }

current=$(ldapsearch -LLL -o ldif-wrap=no -x -H "$ldap_url" -D "$bind_dn" \
    -w "$LDAP_ROOTPASS" -b "$dn" -s base dcmURI dcmProperty dcmStoragePathFormat)
current_uri=$(printf '%s\n' "$current" | sed -n 's/^dcmURI: //p')
current_properties=$(printf '%s\n' "$current" | sed -n '/^dcmProperty::\{0,1\} /p' | LC_ALL=C sort)
current_format=$(printf '%s\n' "$current" | sed -n 's/^dcmStoragePathFormat: //p')
if [ "$current_uri" = "$uri" ]; then
    [ "$current_properties" = "$(printf '%s\n' "$properties" | LC_ALL=C sort)" ] ||
        fail "Existing S3 settings differ. Use a fresh project or a deliberate migration procedure."
    [ "$current_format" != "$storage_path_format" ] || exit 0
    [ -z "$current_format" ] && [ -n "$storage_path_format" ] ||
        fail "Existing S3 path format differs. Use a fresh project or a deliberate migration procedure."
    # Upgrade matching test descriptors that set only the legacy property.
    # Existing catalogue locations retain their stored keys.
    change_descriptor <<LDIF
dn: $dn
changetype: modify
add: dcmStoragePathFormat
dcmStoragePathFormat: $storage_path_format
LDIF
    exit 0
fi
[ "$current_uri" = "file:///storage/fs1/" ] && [ -z "$current_properties" ] && [ -z "$current_format" ] ||
    fail "Unexpected fs1 storage descriptor. Refusing to repoint it."

{
    cat <<LDIF
dn: $dn
changetype: modify
replace: dcmURI
dcmURI: $uri
-
replace: dcmProperty
$properties
LDIF
    if [ -n "$storage_path_format" ]; then
        printf '%s\n' '-' 'replace: dcmStoragePathFormat' "dcmStoragePathFormat: $storage_path_format"
    fi
} | change_descriptor
