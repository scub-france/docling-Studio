"""Shared FastAPI dependencies, resolved from the typed `AppState` container.

Each accessor narrows one optional slot of `api.state.AppState` and raises the
status that endpoint documents when the subsystem is not wired — so routers
receive a non-optional service and never touch `app.state` themselves.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request

from api.state import AppState, get_app_state, require
from domain.feature_flags import FlagEvaluationContext
from domain.identity import AuthenticationError, Principal
from domain.ports import CurrentAnalysisReader
from services.analysis_edit_service import AnalysisEditService
from services.analysis_service import AnalysisService
from services.app_config_service import AppConfigService
from services.chunk_push_service import ChunkPushService
from services.chunk_service import ChunkService
from services.document_service import DocumentService
from services.document_tree_service import DocumentTreeService
from services.export_service import ExportService
from services.feature_flag_admin_service import FeatureFlagAdminService
from services.feature_flag_service import FeatureFlagService
from services.google_drive_service import GoogleDriveService
from services.graph_service import GraphService
from services.ingestion_service import IngestionService
from services.mcp_config_service import McpConfigService
from services.preview_service import PreviewService
from services.reasoning_service import ReasoningService
from services.store_service import StoreService
from services.version_service import VersionService

AppStateDep = Annotated[AppState, Depends(get_app_state)]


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


# Every FastAPI route requires a verified Bearer token while a token verifier is
# wired (`AUTH_MODE=oidc` / `fake-oidc`): `require_authenticated_caller` is an
# app-level dependency installed by `main.create_app`, so a route added later is
# protected without opting in. The only exceptions are endpoints explicitly
# marked with `public_endpoint` — keep that set short and justify every entry
# (the full list is pinned by `tests/test_api_auth_enforcement.py`):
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
# The MCP transport (`/mcp`) and its `/.well-known/*` metadata are plain
# Starlette routes, not FastAPI routes, so this dependency never wraps them;
# `/mcp` keeps its own `BearerGuard` (`MCP_AUTH_MODE`).
_PUBLIC_ENDPOINT_ATTR = "__docling_public_endpoint__"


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


async def _verify_principal(request: Request, state: AppState) -> Principal:
    if state.token_verifier is None:
        return Principal.system_default()
    cached = getattr(request.state, "principal", None)
    if isinstance(cached, Principal):
        return cached
    token = _extract_bearer_token(request)
    try:
        principal = await state.token_verifier.verify_token(token)
    except AuthenticationError as exc:
        headers = {"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None
        raise HTTPException(
            status_code=exc.http_status,
            detail=str(exc),
            headers=headers,
        ) from exc
    request.state.principal = principal
    return principal


async def require_authenticated_caller(request: Request, state: OptionalAppStateDep) -> None:
    """App-wide guard: every FastAPI route needs a verified principal unless allow-listed.

    A no-op when no token verifier is wired (`AUTH_MODE=disabled`), so that mode
    keeps answering every route as the system principal. The verified principal
    is cached on `request.state`, so `CurrentPrincipalDep` does not verify twice.
    """
    if state.token_verifier is None:
        return
    if is_public_endpoint(getattr(request.scope.get("route"), "endpoint", None)):
        return
    await _verify_principal(request, state)


async def get_current_principal(request: Request, state: AppStateDep) -> Principal:
    """Resolve the caller's `Principal` from the Bearer token, or system default when unwired."""
    return await _verify_principal(request, state)


CurrentPrincipalDep = Annotated[Principal, Depends(get_current_principal)]


def get_flag_context(
    principal: CurrentPrincipalDep,
    state: AppStateDep,
) -> FlagEvaluationContext:
    """Build a verified tenant-scoped `FlagEvaluationContext` from `principal`."""
    return FlagEvaluationContext.from_principal(
        principal,
        deployment_mode=state.deployment_mode,
    )


FlagContextDep = Annotated[FlagEvaluationContext, Depends(get_flag_context)]


def get_feature_flag_service(state: AppStateDep) -> FeatureFlagService:
    return require(state.feature_flag_service, detail="Feature flag service not available")


FeatureFlagServiceDep = Annotated[FeatureFlagService, Depends(get_feature_flag_service)]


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


def _resolve_flag_context(
    state: AppState,
    flag_ctx: FlagEvaluationContext | None,
) -> FlagEvaluationContext:
    if flag_ctx is not None:
        return flag_ctx
    return FlagEvaluationContext.from_principal(
        Principal.system_default(),
        deployment_mode=state.deployment_mode,
    )


