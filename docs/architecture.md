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
| `domain` | Any other layer, FastAPI, SQLAlchemy, httpx, the OpenSearch client |
| `services` | `api`, `infra`, `persistence`, FastAPI, the Docling, PDF, HTTP, graph, search and cryptography libraries, and the filesystem (`os`, `shutil`, `pathlib.Path`, `open()`): services reach them through ports |
| `api` | `infra`, `persistence` |
| `mcp_adapter` | `api`, `infra`, `persistence` |
| `infra` | `api`, `services` |
| `persistence` | `api`, `services`, `infra` |

`main.py` creates the app, mounts the routes and, unless `MCP_ENABLED=false`, the MCP server at `/mcp`. `bootstrap/` builds the adapters and services from the settings. `mcp_adapter/` publishes the MCP tools on top of the services, as `api/` does for HTTP. See [MCP server](mcp-server.md).

### Authentication, authorization, and multi-tenancy

Each transport boundary authenticates the caller, enforces coarse-grained capability checks where applicable, and binds the resolved `AccessScope` into a fail-closed `ContextVar[AccessScope | None]` (`domain/access_context.py`). For HTTP `/api/*`, a pure ASGI `AccessPolicyMiddleware` (inside `CORSMiddleware`, outside `BodySizeLimitMiddleware`) checks every route against a single central policy table (`API_ROUTE_POLICIES`). Core `services/` and `domain/` remain free of `org_id` parameters; driven `persistence/` and `infra/` adapters read `require_current_scope().org_id` to enforce `404` tenant isolation.

```mermaid
flowchart TB
    HTTP("/api/*<br/>AccessPolicyMiddleware") -->|binds scope| Ctx{{"domain/access_context.py<br/>ContextVar[AccessScope]"}}
    MCP("/mcp<br/>BearerGuard / _DefaultScopeGuard") -->|binds scope| Ctx
    Stdio("mcp_stdio.py<br/>local stdio") -->|binds scope| Ctx

    HTTP --> Services("services/ and domain/<br/>pure, no org_id params")
    MCP --> Services
    Stdio --> Services

    Services --> Persistence("persistence/<br/>SQLite repositories")
    Services --> Infra("infra/<br/>files, caches, OpenSearch, Neo4j")

    Persistence -.->|"require_current_scope().org_id"| Ctx
    Infra -.->|"require_current_scope().org_id"| Ctx

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class Stdio grey
    class HTTP,MCP,Services blue
    class Ctx orange
    class Persistence,Infra teal
```

See [ADR-002](architecture/adrs/ADR-002-asgi-middleware-and-contextvar-tenancy.md) for the full design, guardrails, and rejected alternatives.

#### Intra-tenant collaboration, workspaces, and sharing

Intra-tenant collaboration layers onto `ADR-002` without adding `org_id`, `user_id`, or `workspace_id` parameters to `domain/` or `services/`:

```mermaid
flowchart LR
    Req["HTTP /api/* or /mcp"] --> MW["Boundary middleware / guard"]
    MW -->|"resource-targeted routes"| Resolver{{"domain/ports.py: ResourceAccessResolver"}}
    MW -->|"binds enriched scope"| Ctx{{"domain/access_context.py: AccessScope"}}
    MW --> Services["services/ and domain/"]
    Services --> Persistence["persistence/ repositories"]
    Persistence -->|"unified read filter"| Sql["persistence/access_sql.py"]
    Sql -.->|"require_current_scope()"| Ctx
    Resolver -.->|"grants, ownership, M2M ceiling"| Persistence

    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class Req,MW,Services blue
    class Resolver,Ctx orange
    class Persistence,Sql teal
```

- **Enriched `AccessScope`**: carries non-secret caller profile fields (`email`, `display_name`), optional `workspace_id` pin, and M2M `allowed_permissions` ceiling / `api_key_id`.
- **Unified SQL read visibility (`persistence/access_sql.py`)**: applies `documents.visibility` (`'org'` vs `'private'`), `workspaces.visibility` (`'org'` vs `'restricted'` + `workspace_members`), `document_shares` (`user_id` or case-insensitive `email`), and `scope.workspace_id` pins identically across REST `/api/*`, store links, and `/mcp`.
- **Resource-level grants (`ResourceAccessResolver`)**: invoked by `AccessPolicyMiddleware` on resource-targeted routes to support both grant upgrades (org `viewer` shared as `editor`) and private-share restrictions (org `editor` shared only as `viewer`), enforce owner/org-admin destructive delete guardrails, cap M2M `dsk_...` keys at `allowed_permissions`, and return fail-closed `404` on missing, cross-org, or unshared private resources.
- **Provider-agnostic directory & personal context**: `org_members` auto-upserts verified OIDC logins for teammate autocomplete without IdP admin APIs; `ask_threads` is scoped per `(analysis_id, org_id, user_id)` and edits/reviews/versions record human-readable author attribution.

