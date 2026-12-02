# Design: OpenFeature Precondition Flag DAG, OIDC Auth & Multi-Tenant Isolation

- **Epic:** `margate-7tg` / `margate-sio`
- **Status:** Implemented
- **Impacted layers:**
  - **Backend:** `domain/identity.py` · `domain/feature_flags.py` · `domain/ports.py` · `infra/auth/` · `infra/feature_flags/` · `services/feature_flag_service.py` · `services/document_service.py` · `services/analysis_service.py` · `services/graph_service.py` · `persistence/` · `api/auth.py` · `api/flags.py` · `api/deps.py` · `api/documents.py` · `api/analyses.py` · `api/document_chunks.py` · `api/ingestion.py` · `api/stores.py` · `api/graph.py` · `api/reasoning.py` · `api/config.py` · `bootstrap/`
  - **Frontend:** `shared/auth/` · `features/auth/` · `features/feature-flags/` · `app/router/`
- **Audit dimensions touched:** Hexagonal Architecture · Security (Multi-Tenant Isolation) · Clean Code · Tests · Documentation

---

## 1. Overview & Goals

Docling Studio is evolving from single-tenant, boot-time environment booleans on `/api/health` to:

1. **Multi-tenant OIDC authentication** supporting three operator-selectable modes (`disabled`, `fake-oidc`, `oidc`) and standard or Zitadel JWT claim presets (`standard`, `zitadel`).
2. **Tenant-isolated persistence & execution**, scoping documents, analyses, chunks, stores, and runtime settings by `Principal.org_id` (defaulting to `org_id="default", user_id="system"` when `AUTH_MODE=disabled`).
3. **OpenFeature + OFREP v1 flag & quota evaluation** backed by a declarative 24-flag catalog (`FLAG_CATALOG`: 17 boolean switches, 6 `int` quotas/budgets, and 1 `str` conversion default) with an acyclic precondition DAG (`validate_flag_catalog`), live runtime capability gating (`reasoning_runner`, `ingestion`, `graph`), and server-side route guards + per-tenant upload/conversion enforcement.

All third-party protocol libraries (`pyjwt`, `openfeature-sdk`) are strictly confined to `infra/` behind domain ports (`TokenVerifier`, `RawFlagEvaluator`), enforced by AST checks in `tests/test_architecture.py`.

---

## 2. Hexagonal Domain Model

### 2.1 Domain Identity (`document-parser/domain/identity.py`)

Pure Python stdlib value objects and errors:

| Symbol | Kind | Purpose |
|---|---|---|
| `AuthMode` | `Literal["disabled", "fake-oidc", "oidc"]` | Deployment authentication mode. |
| `ClaimPreset` | `Literal["standard", "zitadel"]` | JWT claim extraction preset for org and role claims. |
| `AuthenticationError` | `Exception` (`http_status = 401`) | Missing, expired, malformed, or signature-invalid bearer token. |
| `MissingOrganizationError` | `AuthenticationError` (`http_status = 403`) | Valid token lacking an organization/tenant claim. |
| `Principal` | `@dataclass(frozen=True)` | Immutable caller identity (`user_id`, `org_id`, `roles`, `email`, `display_name`, `issuer`). |

- `Principal.subject_key` returns `f"{issuer}|{user_id}"` when `issuer` is present, else `user_id`.
- `Principal.system_default(org_id="default", user_id="system")` supplies the zero-config identity when `AUTH_MODE=disabled`.

### 2.2 Feature Flags & Precondition DAG (`document-parser/domain/feature_flags.py`)

| Symbol | Kind | Purpose |
|---|---|---|
| `FlagValue` | `bool \| str \| int \| float` | Supported scalar OpenFeature values. |
| `FlagEvaluationContext` | `@dataclass(frozen=True)` | Tenant-keyed evaluation context (`targeting_key="org:<org_id>"`, `org_id`, `user_id`, sorted `roles`, `deployment_mode`, `attributes`). |
| `FlagPrecondition` | `@dataclass(frozen=True)` | Prerequisite (`flag: str`, `equals: FlagValue = True`). |
| `FlagSpec` | `@dataclass(frozen=True)` | Flag metadata (`key`, `default`, `description`, `preconditions`, `required_capability`, `legacy_env_var`). |
| `FlagResolution` | `@dataclass(frozen=True)` | Resolved value + provenance (`key`, `value`, `reason`, `variant`, `blocked_by`, `error_code`, `metadata`). |
| `validate_flag_catalog(specs)` | `(Mapping[str, FlagSpec]) -> tuple[str, ...]` | Verifies key consistency, parent existence, exact `type(a) is type(b)` compatibility, and acyclicity; returns topological order (ancestors before descendants). |