def ensure_flag_enabled(
    state: AppState,
    flag_ctx: FlagEvaluationContext | None,
    flag_key: str,
    *,
    detail: str,
    status_code: int = 404,
) -> None:
    """Enforce that `flag_key` is enabled by policy for `flag_ctx` when OpenFeature is wired.

    No-op when `state.feature_flag_service is None` so standalone unit-test
    routers with partial `AppState` containers keep their default behavior.
    Uses `is_policy_enabled` so capability-backed flags (`graph.view`,
    `ingestion.enabled`, `ask.reasoning`) raise 404 only when disabled by
    policy/precondition and let unwired runtime infrastructure raise its 503.
    """
    if state.feature_flag_service is None:
        return
    resolved_ctx = _resolve_flag_context(state, flag_ctx)
    if not state.feature_flag_service.is_policy_enabled(flag_key, resolved_ctx):
        raise HTTPException(status_code=status_code, detail=detail)


def ensure_reasoning_enabled(
    state: AppState,
    flag_ctx: FlagEvaluationContext | None = None,
) -> None:
    """Enforce `ask.reasoning` policy while preserving legacy `ASK_MODE=hidden` behavior."""
    if state.feature_flag_service is None:
        return
    resolved_ctx = _resolve_flag_context(state, flag_ctx)
    if not state.feature_flag_service.is_reasoning_policy_enabled(resolved_ctx):
        raise HTTPException(status_code=404, detail="Reasoning is disabled")


def ensure_analysis_editor_enabled(
    state: AppState,
    flag_ctx: FlagEvaluationContext | None = None,
) -> None:
    """Hide every editor surface while the analysis editor is switched off."""
    if state.feature_flag_service is not None:
        resolved_ctx = _resolve_flag_context(state, flag_ctx)
        enabled = state.feature_flag_service.is_enabled("analysis.editor", resolved_ctx)
    else:
        enabled = state.analysis_editor_enabled
    if not enabled:
        raise HTTPException(status_code=404, detail="Analysis editor is disabled")


def get_analysis_edit_service(
    state: AppStateDep,
    flag_ctx: FlagContextDep,
) -> AnalysisEditService:
    ensure_analysis_editor_enabled(state, flag_ctx)
    return require(state.analysis_edit_service, detail="Analysis editor not available")


AnalysisEditServiceDep = Annotated[AnalysisEditService, Depends(get_analysis_edit_service)]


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


def get_reasoning_service(state: AppStateDep) -> ReasoningService:
    return require(state.reasoning_service, detail="ReasoningService not wired", status_code=500)


ReasoningServiceDep = Annotated[ReasoningService, Depends(get_reasoning_service)]


def get_app_config_service(state: AppStateDep) -> AppConfigService:
    return require(state.app_config_service, detail="App config service not available")


AppConfigServiceDep = Annotated[AppConfigService, Depends(get_app_config_service)]


def get_mcp_config_service(state: AppStateDep) -> McpConfigService:
    return require(state.mcp_config_service, detail="MCP config service not available")


McpConfigServiceDep = Annotated[McpConfigService, Depends(get_mcp_config_service)]


def ensure_google_drive_enabled(
    state: AppState,
    flag_ctx: FlagEvaluationContext | None = None,
) -> None:
    """Enforce OpenFeature `integrations.google_drive` (and its preconditions/capabilities)."""
    if state.feature_flag_service is not None:
        resolved_ctx = (
            flag_ctx
            if flag_ctx is not None
            else FlagEvaluationContext.from_principal(
                Principal.system_default(),
                deployment_mode=state.deployment_mode,
            )
        )
        if not state.feature_flag_service.is_enabled("integrations.google_drive", resolved_ctx):
            raise HTTPException(status_code=404, detail="Google Drive integration is disabled")


def get_google_drive_service(
    state: AppStateDep,
    flag_ctx: FlagContextDep,
) -> GoogleDriveService:
    ensure_google_drive_enabled(state, flag_ctx)
    return require(
        state.google_drive_service,
        detail="Google Drive service not available",
        status_code=503,
    )


GoogleDriveServiceDep = Annotated[GoogleDriveService, Depends(get_google_drive_service)]


def get_feature_flag_admin_service(state: AppStateDep) -> FeatureFlagAdminService:
    return require(
        state.feature_flag_admin_service,
        detail="Feature flag admin service not available",
    )


FeatureFlagAdminServiceDep = Annotated[
    FeatureFlagAdminService, Depends(get_feature_flag_admin_service)
]
