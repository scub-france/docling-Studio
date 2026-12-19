#!/bin/sh
set -eu

if [ -r /bootstrap/zitadel.env ]; then
    # shellcheck disable=SC1091
    . /bootstrap/zitadel.env
fi

echo "[zitadel-bootstrap] AUTH_MODE=${AUTH_MODE:-} OIDC_ISSUER_URL=${OIDC_ISSUER_URL:-} OIDC_CLIENT_ID=${OIDC_CLIENT_ID:-} OIDC_AUDIENCE=${OIDC_AUDIENCE:-}"
exec "$@"
