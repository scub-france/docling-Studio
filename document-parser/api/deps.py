"""Shared FastAPI dependencies, resolved from the typed `AppState` container.

Each accessor narrows one optional slot of `api.state.AppState` and raises the
status that endpoint documents when the subsystem is not wired — so routers
receive a non-optional service and never touch `app.state` themselves.
"""

from __future__ import annotations

import hmac
import inspect
from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, Header, HTTPException, Query, Request

from api.state import AppState, get_app_state, require
from domain.access_context import current_access_scope
from domain.authorization import (
    SETTINGS_LOCKED_MESSAGE,
    STORES_READ_ONLY_MESSAGE,
    AccessScope,
    Action,
    LocalAuthorizer,
    Permission,
    Resource,
)
from domain.identity import Principal, RequestCredentials
from domain.ports import (
    CurrentAnalysisReader,
    OrgMemberRepository,
    ResourceTarget,
    ResourceTargetKind,
)
from services.analysis_edit_service import AnalysisEditService
from services.analysis_service import AnalysisService
from services.api_key_service import ApiKeyService
from services.app_config_service import AppConfigService
from services.ask_service import AskService
from services.chunk_push_service import ChunkPushService
from services.chunk_service import ChunkService
from services.document_service import DocumentService
from services.document_share_service import DocumentShareService
from services.document_tree_service import DocumentTreeService
from services.export_service import ExportService
from services.graph_service import GraphService
from services.group_service import GroupService
from services.ingestion_service import IngestionService
from services.library_service import LibraryService
from services.mcp_config_service import McpConfigService
from services.page_review_service import PageReviewService
from services.preview_service import PreviewService
from services.sample_document_service import SampleDocumentService
from services.share_link_service import ShareLinkService
from services.store_service import StoreService
from services.version_service import VersionService
from services.workspace_service import WorkspaceService

if TYPE_CHECKING:
    from domain.ports import Authorizer

# `?analysisId=` on a document route: the analysis to read, or None for the
# document's current one.
AnalysisIdQuery = Annotated[str | None, Query(alias="analysisId")]

AppStateDep = Annotated[AppState, Depends(get_app_state)]

# Said when a write to the runtime settings lacks the admin token (#466).
SETTINGS_LOCKED = SETTINGS_LOCKED_MESSAGE

# Said when a store is changed on a deployment that allows no configuration.
STORES_READ_ONLY = STORES_READ_ONLY_MESSAGE


def _resolve_authorizer(state: AppState) -> Authorizer:
    """Return the wired `Authorizer`, falling back to `LocalAuthorizer` for partial test state."""
    if state.authorizer is not None:
        return state.authorizer
    return LocalAuthorizer(
        read_only=state.read_only,
        admin_token_configured=bool(state.admin_token),
    )


def _is_admin_token_valid(state: AppState, admin_token: str | None) -> bool:
    expected = state.admin_token
    if not expected or admin_token is None:
        return False
    return hmac.compare_digest(admin_token.encode(), expected.encode())


def get_optional_app_state(request: Request) -> AppState:
    """Resolve `AppState` (honoring `get_app_state` overrides) or a bare default before boot."""
    override = request.app.dependency_overrides.get(get_app_state)
    if override is not None:
        return override()
    return getattr(request.app.state, "container", None) or AppState()


OptionalAppStateDep = Annotated[AppState, Depends(get_optional_app_state)]


def _extract_bearer_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization")
    if not auth_header:
        return None
    scheme, sep, credentials = auth_header.strip().partition(" ")
    if not sep or scheme.lower() != "bearer":
        return None
    token = credentials.strip()
    return token or None


def _extract_request_credentials(request: Request) -> RequestCredentials:
    return RequestCredentials(
        bearer_token=_extract_bearer_token(request),
        headers=dict(request.headers),
    )