### 2.3 Canonical 24-Flag Catalog & Precondition DAG

```mermaid
flowchart TD
    studio["studio.mode (default: false)"]
    rag["rag.pipeline (default: true)"]
    inspect["rag.inspect (default: true)"]
    linked["rag.linked (default: true)"]
    editor["analysis.editor (default: true)"]
    chunking["chunking.enabled (default: true)"]
    ingestion["ingestion.enabled (default: true, capability: ingestion)"]
    graph["graph.view (default: true, capability: graph)"]
    ask["ask.surface (default: false)"]
    reasoning["ask.reasoning (default: true, capability: reasoning_runner)"]
    mcp["mcp.server (default: true)"]
    apps["mcp.apps (default: true)"]
    citation["mcp.citation_card (default: false)"]

    rag -->|"== true"| inspect
    rag -->|"== true"| linked
    rag -->|"== true"| chunking
    rag -->|"== true"| graph
    inspect -->|"== true"| editor
    chunking -->|"== true"| ingestion
    ask -->|"== true"| reasoning
    mcp -->|"== true"| apps
    apps -->|"== true"| citation
```

| Key | Type & Default | Preconditions | Required Capability | Legacy Env Var |
|---|---|---|---|---|
| `studio.mode` | `bool` (`false`) | — | — | `STUDIO_MODE_ENABLED` |
| `rag.pipeline` | `bool` (`true`) | — | — | `RAG_PIPELINE_ENABLED` |
| `rag.inspect` | `bool` (`true`) | `rag.pipeline == true` | — | `INSPECT_MODE_ENABLED` |
| `rag.linked` | `bool` (`true`) | `rag.pipeline == true` | — | `LINKED_MODE_ENABLED` |
| `analysis.editor` | `bool` (`true`) | `rag.inspect == true` | — | `ANALYSIS_EDITOR_ENABLED` |
| `ask.surface` | `bool` (`false`) | — | — | `ASK_MODE` |
| `ask.reasoning` | `bool` (`true`) | `ask.surface == true` | `reasoning_runner` | — |
| `mcp.server` | `bool` (`true`) | — | — | `MCP_ENABLED` |
| `mcp.apps` | `bool` (`true`) | `mcp.server == true` | — | `MCP_APPS_ENABLED` |
| `mcp.citation_card` | `bool` (`false`) | `mcp.apps == true` | — | `MCP_CITATION_CARD` |
| `chunking.enabled` | `bool` (`true`) | `rag.pipeline == true` | — | `CHUNKING_ENABLED` |
| `ingestion.enabled` | `bool` (`true`) | `chunking.enabled == true` | `ingestion` | `INGESTION_ENABLED` |
| `graph.view` | `bool` (`true`) | `rag.pipeline == true` | `graph` | `GRAPH_VIEW_ENABLED` |
| `analyses.json_import` | `bool` (`true`) | — | — | `ANALYSIS_IMPORT_ENABLED` |
| `documents.paste_image` | `bool` (`true`) | — | — | `PASTE_IMAGE_ENABLED` |
| `admin.config_write` | `bool` (`true`; `false` on `huggingface`) | — | — | `ADMIN_CONFIG_WRITE_ENABLED` |
| `ui.disclaimer_banner` | `bool` (`false`; `true` on `huggingface`) | — | — | `DISCLAIMER_BANNER_ENABLED` |
| `limits.max_file_size_mb` | `int` (`50`) | — | — | `MAX_FILE_SIZE_MB` |
| `limits.max_page_count` | `int` (`0`) | — | — | `MAX_PAGE_COUNT` |
| `limits.max_paste_image_mb` | `int` (`10`) | — | — | `MAX_PASTE_IMAGE_SIZE_MB` |
| `limits.rate_limit_rpm` | `int` (`100`) | — | — | `RATE_LIMIT_RPM` |
| `conversion.default_table_mode` | `str` (`"accurate"`) | — | — | `DEFAULT_TABLE_MODE` |
| `conversion.batch_page_size` | `int` (`0`) | — | — | `BATCH_PAGE_SIZE` |
| `ask.max_iterations` | `int` (`5`) | — | — | `REASONING_MAX_ITERATIONS` |

