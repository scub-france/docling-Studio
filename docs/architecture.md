# Architecture

## The big picture

```mermaid
flowchart TB
    subgraph Studio ["Docling Studio"]
        Front("Frontend<br/>Vue 3, served by nginx") -->|/api, /mcp| Back("Backend<br/>FastAPI")
        Back --> DB[("SQLite<br/>+ uploaded PDFs")]
        Back --> Docling("Docling<br/>in the backend")
    end
    Browser(["Browser"]) --> Front
    Agent(["MCP client"]) -->|/mcp| Front
    Back -.-> Serve("Docling Serve<br/>remote engine")
    Back -.-> Ollama("Ollama<br/>for Ask")
    Back -.-> Stores[("OpenSearch, Neo4j<br/>ingestion, deprecated")]

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    classDef deprecated fill:#9E9E9E0D,stroke:#9E9E9E,stroke-width:1.5px,stroke-dasharray:5 4,color:#9E9E9E
    class Browser,Agent grey
    class Front,Back orange
    class Docling,Serve,Ollama blue
    class DB teal
    class Stores deprecated
    style Studio fill:#FF57220A,stroke:#FF572266,stroke-width:1px,stroke-dasharray:4 4
```

Dotted lines are optional. Grey and dashed means deprecated: ingestion (OpenSearch, Neo4j) goes away in 0.8.0. The published image puts nginx and the backend in one container (root `Dockerfile`). Docker Compose runs them as two containers.

| Folder | Content |
|--------|---------|
| `frontend/` | The web app: Vue 3, TypeScript, Vite, Pinia |
| `document-parser/` | The backend: FastAPI, Docling, SQLite |
| `embedding-service/` | Turns text into vectors, for ingestion only. Deprecated, removed in 0.8.0 |
| `e2e/` | End-to-end tests: Karate for the API, Karate UI in Chrome |
| `docs/` | This documentation, design docs, audit checklists |
| `experiments/`, `scripts/` | Research scripts and the demo recorder, not part of the app |

## Backend

The backend follows ports and adapters. The core (`domain/`) defines what the app needs; `infra/` and `persistence/` plug real tools into it.

```mermaid
flowchart TB
    Bootstrap("bootstrap/<br/>builds everything at start") --> API("api/<br/>HTTP routes")
    Bootstrap --> MCP("mcp_adapter/<br/>MCP tools")
    API --> Services("services/<br/>use cases")
    MCP --> Services
    Services --> Domain{{"domain/<br/>models, rules, ports"}}
    Infra("infra/<br/>Docling, Ollama, OpenSearch, Neo4j…") -.->|implements| Domain
    Persistence("persistence/<br/>SQLite") -.->|implements| Domain

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class Bootstrap grey
    class API,MCP,Services blue
    class Domain orange
    class Infra,Persistence teal
```

`tests/test_architecture.py` scans Python imports and fails on new forbidden
layer dependencies. Existing exceptions are listed by source and target module
in that test until they are migrated:

| Layer | Never imports |
|-------|---------------|
| `domain` | Any other layer, FastAPI, SQLAlchemy, httpx, PyJWT, OpenFeature, the OpenSearch client |
| `services` | `api`, `infra`, `persistence`, FastAPI, Starlette, PyJWT, OpenFeature, the Docling, PDF, HTTP, graph, search and cryptography libraries, and the filesystem (`os`, `shutil`, `pathlib.Path`, `open()`): services reach them through ports |
| `api` | `infra`, `persistence` |
| `mcp_adapter` | `api`, `infra`, `persistence` |
| `infra` | `api`, `services` |
| `persistence` | `api`, `services`, `infra` |

`main.py` creates the app, mounts the routes and, unless `MCP_ENABLED=false`, the MCP server at `/mcp`. `bootstrap/` builds the adapters and services from the settings. `mcp_adapter/` publishes the MCP tools on top of the services, as `api/` does for HTTP. See [MCP server](mcp-server.md).

### API rules

- JSON is camelCase; Python is snake_case. Page data from Docling keeps snake_case (`page_number`).
- One route does one domain operation. When a screen needs several calls, the frontend chains them in its store. The only exception is an operation that must be atomic, and its service says why. The route list and the reasoning behind this rule: [design doc 269](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/269-backend-ddd-audit.md).