# Every FastAPI route requires verified credentials while an authenticator or
# token verifier is wired (`AUTH_MODE=oidc` / `fake-oidc`):
# `require_authenticated_caller` is an app-level dependency installed by
# `main.create_app`, so a route added later is protected without opting in.
# The only exceptions are endpoints explicitly marked with `public_endpoint`
# — keep that set short and justify every entry (the full list is pinned by
# `tests/test_api_auth_enforcement.py`):
#
# * `GET /api/health` — liveness/readiness probes (compose, Kubernetes, nginx)
#   and the SPA's capability bootstrap, which run before any login.
# * `GET /api/auth/config` — the login screen reads it to learn the issuer,
#   client id and scopes; it cannot need the token it helps obtain.
# * `/api/fake-oidc/*` — the dev identity provider itself (discovery, JWKS,
#   persona picker, authorize, token, logout; userinfo checks its own token).
#   Its router is only mounted when `AUTH_MODE=fake-oidc`; in `oidc` mode
#   those paths do not exist (404).
#
# The marker sits on the endpoint callable rather than on a path list because
# FastAPI resolves included routers lazily and hands dependencies the router's
# own route (whose path lacks the include prefix).
#
# The MCP transport (`/mcp`) is a plain Starlette route, not a FastAPI route,
# so this dependency never wraps it.
_PUBLIC_ENDPOINT_ATTR = "__docling_public_endpoint__"
_AUTHENTICATED_ONLY_ENDPOINT_ATTR = "__docling_authenticated_only_endpoint__"
_REQUIRED_PERMISSION_ATTR = "__docling_required_permission__"


def public_endpoint[F: Callable[..., Any]](endpoint: F) -> F:
    """Mark `endpoint` as reachable without authentication (see the allow-list above)."""
    setattr(endpoint, _PUBLIC_ENDPOINT_ATTR, True)
    return endpoint


def is_public_endpoint(endpoint: object) -> bool:
    """True when `endpoint` (or its unwrapped callable) was marked with `public_endpoint`."""
    if endpoint is None:
        return False
    if getattr(endpoint, _PUBLIC_ENDPOINT_ATTR, False):
        return True
    unwrapped = inspect.unwrap(endpoint) if callable(endpoint) else None
    return bool(unwrapped is not None and getattr(unwrapped, _PUBLIC_ENDPOINT_ATTR, False))


def authenticated_only_endpoint[F: Callable[..., Any]](endpoint: F) -> F:
    """Mark `endpoint` as requiring authentication only (no specific RBAC permission)."""
    setattr(endpoint, _AUTHENTICATED_ONLY_ENDPOINT_ATTR, True)
    return endpoint


def is_authenticated_only_endpoint(endpoint: object) -> bool:
    """True when `endpoint` (or its unwrapped callable) was marked `authenticated_only_endpoint`."""
    if endpoint is None:
        return False
    if getattr(endpoint, _AUTHENTICATED_ONLY_ENDPOINT_ATTR, False):
        return True
    unwrapped = inspect.unwrap(endpoint) if callable(endpoint) else None
    return bool(
        unwrapped is not None and getattr(unwrapped, _AUTHENTICATED_ONLY_ENDPOINT_ATTR, False)
    )


def get_required_permission(dependency: object) -> Permission | None:
    """Return the `Permission` stamped on a `require_permission(...)` dependency, if any."""
    if dependency is None:
        return None
    perm = getattr(dependency, _REQUIRED_PERMISSION_ATTR, None)
    if isinstance(perm, Permission):
        return perm
    if callable(dependency):
        unwrapped = inspect.unwrap(dependency)
        perm = getattr(unwrapped, _REQUIRED_PERMISSION_ATTR, None)
        if isinstance(perm, Permission):
            return perm
    inner = getattr(dependency, "dependency", None)
    if inner is not None and inner is not dependency:
        return get_required_permission(inner)
    return None


async def _verify_principal(request: Request, state: AppState) -> Principal:
    if state.request_authenticator is None and state.token_verifier is None:
        return Principal.system_default()
    cached = getattr(request.state, "principal", None)
    if isinstance(cached, Principal):
        return cached
    if state.request_authenticator is not None:
        credentials = _extract_request_credentials(request)
        principal = await state.request_authenticator.authenticate(credentials)
    else:
        assert state.token_verifier is not None
        principal = await state.token_verifier.verify_token(_extract_bearer_token(request))
    request.state.principal = principal
    return principal


async def require_authenticated_caller(request: Request, state: OptionalAppStateDep) -> None:
    """App-wide guard: every FastAPI route needs a verified principal unless allow-listed.

    A no-op when no authenticator is wired (unwired test app), and delegates to
    `DisabledRequestAuthenticator` / `DisabledTokenVerifier` in `AUTH_MODE=disabled`
    which answers every route as the system principal. The verified principal is
    cached on `request.state`, so `CurrentPrincipalDep` does not verify twice.
    """
    if state.request_authenticator is None and state.token_verifier is None:
        return
    if is_public_endpoint(getattr(request.scope.get("route"), "endpoint", None)):
        return
    await _verify_principal(request, state)