**Evaluation semantics (topological pass):**
1. Flags are evaluated in the ancestor-first order returned by `validate_flag_catalog(FLAG_CATALOG)`.
2. Before calling `RawFlagEvaluator.evaluate(spec, ctx)`, each `pre` in `spec.preconditions` is checked against the already-resolved ancestor value (`type(actual) is type(pre.equals) and actual == pre.equals`). If any precondition is unmet, the flag short-circuits to its disabled fallback (`False` for booleans, else `spec.default`) with `reason="PRECONDITION_FAILED"` and `blocked_by=pre.flag` (mirrored in `metadata={"blockedBy": pre.flag}`).
3. If `spec.required_capability` is set (`reasoning_runner`, `ingestion`, or `graph`) and the live `AppStateBuilder._probe_capabilities()` reports it unavailable, an otherwise-enabled flag resolves to its fallback with `reason="CAPABILITY_UNAVAILABLE"` and `blocked_by=spec.required_capability`.
4. Otherwise, `RawFlagEvaluator.evaluate(spec, ctx)` delegates to `EnvAndRuleProvider` (seeded from all 24 `Settings`-derived bootstrap defaults via `env_defaults_from_settings(settings)` plus JSON targeting/rollout rules).

### 2.4 Hexagonal Ports (`document-parser/domain/ports.py`)

```python
@runtime_checkable
class TokenVerifier(Protocol):
    async def verify_token(self, token: str | None) -> Principal: ...

@runtime_checkable
class RawFlagEvaluator(Protocol):
    def evaluate(self, spec: FlagSpec, ctx: FlagEvaluationContext) -> FlagResolution: ...
```

---

## 3. HTTP Wire Contracts

All JSON payloads under `/api/auth/*` follow Docling Studio's camelCase DTO convention (`api.schemas._CamelModel`). Standard OIDC discovery/token endpoints under `/api/fake-oidc/*` follow RFC 8414 / OIDC Core snake_case keys so `oidc-client-ts` interoperates without custom adapters. OFREP endpoints under `/api/ofrep/v1/*` follow the OpenFeature Remote Evaluation Protocol v1 specification consumed by `@openfeature/ofrep-web-provider`.

### 3.1 `GET /api/auth/config` (Public — No Bearer Required)

Bootstraps the SPA before router guards or OpenFeature initialization run.

**Response `200 OK` (`AuthConfigResponse`):**

```json
{
  "mode": "fake-oidc",
  "issuerUrl": "http://localhost:8000/api/fake-oidc",
  "clientId": "docling-studio-web",
  "scopes": ["openid", "profile", "email"],
  "personas": [
    {
      "id": "alice-acme",
      "email": "alice@acme.example",
      "displayName": "Alice Martin",
      "orgId": "org-acme",
      "orgName": "Acme Corp",
      "roles": ["admin"]
    },
    {
      "id": "bob-globex",
      "email": "bob@globex.example",
      "displayName": "Bob Dupont",
      "orgId": "org-globex",
      "orgName": "Globex SAS",
      "roles": ["member"]
    }
  ]
}
```

- When `mode == "disabled"`: `issuerUrl` and `clientId` are `null`, `scopes` is `[]`, and `personas` is omitted/`[]`.
- When `mode == "oidc"`: `issuerUrl`, `clientId`, and `scopes` reflect operator OIDC configuration; `personas` is omitted/`[]`.
- When `mode == "fake-oidc"`: `issuerUrl` points to `/api/fake-oidc`, `personas` lists built-in multi-tenant test personas for the dev login picker and E2E suites.

### 3.2 `GET /api/auth/me` (Authenticated)

Resolves the current `Principal` via `Authorization: Bearer <token>` (or returns `Principal.system_default()` when `AUTH_MODE=disabled`).

