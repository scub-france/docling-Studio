# ADR-003: Intra-tenant collaboration, workspaces, and resource-level grants

**Date**: 2026-12-20
**Status**: Proposed
**Deciders**: Docling Studio maintainers

## Context

[ADR-002](ADR-002-asgi-middleware-and-contextvar-tenancy.md) establishes
organization-wide capability RBAC (`viewer`, `editor`, `admin`, `superadmin`,
`mcp`) and fail-closed tenant isolation across `/api/*`, streamable HTTP
`/mcp`, and `mcp_stdio.py` via a pure ASGI middleware and `ContextVar`-bound
`AccessScope`. Within a single organization (`org_id`), however, coarse
org-wide roles leave six collaboration and safety gaps that multi-user teams
hit immediately:

1. **Private drafts before publication**: Every uploaded document is visible
   org-wide (and to org-wide `/mcp` agents) as soon as it is created. Authors
   need a private workspace state (`documents.visibility = 'private' | 'org'`)
   to parse, review, and edit drafts before sharing them with colleagues or
   exposing them over `/mcp`.
2. **Owner and org-admin destructive delete guardrails**: Today any caller with
   the org-level `editor` role holds `document:delete` and can delete another
   colleague's document or analysis. Peer `editor`s should be able to
   collaborate on shared org documents without being able to destroy work
   owned by someone else; destructive deletes on another user's resource must
   require resource ownership or org/platform admin privileges.
3. **Human-readable author attribution**: Collaborative editing, page
   verification, and version snapshots (`analysis_edit_commands`,
   `analysis_page_reviews`, `document_versions`) need lightweight caller
   attribution (user identifier and human-readable display name/email snapshot)
   so teammates can see who made a change or verified a page without querying
   an external identity provider.
4. **Private per-user Ask conversations**: `ask_threads` currently stores one
   conversation per `analysis_id` (`UNIQUE(analysis_id)`). In a multi-user
   organization, Ask conversations should be private to each user per analysis
   (`ask_threads` keyed by `(analysis_id, org_id, user_id)`), so teammates
   reviewing the same document do not read or overwrite one another's prompts.
5. **Team workspaces and corpora**: Organizations group documents by project,
   department, or knowledge corpus (`workspaces` and `workspace_members`, with
   `workspaces.visibility = 'org' | 'restricted'`). Teams also need
   least-privilege M2M `dsk_...` API keys and `/mcp` connections pinned to a
   single workspace corpus rather than exposing the entire organization's
   library.
6. **Targeted per-document sharing**: Authors need to share a `'private'`
   document (or grant elevated edit access on an org document) with specific
   teammates (`document_shares` with `'viewer'` | `'editor'` roles, targeted by
   `user_id` or case-insensitive `email`) — including inviting colleagues
   before their first login.

These capabilities must layer cleanly onto `ADR-002` without breaking
zero-friction local mode (`AUTH_MODE=disabled`), hexagonal layer boundaries
(`tests/test_architecture.py`), or the unified `/api/*` + `/mcp` tenancy model.

## Decision

Extend the `ADR-002` transport-boundary `AccessPolicyMiddleware` + `ContextVar`
architecture with four cohesive building blocks, introducing **zero** `org_id`,
`user_id`, `workspace_id`, or `AccessScope` parameter churn in `domain/` or
`services/`:

```mermaid
flowchart LR
    Req["HTTP /api/* Request"] --> MW["AccessPolicyMiddleware (pure ASGI)"]
    MW -->|"1. AuthN and coarse RBAC"| Auth["RequestAuthenticator and Authorizer"]
    MW -->|"2. Resource-targeted routes"| Port{{"domain/ports.py: ResourceAccessResolver"}}
    Port -.->|"implemented by"| Repo["persistence/ resource lookup"]
    MW -->|"3. Bind enriched scope"| Ctx{{"domain/access_context.py: ContextVar[AccessScope]"}}
    MCP["/mcp BearerGuard / mcp_stdio.py"] -->|"Bind enriched scope (optional workspace_id pin)"| Ctx
    MW --> Svc["services/ and domain/ (zero scope params)"]
    MCP --> Svc
    Svc --> Persist["persistence/ repositories"]
    Persist -->|"4. Single SQL read filter"| Sql["persistence/access_sql.py"]
    Sql -.->|"require_current_scope()"| Ctx
    Persist -.->|"author attribution and owner checks"| Ctx
```

