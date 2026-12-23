#!/bin/sh
# =============================================================================
# Deployment-mode guard for docker-compose.yml (docs/deployment.md).
#
# `docker compose --profile single-org|multi-tenant up` starts a small marker
# service (`studio-mode-single-org` / `studio-mode-multi-tenant`). Profiles
# cannot change another service's environment, so this script finds the
# marker by its name on the Compose network, sets AUTH_MODE=oidc, and refuses
# to start when the configuration would be insecure or ambiguous. Without a
# marker, nothing is changed: AUTH_MODE and the rest come from the
# environment, as before (single-user when AUTH_MODE is unset).
#
# It also remembers, beside the database, whether the data was last served
# with a login, and refuses to serve it without one unless told so
# (ALLOW_AUTH_DOWNGRADE=true): a profile forgotten on the command line must
# not open an authenticated install to anonymous use.
# =============================================================================
set -eu

log() { echo "[deployment-mode] $*" >&2; }
fail() {
    log "ERROR: $*"
    log "See docs/deployment.md."
    exit 78
}

marker_present() { getent hosts "studio-mode-$1" >/dev/null 2>&1; }

mode=""
for candidate in single-org multi-tenant; do
    if marker_present "$candidate"; then
        if [ -n "$mode" ]; then
            fail "the profiles '$mode' and '$candidate' are both active. They are mutually exclusive: start one of them, after 'docker compose --profile $mode --profile $candidate down'."
        fi
        mode="$candidate"
    fi
done

case "$mode" in
    "")
        log "no deployment profile: AUTH_MODE=${AUTH_MODE:-disabled} from the environment."
        ;;
    single-org | multi-tenant)
        case "${AUTH_MODE:-oidc}" in
            oidc) ;;
            *) fail "the '$mode' profile signs users in with OIDC, but AUTH_MODE=$AUTH_MODE is set. Remove AUTH_MODE from .env, or set it to oidc." ;;
        esac
        AUTH_MODE=oidc
        export AUTH_MODE
        [ -n "${OIDC_ISSUER_URL:-}" ] ||
            fail "the '$mode' profile needs OIDC_ISSUER_URL (your identity provider's issuer URL) in .env."
        if [ "$mode" = single-org ]; then
            [ -n "${DEFAULT_ORG_ID:-}" ] ||
                fail "the 'single-org' profile needs DEFAULT_ORG_ID in .env: the organisation every user belongs to when their token names none."
            [ -n "${ADMIN_SUBJECTS:-}" ] ||
                fail "the 'single-org' profile needs ADMIN_SUBJECTS in .env: the token subjects or verified emails of the organisation's administrators, comma-separated."
        else
            [ -z "${DEFAULT_ORG_ID:-}" ] ||
                fail "the 'multi-tenant' profile takes each user's organisation from the token; DEFAULT_ORG_ID would put every token without one in a single organisation. Unset it, or use the 'single-org' profile."
            [ -z "${MCP_SINGLE_TENANT_ORG_ID:-}" ] ||
                fail "the 'multi-tenant' profile takes each user's organisation from the token; MCP_SINGLE_TENANT_ORG_ID would put every /mcp token without one in a single organisation. Unset it, or use the 'single-org' profile."
        fi
        if [ "${MCP_ENABLED:-true}" != "false" ] && [ "${MCP_AUTH_MODE:-none}" != "oidc" ]; then
            fail "the '$mode' profile protects /api with a login, but /mcp would stay open (MCP_AUTH_MODE=${MCP_AUTH_MODE:-none}). Set MCP_AUTH_MODE=oidc and MCP_RESOURCE_URL, or MCP_ENABLED=false."
        fi
        log "profile '$mode': AUTH_MODE=oidc, issuer ${OIDC_ISSUER_URL}${DEFAULT_ORG_ID:+, default organisation $DEFAULT_ORG_ID}."
        ;;
esac

# Never serve data that had a login without one, unless told to.
data_dir=$(dirname "${DB_PATH:-/app/data/docling_studio.db}")
record="$data_dir/.auth-mode"
current="${AUTH_MODE:-disabled}"
previous=""
[ -r "$record" ] && previous=$(cat "$record")
if [ "$current" = disabled ] && [ -n "$previous" ] && [ "$previous" != disabled ] &&
    [ "${ALLOW_AUTH_DOWNGRADE:-false}" != "true" ]; then
    fail "this data was last served with AUTH_MODE=$previous; starting without a login would open it to anyone who reaches Studio. Start with the profile you used (--profile single-org or --profile multi-tenant), or set ALLOW_AUTH_DOWNGRADE=true to make it a single-user install on purpose."
fi
if [ -d "$data_dir" ] && [ -w "$data_dir" ]; then
    printf '%s\n' "$current" >"$record"
fi

exec "$@"