See [ADR-003](architecture/adrs/ADR-003-intra-tenant-collaboration-and-workspaces.md) for details, trade-offs, and mitigations.

### API rules

- JSON is camelCase; Python is snake_case. Page data from Docling keeps snake_case (`page_number`).
- One route does one domain operation. When a screen needs several calls, the frontend chains them in its store. The only exception is an operation that must be atomic, and its service says why. The route list and the reasoning behind this rule: [design doc 269](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/269-backend-ddd-audit.md).

| Prefix | What it serves |
|--------|----------------|
| `/api/documents` | Documents, their PDF (`/export`, `/preview`, `/pages`), chunks (deprecated, removed in 0.8.0), versions, graph (Neo4j, deprecated), and the [analysis editor](analysis-editor.md#api) (`/analysis-editor`, `/analysis-edits/…`); the library's view of each document's analyses (`/analysis-overview`) and the choice of the active one (`PUT /{id}/current-analysis`) |
| `/api/analyses` | Analyses: start, import, list (in full or as light `/summaries`), read, delete; rechunk and edit its chunks (deprecated, removed in 0.8.0); the verified pages of an analysis (`/{id}/page-reviews`); Ask (`POST /{id}/ask`, a stream of server-sent events) and its conversation (`/{id}/ask/thread`) |
| `/api/sample-document` | The sample document shipped with the app: what it is, its thumbnail, and `POST` to open it. Answers `404` when `SAMPLE_DOCUMENT_ENABLED=false` |
| `/api/stores` | Ingestion targets (OpenSearch, Neo4j). Deprecated, removed in 0.8.0 |
| `/api/ingestion` | Sending chunks to stores, when ingestion is on. Deprecated, removed in 0.8.0 |
| `/api/config` | The settings edited in **Settings**: the model Ask writes with (`/ask`) and the MCP server (`/mcp`) |
| `/api/mcp` | Read only: what the MCP server published at start (`GET /api/mcp/server`) |
| `/api/health` | Status, engine, version, and the flags the frontend reads |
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

`api/ask.py` streams one turn of `services/ask_service.py` as server-sent events (`POST /api/analyses/{id}/ask`). The turn is a fixed pipeline, the one the MCP tools let an agent run, done by the server:

1. the analysis is read with its saved edits (`services/ask_document.py`) and cut into sections (`domain/ask_sections.py`);
2. a `SectionRanker` scores each section against the question: `infra/rankers/cross_encoder.py` (the Granite reranker) or `infra/rankers/lexical.py` (BM25, no dependency);
3. the best sections are read within the token budget of the MCP tools;
4. with a `ChatModel` (`infra/llm/ollama_chat.py`), an answer is written from those sections only. The model marks each fact with the passage and the exact words (`domain/ask_markers.py`); the server looks the words up in the document and in the PDF's text layer (`domain/ask_citations.py`), so a quote is shown verified or not, with its place on the page. When the model says the sections do not answer, the next ones are read, up to the round cap;
5. the question and the answer are stored with the analysis (`persistence/ask_thread_repo.py`).

Without a `ChatModel` the turn stops after step 3. Text from a document goes to the model inside `<document-content>`, neutralised (`domain/untrusted.py`), as it does over MCP. The design is in [docs/design/462-ask-local-chat.md](design/462-ask-local-chat.md).

## Frontend

| Folder | Content |
|--------|---------|
| `src/app/` | App shell and router |
| `src/pages/` | One component per route, plus a few components only those pages use |
| `src/features/<name>/` | One feature: `api.ts`, `store.ts`, `ui/`, and `index.ts` |
| `src/shared/` | HTTP client, FR/EN texts, types, shared UI |

A feature uses another feature only through its `index.ts`. ESLint enforces it (`no-restricted-imports`).

On start, the app reads `/api/health`. The answer decides which pages exist (`STUDIO_MODE_ENABLED`, `RAG_PIPELINE_ENABLED`), whether the Ask button shows up (`ASK_MODE`, and how far Ask goes: `askLevel`), and whether **Edit analysis** does (`ANALYSIS_EDITOR_ENABLED`).

## Going further

- [Bounding boxes](bbox-pipeline.md): how a Docling box becomes a rectangle on the page.
- [Design docs](https://github.com/scub-france/Docling-Studio/tree/main/docs/design): one per feature, named after its issue.
- [Architecture decisions](architecture/adr-guide.md): [ADR-001](architecture/adrs/ADR-001-graph-visualization-library.md) (graph library), [ADR-002](architecture/adrs/ADR-002-asgi-middleware-and-contextvar-tenancy.md) (ASGI middleware and `ContextVar` multi-tenancy), and [ADR-003](architecture/adrs/ADR-003-intra-tenant-collaboration-and-workspaces.md) (intra-tenant collaboration, workspaces, and sharing).