**Response `200 OK` (`PrincipalView`):**

```json
{
  "userId": "alice-acme",
  "orgId": "org-acme",
  "roles": ["admin"],
  "email": "alice@acme.example",
  "displayName": "Alice Martin",
  "issuer": "http://localhost:8000/api/fake-oidc"
}
```

**Error Responses:**
- `401 Unauthorized` (`WWW-Authenticate: Bearer`) when `AuthenticationError` is raised (missing, expired, or invalid JWT in `fake-oidc` / `oidc` modes).
- `403 Forbidden` when `MissingOrganizationError` is raised (valid JWT without an organization claim under the active `ClaimPreset`).

### 3.3 Fake OIDC Provider (`/api/fake-oidc/*`)

Mounted **only** when `AUTH_MODE=fake-oidc` (returns `404` in `disabled` and `oidc` modes). Uses an ephemeral in-memory RS256 keypair generated at process boot so real `pyjwt` JWKS verification and `oidc-client-ts` Authorization Code + PKCE (`S256`) exercise the exact production code paths locally and in CI.

| Method & Path | Purpose & Wire Summary |
|---|---|
| `GET /api/fake-oidc/.well-known/openid-configuration` | OIDC Discovery document advertising `issuer`, `authorization_endpoint`, `token_endpoint`, `userinfo_endpoint`, `jwks_uri`, `end_session_endpoint`, `response_types_supported: ["code"]`, `grant_types_supported: ["authorization_code", "refresh_token"]`, `code_challenge_methods_supported: ["S256"]`, `id_token_signing_alg_values_supported: ["RS256"]`. |
| `GET /api/fake-oidc/jwks` | Standard JWK Set (`{"keys": [{"kty": "RSA", "kid": "...", "use": "sig", "alg": "RS256", "n": "...", "e": "..."}]}`). |
| `GET /api/fake-oidc/authorize` | Accepts `response_type=code`, `client_id`, `redirect_uri`, `scope`, `state`, `code_challenge`, `code_challenge_method=S256`, and optional `persona` / `login_hint`. Renders a minimal HTML persona selector when no persona is specified, or immediately redirects `302` to `redirect_uri?code=<auth_code>&state=<state>`. |
| `POST /api/fake-oidc/token` | Accepts `application/x-www-form-urlencoded` (`grant_type=authorization_code`, `code`, `redirect_uri`, `client_id`, `code_verifier`). Verifies PKCE S256 challenge and returns `{"access_token", "id_token", "token_type": "Bearer", "expires_in": 3600}`. Also supports direct dev/E2E persona token minting when `grant_type=urn:docling-studio:params:oauth:grant-type:persona` (or `POST /api/fake-oidc/dev-token` with `{"personaId": "..."}`). |
| `GET /api/fake-oidc/userinfo` | Validates the bearer token and returns standard OIDC + org/role claims (`sub`, `email`, `name`, `org_id`, `roles`). |
| `GET /api/fake-oidc/logout` | Accepts optional `post_logout_redirect_uri` and `state`; redirects `302` back to the SPA. |

**Claim Presets Supported by `TokenVerifier`:**
- `standard`: reads `org_id` (fallback `organization_id` / `tenant_id`) and `roles` (`list[str]`).
- `zitadel`: reads `urn:zitadel:iam:user:resourceowner:id` for `org_id` and keys of `urn:zitadel:iam:org:project:roles` (`dict[str, dict]`) for `roles`.

### 3.4 OpenFeature Remote Evaluation Protocol (`/api/ofrep/v1/evaluate/flags*`)

Authenticated with the same `TokenVerifier` dependency as `/api/*`:
- **Security invariant:** Client-supplied `context` in the OFREP request body is **never** trusted for `targetingKey`, `org_id`, `user_id`, `roles`, or `deployment_mode`. The server builds `FlagEvaluationContext.from_principal(principal, deployment_mode=settings.deployment_mode, extra=sanitized_client_attrs)` so a tenant cannot evaluate or probe another organization's flag configuration.

#### Bulk Evaluation — `POST /api/ofrep/v1/evaluate/flags`

**Request Body (optional JSON):**
```json
{
  "context": {
    "targetingKey": "org:org-acme"
  }
}
```

