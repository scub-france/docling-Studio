# Deployment modes

`docker-compose.yml` runs Docling Studio in one of three modes. Pick one; they are exclusive.

| Mode | Command | Who uses it |
|------|---------|-------------|
| **Single user** (default) | `docker compose up` | One person, on their own machine. No login. |
| **Single organisation** | `docker compose --profile single-org up` | A team that signs in with its identity provider, everyone in one organisation. |
| **Multi-tenant** | `docker compose --profile multi-tenant up` | Several organisations on one instance, each user's organisation taken from their token. |

Add `-d --wait` to start in the background and return once everything is healthy, and `--build` after an upgrade. The other compose profiles (`remote`, `ingestion`) combine with any mode: `docker compose --profile multi-tenant --profile remote up`.

## What each mode isolates

| | Single user | Single organisation | Multi-tenant |
|---|---|---|---|
| Sign-in | None: every request runs as `system` in the organisation `default` | OIDC (`AUTH_MODE=oidc`) | OIDC (`AUTH_MODE=oidc`) |
| A user's organisation | `default` | `DEFAULT_ORG_ID` when the token names none | The token's organisation claim; a token without one is refused (`403`) |
| Documents, analyses, edits, trash | One library | Shared within the organisation | Shared within each organisation; another organisation's document answers `404`, exactly like a document that does not exist |
| Sharing, share links, access requests, ownership | One principal: nothing to share with (a share link cannot be redeemed without signing in) | Between members of the organisation | Between members of the same organisation only; another organisation's share link answers `404` |
| API keys | Not needed: every request already runs as `system` | Scoped to the organisation that created them, with their permissions | Scoped to the organisation that created them, with their permissions |
| `/mcp` | Open, like the rest (this machine only by default) | Must be protected: `MCP_AUTH_MODE=oidc`, or `MCP_ENABLED=false` | Must be protected: `MCP_AUTH_MODE=oidc`, or `MCP_ENABLED=false` |

## Settings per mode

The two OIDC profiles read their settings from `.env`; `.env.example` has a section for each. They set `AUTH_MODE=oidc` themselves.

Studio verifies the access token as a JWT against the issuer's keys. A provider whose access tokens are opaque, such as Google, signs people in through a broker that issues JWTs (Keycloak, Authentik, Dex, Zitadel), and `OIDC_ISSUER_URL` names the broker. A single-organisation `.env`:

```bash
OIDC_ISSUER_URL=https://auth.example.com/realms/team   # Keycloak realm, Google as its upstream
OIDC_CLIENT_ID=docling-studio
OIDC_AUDIENCE=docling-studio
DEFAULT_ORG_ID=team
DEFAULT_ORG_ROLES=editor
ADMIN_SUBJECTS=alice@example.com
MCP_ENABLED=false            # or MCP_AUTH_MODE=oidc with MCP_RESOURCE_URL
```

| Variable | Single user | Single organisation | Multi-tenant |
|---|---|---|---|
| `OIDC_ISSUER_URL` | — | required | required |
| `DEFAULT_ORG_ID` | — | required | must be empty |
| `MCP_SINGLE_TENANT_ORG_ID` | — | optional (default `DEFAULT_ORG_ID`) | must be empty |
| `ADMIN_SUBJECTS` | — | required: administrators' token subjects or verified emails | — |
| `DEFAULT_ORG_ROLES` | — | optional: roles of a token without an organisation (not `admin`) | — |
| `OIDC_ROLE_MAP` | — | optional: rename provider roles, e.g. `{"studio-admins": "admin"}` | optional |
| `OIDC_ORG_ID_CLAIM` | — | optional | optional (default `org_id`, `organization`) |
| `OIDC_AUDIENCE` | — | recommended (a warning at start-up without it) | optional |
| `OIDC_CLIENT_ID`, `OIDC_SCOPES`, `OIDC_ROLES_CLAIM` | — | optional | optional |
| `MCP_AUTH_MODE=oidc` + `MCP_RESOURCE_URL`, or `MCP_ENABLED=false` | — | required (`DEFAULT_ORG_ROLES` and `ADMIN_SUBJECTS` do not apply on `/mcp`: its tokens need their own roles, see `MCP_REQUIRED_ROLE`) | required |
| `AUTH_MODE` | `disabled` or unset | unset or `oidc` | unset or `oidc` |

All of them are described in [Configuration](configuration.md#api-authentication).

On `/mcp`, a token without an organisation lands in `MCP_SINGLE_TENANT_ORG_ID`, or in `DEFAULT_ORG_ID` when that is empty. With a provider that issues such claim-less tokens and `MCP_REQUIRED_ROLE` empty, anyone the issuer signs in can read the whole organisation over `/mcp`. In single-org, set `MCP_REQUIRED_ROLE` (for example `mcp`) and `MCP_OIDC_AUDIENCE` or `OIDC_AUDIENCE`; the backend warns at start-up when the fallback is active without a required role. See [MCP authentication](mcp-server.md#authentication).

## Checks before start

Compose profiles cannot change the environment of a service, so each OIDC profile starts a small idle marker service (`studio-mode-single-org`, `studio-mode-multi-tenant`). The backend's entrypoint, `document-parser/docker-entrypoint.sh`, finds the marker, switches to `AUTH_MODE=oidc`, and stops the backend with a message naming what to fix when:

- a setting the mode needs is missing, such as `OIDC_ISSUER_URL`, or `DEFAULT_ORG_ID` and `ADMIN_SUBJECTS` in single-org;
- `AUTH_MODE` says something else, such as `--profile multi-tenant` with `AUTH_MODE=disabled` in `.env`;
- `DEFAULT_ORG_ID` or `MCP_SINGLE_TENANT_ORG_ID` is set in multi-tenant, which would put every token without an organisation in one tenant;
- `/mcp` would stay open beside a protected `/api`;
- both profiles are active.

The message is in the backend's log: `docker compose logs document-parser`.

It also records, beside the database, whether the data was last served with a login. Data once served with a login is not served without one: if a later start forgets the profile, the backend stops instead of opening the data to anyone who reaches Studio. To make an install single-user again on purpose, start it once with `ALLOW_AUTH_DOWNGRADE=true`.

## Switching modes

Stop the stack with the profile it was started with, then start it with the new one:

```bash
docker compose --profile single-org down
docker compose --profile multi-tenant up -d --wait
```

`down` without the profile leaves the marker running, and the backend would keep the old mode.

Data is kept in the `db_data` and `uploads_data` volumes across modes. A document belongs to the organisation that created it: documents made in single-user mode belong to `default`, and stay invisible to the users of another organisation.

## Trying it with a demo identity provider

`docker-compose.zitadel.yml` adds a local [Zitadel](https://zitadel.com/) with seeded users, for the multi-tenant mode. See [the Zitadel demo](demo/zitadel-oidc-demo.md). It is an overlay file rather than a profile, because it rewires the backend.

## Upgrading a single-user install

Nothing changes. `docker compose up` (after `docker compose build`, or with `--build`) starts the same single-user Studio, with the same data. The backend and the web server now have health checks, so `docker compose up -d --wait` returns once Studio answers.