async def get_current_principal(request: Request, state: AppStateDep) -> Principal:
    """Resolve the caller's `Principal` from request credentials, or system default when unwired."""
    return await _verify_principal(request, state)


CurrentPrincipalDep = Annotated[Principal, Depends(get_current_principal)]


async def get_access_scope(
    request: Request,
    state: AppStateDep,
    admin_token: Annotated[str | None, Header(alias="X-Admin-Token")] = None,
) -> AccessScope:
    """Resolve the caller's `AccessScope` for this request via middleware or fallback `Authorizer`."""
    cached = getattr(request.state, "access_scope", None)
    if isinstance(cached, AccessScope):
        return cached
    bound = current_access_scope()
    if (
        bound is not None
        and state.request_authenticator is None
        and state.token_verifier is None
        and state.authorizer is None
        and not state.admin_token
        and not state.read_only
    ):
        request.state.access_scope = bound
        return bound
    principal = await _verify_principal(request, state)
    authorizer = _resolve_authorizer(state)
    scope = authorizer.resolve_scope(
        principal,
        admin_token_valid=_is_admin_token_valid(state, admin_token),
    )
    request.state.access_scope = scope
    return scope


CurrentAccessScopeDep = Annotated[AccessScope, Depends(get_access_scope)]
CurrentAccessContextDep = CurrentAccessScopeDep


def require_permission(action: Action, resource: Resource) -> Callable[..., Any]:
    """Build a FastAPI dependency that enforces `(action, resource)` and returns `AccessScope`."""
    required = Permission(resource, action)

    async def _require_permission(
        scope: CurrentAccessScopeDep,
        state: AppStateDep,
    ) -> AccessScope:
        _resolve_authorizer(state).authorize(scope, action, resource)
        return scope

    _require_permission.__name__ = f"require_{resource.value}_{action.value}"
    setattr(_require_permission, _REQUIRED_PERMISSION_ATTR, required)
    return _require_permission


RequirePermission = require_permission


async def is_settings_admin(scope: CurrentAccessScopeDep) -> bool:
    """Whether the caller may manage runtime settings (`settings:manage`)."""
    return scope.can(Action.MANAGE, Resource.SETTINGS)


SettingsAdminDep = Annotated[bool, Depends(is_settings_admin)]

require_settings_admin = require_permission(Action.MANAGE, Resource.SETTINGS)
require_store_admin = require_permission(Action.MANAGE, Resource.STORE)


def get_document_service(state: AppStateDep) -> DocumentService:
    return require(state.document_service, detail="Document service not available")


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]


def get_current_analysis(state: AppStateDep) -> CurrentAnalysisReader:
    return require(state.current_analysis, detail="Current analysis service not available")


CurrentAnalysisDep = Annotated[CurrentAnalysisReader, Depends(get_current_analysis)]


def get_preview_service(state: AppStateDep) -> PreviewService:
    return require(state.preview_service, detail="Preview service not available")


PreviewServiceDep = Annotated[PreviewService, Depends(get_preview_service)]


def get_analysis_service(state: AppStateDep) -> AnalysisService:
    return require(state.analysis_service, detail="Analysis service not available")


AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]


def ensure_analysis_editor_enabled(state: AppState) -> None:
    """Hide every editor surface while the analysis editor is switched off."""
    if not state.analysis_editor_enabled:
        raise HTTPException(status_code=404, detail="Analysis editor is disabled")


def get_analysis_edit_service(state: AppStateDep) -> AnalysisEditService:
    ensure_analysis_editor_enabled(state)
    return require(state.analysis_edit_service, detail="Analysis editor not available")


AnalysisEditServiceDep = Annotated[AnalysisEditService, Depends(get_analysis_edit_service)]


def get_library_service(state: AppStateDep) -> LibraryService:
    return require(state.library_service, detail="Library service not available")


LibraryServiceDep = Annotated[LibraryService, Depends(get_library_service)]


def get_page_review_service(state: AppStateDep) -> PageReviewService:
    return require(state.page_review_service, detail="Page review service not available")


PageReviewServiceDep = Annotated[PageReviewService, Depends(get_page_review_service)]


def get_sample_document_service(state: AppStateDep) -> SampleDocumentService:
    """Switched off, the sample has no route at all."""
    if not state.sample_document_enabled:
        raise HTTPException(status_code=404, detail="Sample document is disabled")
    return require(state.sample_document_service, detail="Sample document not available")


SampleDocumentServiceDep = Annotated[SampleDocumentService, Depends(get_sample_document_service)]


def get_store_service(state: AppStateDep) -> StoreService:
    return require(state.store_service, detail="Store service not available")