1. **Enriched `AccessScope` (`document-parser/domain/authorization.py`)**:
   Extend the immutable, `ContextVar`-bound `AccessScope` with non-secret
   caller profile and M2M restriction fields already authenticated at the
   boundary:
   - `email: str | None` and `display_name: str | None` for human-readable
     attribution and case-insensitive email-grant matching;
   - `workspace_id: str | None` when an M2M `dsk_...` API key is pinned to a
     single workspace corpus;
   - `allowed_permissions: frozenset[Permission] | None` and
     `api_key_id: str | None` so resource-level grants can never elevate an M2M
     API key beyond its minted permission ceiling.

   `AccessScope` continues to be bound once per request or task into
   `_CURRENT_ACCESS_SCOPE` (`document-parser/domain/access_context.py`). Driven
   adapters and attribution writers read `require_current_scope()` directly;
   core `domain/` and `services/` signatures stay clean.

2. **Centralized SQL Read-Visibility Predicate (`document-parser/persistence/access_sql.py`)**:
   Define one reusable SQL predicate builder (returning parameterized SQL
   fragments and named/positional bind values) used by every document,
   analysis, store-link (`document_store_links`), and `/mcp` read query. Given
   the active `AccessScope`, the predicate uniformly enforces:
   - **Tenant isolation**: `documents.org_id = :org_id`.
   - **Workspace pin**: when `scope.workspace_id` is set (workspace-scoped M2M
     key), only documents belonging to that `workspace_id` are visible, and
     unshared `'private'` drafts are excluded.
   - **Document visibility**: `'org'` documents are visible org-wide unless
     gated by a `'restricted'` workspace; `'private'` documents are visible
     only to their owner (`created_by_user_id`), org/platform admins
     (`org:manage` / `platform:manage`), or explicit grantees in
     `document_shares` matched by `user_id` or case-insensitive `email`.
   - **Workspace visibility**: documents in an `'org'` workspace follow normal
     document visibility; documents in a `'restricted'` workspace additionally
     require membership in `workspace_members`, org/platform admin privileges,
     document ownership, or an explicit `document_shares` grant.

   Keeping all read-visibility rules in `persistence/access_sql.py` guarantees
   that REST listings (`GET /api/documents`, `GET /api/analyses`,
   `GET /api/stores/{slug}/documents`) and `/mcp` tools never diverge.

3. **`ResourceAccessResolver` Boundary Port (`document-parser/domain/ports.py`)**:
   Define a narrow domain port (`ResourceAccessResolver`) implemented in
   `persistence/` and wired through `AppState`, preserving the hexagonal rule
   that `api/` never imports `persistence/` or `infra/`. On resource-targeted
   routes declared in `API_ROUTE_POLICIES` (for example
   `/api/documents/{doc_id}...`, `/api/analyses/{analysis_id}...`,
   `/api/workspaces/{workspace_id}...`), `AccessPolicyMiddleware` invokes the
   resolver to compute effective resource capabilities before calling the route
   handler:
   - **Grant upgrades**: an org-level `viewer` explicitly invited as `'editor'`
     in `document_shares` or `workspace_members` gains `document:write` for
     that target resource without elevating their org-wide role.
   - **Private-share and restricted-workspace caps**: an org-level `editor`
     invited only as `'viewer'` on someone else's `'private'` document or
     inside a `'restricted'` workspace is capped to read-only access on that
     resource (mutations return `403`, never allowing org-level `editor` to
     override a read-only share).
   - **Destructive delete guardrails**: `document:delete` on a document or
     analysis succeeds only for the resource owner (`created_by_user_id`),
     org/platform admins (`org:manage` / `platform:manage`), or workspace
     admins where explicitly permitted — never for peer `editor`s.
   - **M2M API-key ceiling**: when `scope.api_key_id` is set, effective
     resource permissions are always intersected with
     `scope.allowed_permissions` (and constrained to `scope.workspace_id` if
     pinned). Resource grants can never widen an API key past its minted
     ceiling.
   - **Fail-closed `404` non-disclosure**: missing resources, cross-org
     resources, unshared `'private'` documents, and inaccessible
     `'restricted'` workspaces return `404` (never `403`), preventing resource
     existence leaks. `403` is returned only when the caller is authorized to
     see the resource (or lacks baseline org capability on a collection route)
     but lacks the specific mutation/delete/manage capability.