| Prefix | What it serves |
|--------|----------------|
| `/api/auth` | Public OIDC discovery settings (`GET /api/auth/config`) and caller identity (`GET /api/auth/me`) |
| `/api/fake-oidc` | Local/CI RS256 OIDC provider (`.well-known/openid-configuration`, `/jwks`, `/authorize`, `/token`, `/userinfo`, `/logout`), mounted only when `AUTH_MODE=fake-oidc` |
| `/api/ofrep/v1/evaluate` | OpenFeature Remote Evaluation Protocol (OFREP v1) flag evaluation (`POST …/flags`, `POST …/flags/{key}`) |
| `/api/drive` | Per-user Google Drive OAuth2 connection (`/connection`, `/oauth/authorize-url`, `/oauth/exchange`, `/connect-fake`), folder tree & `.docling.json` sister pairing (`/nodes`), direct-to-analysis import (`/files/{id}/open-analysis`), and RFC 9110 `Range` streaming (`/files/{id}/content`) |
| `/api/documents` | Documents, their PDF (`/export` with zero-copy `Range` streaming for `gdrive://` virtual documents, `/preview`, `/pages`), chunks, versions, graph (Neo4j, deprecated), Ask (`POST /api/documents/{id}/reasoning`), and the [analysis editor](analysis-editor.md#api) (`/analysis-editor`, `/analysis-edits/…`) |
| `/api/analyses` | Analyses: start, import, list (in full or as light `/summaries`), read, rechunk and edit its chunks, delete |
| `/api/stores` | Ingestion targets (OpenSearch, Neo4j). Deprecated, removed in 0.8.0 |
| `/api/ingestion` | Sending chunks to stores, when ingestion is on. Deprecated, removed in 0.8.0 |
| `/api/config` | The reasoning and MCP settings edited in **Settings** (`/reasoning`, `/mcp`) |
| `/api/mcp` | Read only: what the MCP server published at start (`GET /api/mcp/server`) |
| `/api/health` | Status, engine, version, runtime capabilities, and fallback flag defaults |
| `/mcp` | The MCP server itself (streamable HTTP), outside `/api`. See [MCP server](mcp-server.md) |

### An analysis

```mermaid
stateDiagram-v2
    direction LR
    [*] --> PENDING
    PENDING --> RUNNING
    PENDING --> FAILED
    RUNNING --> COMPLETED
    RUNNING --> FAILED
    COMPLETED --> [*]
    FAILED --> [*]

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef green fill:#43A0471F,stroke:#43A047,stroke-width:1.5px
    classDef red fill:#E539351F,stroke:#E53935,stroke-width:1.5px
    class PENDING grey
    class RUNNING blue
    class COMPLETED green
    class FAILED red
```

An analysis waits in `PENDING` until one of the `MAX_CONCURRENT_ANALYSES` slots is free. The result is stored in SQLite: Markdown and HTML, the pages with their boxes, and the full Docling document as JSON.

### Ask

`api/reasoning.py` calls `services/reasoning_service.py`, which runs [docling-agent](https://github.com/docling-project/docling-agent) through a port (`ReasoningRunner`). The adapter is `infra/docling_agent_reasoning.py`. `domain/trace_builder.py` turns the agent's raw result into the steps shown in the timeline.

### Authentication and multitenancy

`domain/identity.py` defines the caller's immutable `Principal` (`user_id`, `org_id`, `roles`, `email`, `display_name`, `issuer`), resolved through the `TokenVerifier` port according to `AUTH_MODE`:

- `disabled` (default): `DisabledTokenVerifier` (`infra/auth/oidc_verifier.py`) returns `Principal.system_default()` (`org_id="default"`, `user_id="system"`).
- `fake-oidc`: `FakeOidcProvider` (`infra/auth/fake_oidc.py`) serves an in-memory RS256 OIDC provider at `/api/fake-oidc` (Authorization Code + PKCE `S256` and dev-persona grants), verified end-to-end by `OidcJwksTokenVerifier`.
- `oidc`: `OidcJwksTokenVerifier` validates RS256/ES256 Bearer JWTs against `OIDC_ISSUER_URL` discovery and cached JWKS.

`ClaimMapper` (`infra/auth/claim_mapper.py`, selected via `OIDC_CLAIM_PRESET=standard|zitadel`) normalizes `"standard"` claims (`sub`, `org_id` / `organization`, `roles` / `groups`) and `"zitadel"` URN claims (`urn:zitadel:iam:org:id` / `urn:zitadel:iam:user:resourceowner:id`, `urn:zitadel:iam:org:project:roles`)—plus optional `OIDC_ORG_ID_CLAIM` and `OIDC_ROLES_CLAIM` overrides—into identical `Principal` objects (`401` on invalid/missing token, `403` when no organization claim is present).

### Feature flags (OpenFeature & OFREP)

`domain/feature_flags.py` defines `FlagEvaluationContext` (`targeting_key="org:<org_id>"`, `org_id`, `user_id`, `roles`, `deployment_mode`) and the declarative Precondition DAG in `FLAG_CATALOG` (`rag.pipeline` → `rag.inspect` → `analysis.editor`, `rag.pipeline` → `rag.linked`, `rag.pipeline` → `integrations.google_drive`, `ask.surface` → `ask.reasoning`, `mcp.server` → `mcp.apps` → `mcp.citation_card`), validated for acyclicity and topological order at boot by `validate_flag_catalog`.

`services/feature_flag_service.py` (`FeatureFlagService`) evaluates flags in ancestor-first order, enforcing runtime capabilities (`CAPABILITY_UNAVAILABLE`, e.g. `google_drive` when `GOOGLE_DRIVE_MODE=disabled`) and parent preconditions (`PRECONDITION_FAILED` with `blockedBy` metadata) before delegating leaf resolution through `OpenFeatureAdapter` (`infra/feature_flags/openfeature_adapter.py`) to `EnvAndRuleProvider` (`infra/feature_flags/rule_provider.py`, combining `FEATURE_FLAGS_RULES_PATH` JSON targeting rules on `org_id`/`user_id`/`role`/`deployment_mode` with env defaults).

`api/flags.py` exposes OFREP v1 (`POST /api/ofrep/v1/evaluate/flags` and `/flags/{key}`). Identity attributes (`targetingKey`, `org_id`, `user_id`, `roles`, `deployment_mode`) are always derived from `CurrentPrincipalDep` and stripped from client JSON to prevent tenant spoofing; server-side route guards (such as `ensure_analysis_editor_enabled` and `ensure_google_drive_enabled` in `api/deps.py`) enforce the same flag evaluation per request.

### Google Drive integration & zero-copy `Range` streaming

When `GOOGLE_DRIVE_MODE` is `"fake"` (`FakeGoogleDriveClient`, using an automatic ephemeral Fernet key if `STORE_SECRET_KEY` is unset) or `"google"` (`GoogleDriveHttpClient` + `STORE_SECRET_KEY`), `AppStateBuilder` wires `GoogleDriveService` (`services/google_drive_service.py`), gated behind `integrations.google_drive` (`rag.pipeline` precondition + `google_drive` capability):

- **Per-user sealed OAuth2**: `drive_connections` keys grants by `(org_id, user_id)` and encrypts access/refresh tokens at rest via `SecretBox` (`FernetBox`).
- **Sister `.docling.json` pairing & direct open**: `GET /api/drive/nodes` pairs PDFs with adjacent `<stem>.docling.json` / `<name>.docling.json` sidecars while hiding raw sidecar artifacts; `POST /api/drive/files/{id}/open-analysis` imports the sister JSON into `AnalysisJob` and records `Document.storage_path = "gdrive://<org_id>/<user_id>/<file_id>"` without downloading the PDF.
- **Zero-copy PDF.js `Range` streaming**: `GET /api/documents/{id}/export?format=pdf` and `GET /api/drive/files/{id}/content` verify `(org_id, user_id)` ownership and stream RFC 9110 byte slices (`206 Partial Content` with `Accept-Ranges: bytes` and `Content-Range`) directly from Google Drive, while `/api/documents/{id}/pages` reads page dimensions from `AnalysisJob.pages_json` and `DELETE /api/documents/{id}` cleans up SQLite rows without touching `./uploads`.

## Frontend

| Folder | Content |
|--------|---------|
| `src/app/` | App shell and router |
| `src/pages/` | One component per route, plus a few components only those pages use |
| `src/features/<name>/` | One feature: `api.ts`, `store.ts`, `ui/`, and `index.ts` |
| `src/shared/` | HTTP client, FR/EN texts, types, shared UI |

A feature uses another feature only through its `index.ts`. ESLint enforces it (`no-restricted-imports`).

On start, the app initializes authentication (`/api/auth/config`, `/api/auth/me`, PKCE callback `/auth/callback`), reads runtime capabilities from `/api/health`, and evaluates tenant-scoped flags via OpenFeature (`OFREPWebProvider` against `POST /api/ofrep/v1/evaluate/flags`, falling back to `/api/health` fields when OFREP is unavailable). Changing the active principal updates the OpenFeature context and re-evaluates route guards (`rag.pipeline`, `studio.mode`, `rag.inspect`, `rag.linked`, `ask.surface`, `analysis.editor`).

## Going further

- [Bounding boxes](bbox-pipeline.md): how a Docling box becomes a rectangle on the page.
- [Design docs](https://github.com/scub-france/Docling-Studio/tree/main/docs/design): one per feature, named after its issue.
- [Architecture decisions](architecture/adr-guide.md), for example [ADR-001](architecture/adrs/ADR-001-graph-visualization-library.md) on the graph library.
