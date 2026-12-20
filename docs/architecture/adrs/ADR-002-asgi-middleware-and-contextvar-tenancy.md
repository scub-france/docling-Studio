# ADR-002: Pure ASGI middleware and ContextVar for multi-tenancy

**Date**: 2026-12-20
**Status**: Proposed
**Deciders**: Docling Studio maintainers

## Context

Docling Studio is adding multi-tenant authentication and authorization: OIDC
deployments (`AUTH_MODE=oidc` and `AUTH_MODE=fake-oidc`), scoped machine-to-machine
API keys, and OAuth-protected `/mcp`. At the same time, two existing guarantees
must hold without regression:

- **Zero-friction local mode**: `AUTH_MODE=disabled` remains the default
  single-node setup with no identity provider or extra configuration.
- **Hexagonal Architecture**: `domain/` and `services/` stay pure; `api/` and
  `mcp_adapter/` are driving adapters; `persistence/` and `infra/` are driven
  adapters, enforced by `tests/test_architecture.py`.

Our initial multi-tenancy prototype stack ([#513], [#515], [#516], [#517])
threaded an explicit `scope: AccessScope` parameter from routers through
services, domain ports, and repositories, paired with per-route
`Depends(RequirePermission(...))` decorators. In practice that approach proved
too costly:

- Touching ~170 files turned 18 application services and 35+ test suites into
  pass-through plumbing for `org_id`, even though those services perform zero
  business logic on `org_id`.
- Every test fake and port protocol gained a mandatory `scope` argument that
  obscured the domain operation under test.
- `/mcp` could not use the same pattern anyway: the MCP SDK owns its tool
  handler signatures, so HTTP `/mcp` already required a pure ASGI middleware
  binding the caller's scope into a `ContextVar`. Keeping two different
  tenancy mechanisms across `/api/*` and `/mcp` split the security model in two.

## Decision

Adopt a single transport-boundary **pure ASGI middleware + fail-closed
`ContextVar`** architecture across HTTP `/api/*`, streamable HTTP `/mcp`, and
local stdio MCP:

1. **Central HTTP policy enforcement in pure ASGI middleware**:
   `document-parser/api/middleware.py:AccessPolicyMiddleware` authenticates
   incoming `/api/*` requests and enforces coarse-grained `(Resource, Action)`
   capability RBAC against one declarative policy table,
   `document-parser/api/access_policy.py:API_ROUTE_POLICIES`. It is mounted
   inside `CORSMiddleware` and outside `BodySizeLimitMiddleware`
   (`ApiHostGuardMiddleware` → `RateLimiterMiddleware` → `CORSMiddleware` →
   `AccessPolicyMiddleware` → `BodySizeLimitMiddleware` → FastAPI router).

2. **Bind `AccessScope` once at each transport boundary**:
   Every entrypoint binds the resolved `AccessScope` into a single
   standard-library `ContextVar[AccessScope | None]` defined in
   `document-parser/domain/access_context.py`:
   - `/api/*` via `AccessPolicyMiddleware`,
   - `/mcp` via `BearerGuard` (authenticated modes) or `_DefaultScopeGuard`
     (`AUTH_MODE=disabled`),
   - local stdio MCP via `document-parser/mcp_stdio.py`.

3. **Keep core layers free of tenant plumbing; scope in driven adapters**:
   `domain/models.py`, `domain/ports.py` storage protocols, all 14 `/api/*`
   routers, `mcp_adapter/`, and all `services/` take neither `org_id` nor
   `AccessScope` parameters. Driven persistence and infrastructure adapters —
   SQLite repositories, `LocalFileArtifactStore`, `LocalDocumentFileStore`,
   `PreviewCache`, `ParseLoader._cache` (internal cache key), `OpenSearchStore`,
   and Neo4j writers/readers — call `require_current_scope().org_id` to enforce
   fail-closed `404` BOLA tenant isolation.

## Consequences

### Positive

- **Domain and service purity**: `domain/` and `services/` stay focused on
  document analysis, editing, and Ask logic without `org_id` pass-through noise.
- **~75% smaller diff and review footprint**: ~45 files touched instead of ~170,
  keeping security-sensitive changes concentrated in auth middleware, context
  binding, and storage adapters.
- **One unified tenancy model**: REST `/api/*`, streamable HTTP `/mcp`, and
  `mcp_stdio.py` share the exact same `AccessScope` binding and adapter-level
  isolation path.
- **Single auditable authorization surface**: all `/api/*` route capabilities
  live in one table (`API_ROUTE_POLICIES`) rather than scattered across 14
  router files.
- **Lower friction for new adapters**: adding a future storage backend or
  document provider requires reading `require_current_scope().org_id` inside
  the new driven adapter, with no signature churn across ports or services.

### Negative

Each trade-off below is accepted only with an explicit runtime or CI guardrail:

1. **Implicit ambient dependency vs static parameter types**
   - *Risk*: Because `org_id` is absent from method signatures, static type
     checkers cannot prove a caller bound a tenant scope before invoking a
     repository or store.
   - *Mitigation*: `_CURRENT_ACCESS_SCOPE` defaults to `None` (never
     `"default"`), and `require_current_scope()` raises
     `UnboundAccessScopeError` immediately when unbound. Routes marked
     `@public_endpoint` execute inside `unbind_access_scope()` so public
     handlers cannot accidentally read or write tenant-scoped data. Non-HTTP
     entrypoints (`mcp_stdio.py`, CLI tools, migrations) explicitly enter
     `bind_access_scope(...)` or `system_access_scope()`. Repository and
     adapter test suites assert fail-closed `UnboundAccessScopeError` behavior
     under `unbind_access_scope()`.

2. **Concurrency boundaries (`ThreadPoolExecutor`, raw `threading.Thread`, future external job queues)**
   - *Risk*: `contextvars` propagate across coroutines, not automatically into
     arbitrary threads or out-of-process workers.
   - *Mitigation*: Python's `asyncio.create_task` and `asyncio.to_thread` copy
     the current `contextvars.Context` automatically. `ThreadPoolExecutor`
     submissions via `loop.run_in_executor` (for example `AskService._score`)
     must wrap callables with `contextvars.copy_context().run`, enforced by an
     AST rule in `tests/test_architecture.py` (which also flags raw
     `threading.Thread` usage). When out-of-process job queues (Redis or
     PostgreSQL) are introduced later, workers must rehydrate
     `bind_access_scope(...)` from persisted `analysis_jobs.org_id` on dequeue.

3. **Starlette middleware pitfalls (`BaseHTTPMiddleware`, CORS ordering, `ExceptionMiddleware` bypass)**
   - *Risk*: Starlette's `BaseHTTPMiddleware` is known to break `ContextVar`
     lifetimes on streaming responses and buffer bodies; middleware mounted
     outside `CORSMiddleware` breaks `OPTIONS` preflights and strips CORS
     headers from `401`/`403` errors; middleware runs outside FastAPI's
     `ExceptionMiddleware`, so raised domain errors are not translated
     automatically.
   - *Mitigation*: `AccessPolicyMiddleware` is implemented strictly as a pure
     ASGI `__call__(scope, receive, send)` callable (`BaseHTTPMiddleware` is
     banned by `tests/test_architecture.py`), keeping
     `with bind_access_scope(scope):` active for the entire SSE
     `StreamingResponse` lifecycle (`POST /api/analyses/{id}/ask`). It sits
     inside `CORSMiddleware` so preflights pass and `401`/`403` responses carry
     CORS headers, and it translates auth/authz errors through the shared
     `api.errors.to_http_error()` helper for consistent status codes, payloads,
     and `WWW-Authenticate` headers.

4. **Central policy table drift & URL-level vs object-level authorization**
   - *Risk*: Decoupling route policies from router decorators can let a new
     route ship without an entry in `API_ROUTE_POLICIES`; conversely, URL-level
     middleware cannot evaluate object-level ownership rules that depend on
     loaded domain state.
   - *Mitigation*: Dual fail-closed protection prevents drift: at runtime
     `AccessPolicyMiddleware` returns `403` for any matched `/api/*` route
     missing from `API_ROUTE_POLICIES`, and in CI `TestRoutePermissionContract`
     walks `create_app()`'s full `APIRoute` graph (including lifespan-mounted
     routers) and fails if any route is unclassified. Responsibilities remain
     distinct: middleware enforces *capability RBAC* (`401`/`403`), driven
     storage adapters enforce *tenant isolation* (`404`), and any future
     intra-tenant *object-level* check (such as private document ownership)
     remains explicit in the service via
     `Authorizer.authorize(scope, action, resource, resource_context=...)`.

### Neutral

- Existing `tests/test_architecture.py` layer rules stay unchanged: `api/`
  still never imports `infra/` or `persistence/`. `AccessPolicyMiddleware`
  depends only on the `AppState.request_authenticator`,
  `AppState.token_verifier`, and `AppState.authorizer` ports.
- `tests/conftest.py` binds `system_access_scope()` for direct non-HTTP unit
  tests; HTTP tests exercise the real middleware and adapter fail-closed tests
  explicitly enter `unbind_access_scope()`.

## Alternatives Considered

### Alternative 1: Explicit `scope: AccessScope` parameter threading + per-route `Depends(RequirePermission)`

- **Pros**: Tenant dependency is explicit in every method signature and checked
  by static type analysis; familiar FastAPI dependency-injection style.
- **Cons**: Prototype PRs [#513], [#515], [#516], and [#517] touched ~170 files,
  added pass-through `scope` parameters to 18 services and 35+ test suites that
  perform no business logic on `org_id`, and could not be used for `/mcp`
  because the MCP SDK controls tool signatures.
- **Why rejected**: High ongoing maintenance tax across pure domain/service
  layers for zero business benefit, plus two incompatible tenancy mechanisms
  between `/api/*` and `/mcp`.

### Alternative 2: Per-route `Depends(RequirePermission)` + `ContextVar`

- **Pros**: Uses FastAPI's built-in dependency mechanism and avoids writing a
  custom route matcher in middleware; keeps services clean via `ContextVar`.
- **Cons**: Authorization policy remains scattered across 14 router files
  instead of one auditable table, and binding scope inside a route dependency
  runs after path/body parsing and does not align as cleanly with the ASGI
  guard used by `/mcp`.
- **Why rejected**: Centralizing capability policy in `API_ROUTE_POLICIES`
  makes security audits and route coverage checks straightforward. We retained
  the `TestRoutePermissionContract` verification pattern from this approach.

### Alternative 3: Per-request scoped DI container constructing tenant-bound repos and services

- **Pros**: Repositories receive `org_id` at construction time, avoiding
  ambient reads inside storage methods while keeping service method signatures
  free of `org_id`.
- **Cons**: Docling Studio's `AppState` services are long-lived singletons that
  own concurrency semaphores (`MAX_CONCURRENT_ANALYSES`), in-flight
  `asyncio.Task` registries, parse and preview LRU caches, and hot-reloadable
  Ask/MCP configurations. Reconstructing the service graph per request would
  either break shared state or force splitting every service into singleton
  state + per-request facade.
- **Why rejected**: High structural complexity that conflicts with the
  lifecycle of the existing backend services.

### Alternative 4: Database-only Row-Level Security (PostgreSQL `SET LOCAL app.org_id` + RLS)

- **Pros**: Enforces tenant isolation inside the database engine itself,
  protecting against missed `WHERE org_id = ?` clauses in SQL queries.
- **Cons**: SQLite (our current default database) does not support RLS. Even
  with PostgreSQL, Docling Studio stores tenant data outside SQL — PDFs and
  artifacts on disk, in-memory `PreviewCache` and `ParseLoader._cache`,
  OpenSearch, and Neo4j — all of which still need application-level
  `ContextVar` scoping.
- **Why rejected**: Cannot serve as the primary mechanism today. Worth adding
  as an additive defense-in-depth SQL layer once PostgreSQL support lands,
  driven by the same `require_current_scope().org_id`.

## References

- [ADR-001: Graph visualization library for the Neo4j graph view](ADR-001-graph-visualization-library.md)
- [Backend architecture](../../architecture.md)
- Kept foundation PRs: [#511], [#512]
- Closed prototype PRs superseded by this decision: [#513], [#515], [#516], [#517]

[#511]: https://github.com/scub-france/Docling-Studio/pull/511
[#512]: https://github.com/scub-france/Docling-Studio/pull/512
[#513]: https://github.com/scub-france/Docling-Studio/pull/513
[#515]: https://github.com/scub-france/Docling-Studio/pull/515
[#516]: https://github.com/scub-france/Docling-Studio/pull/516
[#517]: https://github.com/scub-france/Docling-Studio/pull/517