StoreServiceDep = Annotated[StoreService, Depends(get_store_service)]


def get_chunk_service(state: AppStateDep) -> ChunkService:
    return require(state.chunk_service, detail="Chunk service not available")


ChunkServiceDep = Annotated[ChunkService, Depends(get_chunk_service)]


def get_chunk_push_service(state: AppStateDep) -> ChunkPushService:
    return require(state.chunk_push_service, detail="Chunk push service not available")


ChunkPushServiceDep = Annotated[ChunkPushService, Depends(get_chunk_push_service)]


def get_document_tree_service(state: AppStateDep) -> DocumentTreeService:
    return require(state.document_tree_service, detail="Document tree service not available")


DocumentTreeServiceDep = Annotated[DocumentTreeService, Depends(get_document_tree_service)]


def get_version_service(state: AppStateDep) -> VersionService:
    return require(state.version_service, detail="Version service not available")


VersionServiceDep = Annotated[VersionService, Depends(get_version_service)]


def get_ingestion_service(state: AppStateDep) -> IngestionService:
    return require(
        state.ingestion_service,
        detail="Ingestion not available (EMBEDDING_URL and OPENSEARCH_URL required)",
    )


IngestionServiceDep = Annotated[IngestionService, Depends(get_ingestion_service)]


def get_graph_service(state: AppStateDep) -> GraphService:
    return require(state.graph_service, detail="GraphService not wired", status_code=500)


GraphServiceDep = Annotated[GraphService, Depends(get_graph_service)]


def get_export_service(state: AppStateDep) -> ExportService:
    return require(state.export_service, detail="Export service not available")


ExportServiceDep = Annotated[ExportService, Depends(get_export_service)]


def get_ask_service(state: AppStateDep) -> AskService:
    return require(state.ask_service, detail="Ask service not available")


AskServiceDep = Annotated[AskService, Depends(get_ask_service)]


def get_app_config_service(state: AppStateDep) -> AppConfigService:
    return require(state.app_config_service, detail="App config service not available")


AppConfigServiceDep = Annotated[AppConfigService, Depends(get_app_config_service)]


def get_mcp_config_service(state: AppStateDep) -> McpConfigService:
    return require(state.mcp_config_service, detail="MCP config service not available")


McpConfigServiceDep = Annotated[McpConfigService, Depends(get_mcp_config_service)]


def get_api_key_service(state: AppStateDep) -> ApiKeyService:
    return require(state.api_key_service, detail="API key service not available")


ApiKeyServiceDep = Annotated[ApiKeyService, Depends(get_api_key_service)]


def get_org_member_repo(state: AppStateDep) -> OrgMemberRepository:
    return require(state.org_member_repo, detail="Organization member directory not available")


OrgMemberRepositoryDep = Annotated[OrgMemberRepository, Depends(get_org_member_repo)]


def get_workspace_service(state: AppStateDep) -> WorkspaceService:
    return require(state.workspace_service, detail="Workspace service not available")


WorkspaceServiceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]


def get_document_share_service(state: AppStateDep) -> DocumentShareService:
    return require(state.document_share_service, detail="Document share service not available")


DocumentShareServiceDep = Annotated[DocumentShareService, Depends(get_document_share_service)]


def get_share_link_service(state: AppStateDep) -> ShareLinkService:
    return require(state.share_link_service, detail="Share link service not available")


ShareLinkServiceDep = Annotated[ShareLinkService, Depends(get_share_link_service)]


def get_group_service(state: AppStateDep) -> GroupService:
    return require(state.group_service, detail="Group service not available")


GroupServiceDep = Annotated[GroupService, Depends(get_group_service)]


async def authorize_document_target(
    request: Request,
    state: AppState,
    document_id: str,
    action: Action,
) -> AccessScope:
    """Resolve object-level document permissions for body-targeted routes (e.g. `POST /api/analyses`)."""
    scope = await get_access_scope(request, state)
    authorizer = _resolve_authorizer(state)
    if state.resource_access_resolver is not None:
        resolved = await state.resource_access_resolver.resolve(
            scope, ResourceTarget(ResourceTargetKind.DOCUMENT, document_id)
        )
        if not resolved.exists_or_visible:
            authorizer.authorize(scope, action, Resource.DOCUMENT)
            raise HTTPException(status_code=404, detail="Document not found")
        scope = resolved.effective_scope
        request.state.access_scope = scope
    authorizer.authorize(scope, action, Resource.DOCUMENT)
    return scope
