# Local Zitadel OIDC + OAuth 2.1 MCP Demo

Run Docling Studio end-to-end against a real local [Zitadel](https://zitadel.com/) identity provider with zero mocks, zero fake tokens, and zero split-horizon `iss` workarounds.

> **Demo only:** `docker-compose.zitadel.yml` uses plaintext HTTP (`tlsMode disabled`), a static masterkey, and seeded demo credentials. Never expose it outside `localhost`.

## Architecture

```mermaid
flowchart LR
    Browser["Browser / CLI / MCP Client"]
    Zitadel["Zitadel (v2.65.0)<br/>http://zitadel.localhost:8085"]
    Postgres[("Postgres 16<br/>zitadel-db")]
    Seed["zitadel-seed<br/>(one-shot Python)"]
    Bootstrap[("Shared Volume<br/>/bootstrap/zitadel.env")]
    Nginx["frontend (nginx)<br/>http://localhost:3080"]
    Backend["document-parser (FastAPI)<br/>AUTH_MODE=oidc<br/>OIDC_ORG_ID_CLAIM / OIDC_ROLES_CLAIM / OIDC_SCOPES<br/>MCP_AUTH_MODE=oidc"]

    Browser -- "1. PKCE S256 login" --> Zitadel
    Browser -- "2. Bearer JWT (/api/* & /mcp)" --> Nginx
    Nginx --> Backend
    Backend -- "3. JWKS & discovery" --> Zitadel
    Zitadel --> Postgres
    Seed -- "Provisions project, roles, PKCE app, Alice & Bob" --> Zitadel
    Seed -- "Writes OIDC_CLIENT_ID, OIDC_AUDIENCE & OIDC_SCOPES" --> Bootstrap
    Bootstrap -. "Sourced on boot" .-> Backend
```

Because `zitadel` publishes `8085:8085` on the host **and** attaches the `zitadel.localhost` network alias on the Compose default network, `http://zitadel.localhost:8085` resolves identically from containers, the host browser, and the host CLI. Core Docling Studio contains zero Zitadel-specific code: all Zitadel claim paths and scopes live strictly in `docker-compose.zitadel.yml` and `scripts/zitadel/seed.py` via the generic `OIDC_ORG_ID_CLAIM`, `OIDC_ROLES_CLAIM`, and `OIDC_SCOPES` environment variables.

Port `8085` is the default. To run the demo beside a stack that already uses it, set `ZITADEL_PORT` (for example `ZITADEL_PORT=9085`) on every `docker compose` command of the overlay: the published port, Zitadel's external port, the issuer URL and the seed script all follow it, and `zitadel.localhost:8085` below becomes `zitadel.localhost:$ZITADEL_PORT`.

## 1-Command Startup

Start the isolated demo stack (using `CONVERSION_MODE=remote` for fast lightweight builds and port `3080` to avoid colliding with default local listeners on `3000`):

```bash
STUDIO_PORT=3080 CONVERSION_MODE=remote \
  docker compose -p docling-zitadel-demo \
    -f docker-compose.yml -f docker-compose.zitadel.yml \
    --profile multi-tenant up -d --build
```

Wait for `zitadel-seed` to finish provisioning and confirm public OIDC discovery:

```bash
curl -fsS http://localhost:3080/api/auth/config | python3 -m json.tool
```

## Demo Credentials

`scripts/zitadel/seed.py` idempotently creates the `Docling Studio` project, the `docling-studio` public PKCE application, and two demo accounts:

| User | Username | Password | Project Roles | Web API (`/api/*`) | MCP (`/mcp`) |
| --- | --- | --- | --- | --- | --- |
| Alice Admin | `alice@docling.localhost` | `DoclingStudio!2026` | `admin`, `editor`, `mcp` | `200 OK` | `200 OK` |
| Bob Viewer | `bob@docling.localhost` | `DoclingStudio!2026` | `viewer` | `200 OK` | `403 insufficient_scope` |

## Live End-to-End Verification

Run the 7-step live verification script (pure Python stdlib, no mocks):

```bash
python3 scripts/zitadel/verify_live_zitadel.py --studio-url http://localhost:3080
```

It verifies:

1. `GET /api/auth/config` advertises `mode: "oidc"`, `issuerUrl: "http://zitadel.localhost:8085"`, and the seeded `clientId`.
2. Unauthenticated `GET /api/documents` returns `401` with `WWW-Authenticate: Bearer`.
3. Unauthenticated `POST /mcp` (`initialize`) returns `401` with an RFC 9728 `resource_metadata` challenge.
4. `GET /.well-known/oauth-protected-resource/mcp` returns `200` with Zitadel in `authorization_servers` and Zitadel scopes in `scopes_supported`.
5. Real Authorization Code + PKCE (`S256`) login against live Zitadel for both `alice@docling.localhost` and `bob@docling.localhost`.
6. `GET /api/auth/me`, `GET /api/documents`, and `docling-studio` CLI authentication with Alice's Zitadel JWT succeed (`200 OK`).
7. `POST /mcp` (`initialize`) rejects Bob (`403 insufficient_scope`) and accepts Alice (`200 OK`).

![Zitadel OIDC Terminal Demo](assets/zitadel-oidc-terminal.svg)

## Live Browser & Terminal Video Recording

Record continuous `1920x1080` `30 fps` H.264 (`yuv420p`) MP4 walkthroughs (`zitadel-browser-live.mp4` and `zitadel-terminal-live.mp4`) directly against the running Zitadel stack using Playwright and `ffmpeg` (output directory stays outside git):

```bash
uv run --with playwright python3 scripts/zitadel/record_live_videos.py \
  --output-dir /tmp/docling-zitadel-demo \
  --studio-url http://localhost:3080
```

Pass `--only browser` or `--only terminal` to capture a single recording. The recorder uses live Authorization Code + PKCE (`S256`) login, Bearer-authenticated PDF.js rendering, Settings MCP OAuth 2.1 snippets, and live CLI/RBAC terminal checks without printing raw JWT signatures or Zitadel PATs.

## Teardown

Stop and remove all containers and demo volumes:

```bash
STUDIO_PORT=3080 CONVERSION_MODE=remote \
  docker compose -p docling-zitadel-demo \
    -f docker-compose.yml -f docker-compose.zitadel.yml \
    --profile multi-tenant down -v --remove-orphans
```