4. **Provider-Agnostic `org_members` Auto-Directory**:
   Add a lightweight `org_members` table (`(org_id, user_id)` primary key,
   normalized `email`, `display_name`, `roles_snapshot`, `last_seen_at`)
   auto-upserted on verified OIDC logins. Pair it with case-insensitive
   `email` matching in `document_shares` and `workspace_members` invites so:
   - Teammate autocomplete in sharing and workspace dialogs works out of the
     box after a single login;
   - Users can share documents with colleagues by email before those colleagues
     ever sign in, and grants activate automatically on first verified login;
   - Deployments work identically across Zitadel, Keycloak, Okta, Microsoft
     Entra ID, or any standard OIDC provider with **zero** vendor-specific IdP
     admin API credentials or sync daemons.

## Consequences

### Positive

- **Preserves `ADR-002` hexagonal purity**: Zero `org_id`, `user_id`, or
  `workspace_id` parameters are added to `domain/models.py`, storage ports, or
  the 18 application services.
- **Single SQL visibility policy across REST and `/mcp`**: Sharing
  `persistence/access_sql.py` eliminates drift between library endpoints,
  analysis summaries, store link listings, and MCP tool queries.
- **True self-service collaboration**: Teams can keep drafts private, share
  individual documents with `'viewer'` or `'editor'` grants, organize
  `'org'` or `'restricted'` workspaces, keep personal Ask threads, and inspect
  author attribution without filing IdP admin tickets.
- **Least-privilege automation and `/mcp`**: Workspace-scoped M2M `dsk_...`
  API keys pin AI agents and CI pipelines to a single corpus while enforcing
  `allowed_permissions` as a hard ceiling.
- **Zero-friction local mode preserved**: Under `AUTH_MODE=disabled`,
  `AccessScope.system_default()` remains the sole user/admin, so local
  single-node deployments require no login, directory, or share configuration.

### Negative

Each trade-off below is accepted only with an explicit runtime, schema, or CI
guardrail:

1. **Extra indexed primary-key lookup on resource-targeted routes**
   - *Risk*: Invoking `ResourceAccessResolver` inside `AccessPolicyMiddleware`
     adds a lightweight database read (resolving ownership, visibility,
     workspace membership, and document share grants) before the FastAPI route
     handler executes.
   - *Mitigation*: Lookups run only on resource-targeted routes (collection,
     public, and config routes skip resolution) and hit indexed primary/unique
     keys (`documents(id)`, `analysis_jobs(id)`, `document_shares(document_id, ...)`,
     `workspace_members(workspace_id, ...)`) in local SQLite, keeping latency
     sub-millisecond. The resolved resource-access result can be cached on ASGI
     `scope["state"]` when downstream handlers need metadata without repeating
     the query.

2. **OIDC `email_verified` expectation when matching email-based grants**
   - *Risk*: Matching `document_shares` or workspace invites by
     case-insensitive `email` could allow privilege escalation if an identity
     provider issues unverified or user-editable email claims.
   - *Mitigation*: Email-based grant matching is strictly scoped within the
     caller's verified `org_id` tenant boundary and requires verified email
     claims (`email_verified` must not be `false`; deployments with untrusted
     self-asserted emails must verify emails in the IdP before issuing tokens).
     Once a user signs in, matching by immutable `(org_id, user_id)` takes
     precedence and `org_members` records canonical identity metadata.

3. **Owner/org-admin override and sample-document `'org'` invariant**
   - *Risk*: Private drafts and owner-only delete guardrails could leave
     orphaned documents when an employee leaves the organization, or
     inadvertently hide the built-in onboarding sample document
     (`is_sample = 1`).
   - *Mitigation*: Org admins (`org:manage`) and platform admins
     (`platform:manage`) retain explicit override access to view, reassign, or
     delete any document or workspace in their scope, preventing orphaned data.
     Sample documents enforce an explicit `'org'` visibility invariant (never
     `'private'`, never assigned to a `'restricted'` workspace) in both service
     validation and SQL constraints so onboarding works for every org member.

