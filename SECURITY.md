# Security policy

## Supported versions

Only the latest minor version gets security fixes.

| Version | Supported |
|---------|-----------|
| 0.7.x | Yes |
| < 0.7 | No |

## Report a vulnerability

Do not open a public issue.

Report it privately on GitHub: **Security** tab, then **Report a vulnerability** ([direct link](https://github.com/scub-france/Docling-Studio/security/advisories/new)).

Please include:

- what the problem is and how to reproduce it,
- the part affected (`document-parser/`, `frontend/`, the Docker images…),
- what an attacker could do with it,
- a fix idea, if you have one.

## What happens next

| Step | Within |
|------|--------|
| We confirm we received it | 48 hours |
| We assess the severity | 7 days |
| We fix it | 14 days if critical, 30 days otherwise |
| We publish the fix and a GitHub Security Advisory | When the fix is released |

The fix is prepared in the private fork attached to the advisory, so nothing is public before the release. We credit you in the advisory, unless you prefer not.

## For contributors

- Never commit secrets, keys or passwords.
- Validate user input at the API boundary.
- Keep dependencies up to date: in `document-parser/`, `uv pip install pip-audit` then `uv run pip-audit`; in `frontend/`, `npm audit`.

## Settings, API keys and outbound requests

**Settings** decides who writes Ask's answers and where Ask sends what it reads: a local model through Ollama or Tetra, or a hosted provider (Claude, OpenAI, Mistral, Gemini, OpenRouter, Groq, DeepSeek, or any OpenAI-compatible address) with an API key billed per use (#464, #468, #470). It also sets the address of each local runtime and of the OpenAI-compatible provider, which the server then calls, and the MCP server.

- **The admin token (#466).** With `ADMIN_TOKEN` set, every change to Settings and every **Test** button needs that token in the `X-Admin-Token` header; without it the API answers `401` and Settings shows the values read-only. The stores need it too: creating, changing and deleting a store, removing a document from it, and **Test connection**, which makes the server connect to the address a store names. Reading the stores stays open. The token is compared in constant time, never logged and never returned. Without `ADMIN_TOKEN`, whoever reaches Studio can change Settings: the compose files therefore publish the port on `127.0.0.1` by default, and the backend warns at start-up when `API_ALLOWED_HOSTS` lets other names in without a token.
- **API keys.** A key entered in Settings is stored sealed (Fernet, with `STORE_SECRET_KEY`, or else a key file created beside the database with mode `0600`). It is never sent back to the browser nor logged; the API only says whether one is saved. Back up the key file with the database, or the saved keys cannot be read.
- **What leaves the machine.** With a hosted model, the sections Ask read for a question, the outline of the document and the conversation are sent to that provider. The interface says so where the key is entered and under the question field.
- On a HuggingFace deployment (`DEPLOYMENT_MODE=huggingface`), writing the settings or the stores, and testing, are refused with `403`.
- A Neo4j store without a password of its own gets the server's `NEO4J_PASSWORD` only when it points at `NEO4J_URI`, never for another address.
- Before connecting, **Test connection** resolves the Ollama host and refuses link-local addresses (including the cloud metadata endpoint `169.254.169.254` and `fe80::/10`), multicast, reserved and unspecified addresses. A refused target gets no traffic at all. **Save** does not run that check: it only requires an http(s) URL. Loopback and private LAN addresses are allowed on purpose: that is where Ollama usually runs.

By default, the rest of the app runs without login (`AUTH_MODE=disabled`): whoever reaches it can read, change and delete documents, and use Ask. A self-hosted instance open to untrusted networks must either enable OIDC authentication (`AUTH_MODE=oidc`, plus `MCP_ENABLED=false` or an authenticating proxy for `/mcp`) or sit behind an authenticating reverse proxy.

## API authentication (`AUTH_MODE=oidc`)

Setting `AUTH_MODE=oidc` (with `OIDC_ISSUER_URL`) requires a verified `Authorization: Bearer` JWT on every `/api/*` route except `GET /api/health` and `GET /api/auth/config` (`AUTH_MODE=fake-oidc` is for local development and CI only and mounts a dev identity provider at `/api/fake-oidc/*`). PDF byte-range streams, fallback page previews and file exports send the Bearer header rather than putting tokens in URLs.

Know the boundaries of `AUTH_MODE=oidc` today:

- **`/mcp` is not covered by `AUTH_MODE`**: `AUTH_MODE` only covers `/api/*`. Keep `MCP_ENABLED=false` (or keep `/mcp` behind an authenticating proxy / loopback only) so `/mcp` is not left open next to an authenticated API.
- **Access control, not multi-tenant data isolation**: documents, analyses, analysis edits, versions, chunks, stores and runtime settings have no per-organization isolation yet (`margate-w7n`). Every authenticated user on an instance shares the same document corpus, so `AUTH_MODE=oidc` is safe for single-tenant or trusted-team deployments, not untrusted multi-tenant hosting.

## DNS rebinding on a local install

With `AUTH_MODE=disabled` (no login), an instance on your own machine relies on the browser keeping other sites away from it. DNS rebinding gets around that: a page you visit points its own domain name at `127.0.0.1` and then calls the API as if it were same-origin. The only trace left is the `Host` header, which still carries the attacker's domain.

- `/mcp` checks `Host` against `MCP_ALLOWED_HOSTS`, on by default.
- `/api` checks it against `API_ALLOWED_HOSTS`, on by default with the loopback names only. An install reached by a LAN name, an IP address or a domain lists that name; `*` turns the check off, the default on a Hugging Face Space. See [Host check on the API](docs/configuration.md#host-check-on-the-api).
- Neither check is access control: a client that is not a browser sets any `Host` it likes.