**Response `200 OK`:**
```json
{
  "flags": [
    {
      "key": "studio.mode",
      "value": false,
      "reason": "DEFAULT",
      "variant": "off",
      "metadata": {}
    },
    {
      "key": "rag.pipeline",
      "value": true,
      "reason": "STATIC",
      "variant": "on",
      "metadata": {}
    },
    {
      "key": "analysis.editor",
      "value": false,
      "reason": "DISABLED",
      "variant": "precondition_blocked",
      "metadata": {
        "blockedBy": "rag.inspect"
      }
    }
  ]
}
```

#### Single-Flag Evaluation — `POST /api/ofrep/v1/evaluate/flags/{key}`

**Response `200 OK`:**
```json
{
  "key": "rag.inspect",
  "value": true,
  "reason": "STATIC",
  "variant": "on",
  "metadata": {}
}
```

**Response `404 Not Found` (unknown flag key):**
```json
{
  "key": "unknown.flag",
  "errorCode": "FLAG_NOT_FOUND",
  "errorDetails": "Unknown feature flag 'unknown.flag'"
}
```

**Error Responses (both endpoints):**
- `401 Unauthorized` / `403 Forbidden` on authentication or missing-organization failure (matching `/api/auth/me`).
- `400 Bad Request` with `{"errorCode": "PARSE_ERROR", "errorDetails": "..."}` on malformed context payload.

---

## 4. Server-Side Route Guards & Per-Tenant Quotas (`api/deps.py` & Routers)

All server-side enforcement resolves `FlagEvaluationContext` from the verified `Principal` and falls back to existing service/state defaults whenever `AppState.feature_flag_service is None` (preserving standalone router unit tests):

- **Policy vs. Capability Guards (`ensure_flag_enabled` / `FeatureFlagService.is_policy_enabled`):**
  - When a flag or ancestor precondition is disabled by policy (`reason != "CAPABILITY_UNAVAILABLE"`), routes fail fast with `404` (or `403` for `admin.config_write`).
  - When a capability-backed flag (`graph.view`, `ingestion.enabled`, `ask.reasoning`) resolves to `False` solely because runtime infrastructure (Neo4j, OpenSearch/Embedding, or Ollama runner) is unwired (`reason == "CAPABILITY_UNAVAILABLE"`), `is_policy_enabled` returns `True` so the underlying service raises its documented `503 Service Unavailable`.
- **Guarded Surfaces & Quotas:**
  - `POST /api/documents/upload`: evaluates `limits.max_file_size_mb` (`413` streaming byte-limit check) and `limits.max_page_count` (`400` page-count check via `DocumentService.upload`).
  - `POST /api/analyses`: populates default `table_mode` from `conversion.default_table_mode` when the caller omits `tableMode`, forwards per-tenant `conversion.batch_page_size`, and gates `chunkingOptions` on `chunking.enabled`.
  - `POST /api/analyses/import`: gated by `analyses.json_import` (`404`).
  - `POST /api/analyses/{id}/rechunk`, `PATCH|DELETE /api/analyses/{id}/chunks/{idx}`, and mutating `/api/documents/{id}/chunks*` / `/rechunk`: gated by `chunking.enabled` (`404`).
  - `POST /api/documents/{id}/chunks/push`, `POST|DELETE /api/ingestion/*`, and mutating `POST|PATCH|DELETE /api/stores*`: gated by `ingestion.enabled` (`404`, including transitive `PRECONDITION_FAILED` when `chunking.enabled == false`).
  - `GET /api/documents/{id}/graph`: gated by `graph.view` (`404` when policy-disabled; `503` when Neo4j is unwired).
  - `POST /api/documents/{id}/reasoning`: gated by `ensure_reasoning_enabled` / `is_reasoning_policy_enabled`, preserving `ASK_MODE=hidden` (`STATIC` default) while returning `404` when `ask.surface` or `ask.reasoning` is targeted off.
  - `PUT|DELETE /api/config/reasoning`, `POST /api/config/reasoning/test`, and `PUT|DELETE /api/config/mcp`: gated by `admin.config_write` (`403`), with `GET /api/config/*` surfacing `readOnly: true` for principals without write access.