4. **SQLite migration hygiene for `ask_threads` and `analysis_edit_commands` table rebuilds**
   - *Risk*: Existing databases enforce `UNIQUE(analysis_id)` inline on
     `ask_threads` and `CHECK(...)` constraints on `analysis_edit_commands`.
     SQLite cannot drop an inline `UNIQUE` constraint via `ALTER TABLE`, and a
     naive table rebuild while `PRAGMA foreign_keys = ON` triggers
     `ON DELETE CASCADE` deletions on child rows (`ask_messages`) or drops
     indexes and triggers.
   - *Mitigation*: Every table rebuild in `persistence/database.py:init_db()`
     must be idempotent, inspect live schema metadata before running, toggle
     `PRAGMA foreign_keys = OFF` outside the rebuild transaction, copy rows
     into a temporary table (`ask_threads_new` with
     `UNIQUE(analysis_id, org_id, user_id)`), swap tables, recreate indexes and
     triggers, re-enable `PRAGMA foreign_keys = ON`, and verify
     `PRAGMA foreign_key_check` returns zero rows — covered by automated
     upgrade tests against pre-0.8.0 database fixtures.

### Neutral

- **Cross-org B2B guest sharing and expiring links deferred**: Inviting
  external tenants across `org_id` boundaries and issuing unauthenticated or
  time-limited read-only share URLs are explicitly out of scope for this ADR
  and deferred to a future decision once intra-tenant collaboration stabilizes.
- **Unchanged architecture tests**: `tests/test_architecture.py` continues to
  forbid `api/` imports of `persistence/` or `infra/`; `AccessPolicyMiddleware`
  depends only on `domain/ports.py:ResourceAccessResolver` via `AppState`.

## Alternatives Considered

### Alternative 1: External ReBAC engine (OpenFGA / SpiceDB / Zanzibar)

- **Pros**: Standardized relationship-tuple graph model (`check`, `expand`,
  `list-objects`), battle-tested for deep transitive hierarchies (folders
  within folders, nested groups, cross-org delegations).
- **Cons**: Adds a mandatory external stateful service to deploy, secure, and
  back up — eroding Docling Studio's lightweight single-container / SQLite
  deployment story. Requires dual-write synchronization between SQLite rows and
  external tuples, and complicates SQL list pagination (`GET /api/documents`,
  `/mcp` listings) with check-then-filter round trips or reverse-index fan-out.
- **Why rejected**: Docling Studio's intra-tenant model is intentionally flat
  (`org -> workspace -> document -> direct user/email share`) and maps cleanly
  to indexed relational joins in the existing database with transactional
  consistency and zero extra infrastructure.

### Alternative 2: Explicit ACL / `user_id` / `workspace_id` parameters threaded through all 18 services

- **Pros**: Makes caller identity, workspace scope, and ACL inputs explicit in
  every service and repository signature for static type checking.
- **Cons**: Reintroduces the same ~170-file signature churn and pass-through
  plumbing across 18 services and 35+ test suites that `ADR-002` explicitly
  eliminated, and remains incompatible with MCP SDK tool handler signatures on
  `/mcp`.
- **Why rejected**: Breaks the hexagonal purity and unified REST + `/mcp`
  boundary design adopted in `ADR-002`.

### Alternative 3: Managing per-document and workspace grants exclusively as IdP roles/groups

- **Pros**: Keeps all role and group state in the external OIDC identity
  provider (Zitadel, Keycloak, Okta, Entra ID) with fewer SQL tables in
  Docling Studio.
- **Cons**: Prevents non-IAM-admin users from sharing a draft document or
  creating a team workspace without IT intervention; causes JWT bloat and
  stale-claim windows as per-document groups multiply; forces vendor-specific
  IdP admin API integrations to list teammates or mutate groups.
- **Why rejected**: Self-service sharing and workspace management inside the
  application, across any standard OIDC provider, is a core collaboration
  requirement.

## References

- [ADR-001: Graph visualization library for the Neo4j graph view](ADR-001-graph-visualization-library.md)
- [ADR-002: Pure ASGI middleware and ContextVar for multi-tenancy](ADR-002-asgi-middleware-and-contextvar-tenancy.md)
- [Backend architecture](../../architecture.md)
- [ADR guide](../adr-guide.md)
