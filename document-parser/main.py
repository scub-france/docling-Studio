"""Docling Studio — unified FastAPI backend.

Single service providing document management (upload, CRUD), analysis
orchestration (async Docling processing), and PDF preview — all backed
by SQLite.

Conversion engine is selected via CONVERSION_ENGINE env var:
- "local"  → Docling runs in-process as a Python library (default)
- "remote" → delegates to a Docling Serve instance via HTTP

Wiring lives in `bootstrap.AppStateBuilder`, which publishes the typed
`AppState` container this module's lifespan installs on `app.state`.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.access_requests import router as access_requests_router
from api.analyses import router as analyses_router
from api.analysis_edits import router as analysis_edits_router
from api.ask import retired_router as reasoning_retired_router
from api.ask import router as ask_router
from api.auth import router as auth_router
from api.config import router as config_router
from api.deps import public_endpoint
from api.document_chunks import router as document_chunks_router
from api.document_shares import router as document_shares_router
from api.document_versions import router as document_versions_router
from api.documents import router as documents_router
from api.errors import install_error_handlers
from api.graph import router as graph_router
from api.ingestion import router as ingestion_router
from api.library import router as library_router
from api.mcp import router as mcp_router
from api.middleware import AccessPolicyMiddleware
from api.org import router as org_router
from api.page_reviews import router as page_reviews_router
from api.sample_document import router as sample_document_router
from api.schemas import HealthResponse
from api.share_links import router as share_links_router
from api.state import AppState
from api.stores import router as stores_router
from api.workspaces import router as workspaces_router
from bootstrap import AppStateBuilder
from bootstrap.factories import build_fake_oidc_provider
from bootstrap.mcp_mount import mount_mcp_server
from infra.auth import create_fake_oidc_router
from infra.body_limit import BodySizeLimitMiddleware
from infra.host_guard import ApiHostGuardMiddleware, is_host_check_on, log_host_check
from infra.rate_limiter import RateLimiterMiddleware
from infra.settings import settings
from persistence.database import probe_database

if TYPE_CHECKING:
    from infra.auth import FakeOidcProvider
    from infra.settings import Settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

# Body ceiling of `POST /api/analyses/import`. Page images embedded as base64
# make a Docling JSON large; nginx bounds every `/api` body before this.
MAX_IMPORT_SIZE_MB = 200
_UNSET = object()


def create_app(active_settings: Settings | None = None) -> FastAPI:
    """Construct the FastAPI application, wiring middlewares, routers, and lifespan."""
    boot_settings = active_settings if active_settings is not None else settings
    fake_oidc_provider = build_fake_oidc_provider(boot_settings)
    mcp_mounted = None

    @asynccontextmanager
    async def _app_lifespan(target_app: FastAPI) -> AsyncIterator[None]:
        current_settings = active_settings if active_settings is not None else settings
        previous_container = getattr(target_app.state, "container", _UNSET)
        initial_route_count = len(target_app.router.routes)

        shared_provider = (
            fake_oidc_provider
            if fake_oidc_provider is not None and current_settings.auth_mode == "fake-oidc"
            else None
        )

        builder = AppStateBuilder(
            publish=lambda state: setattr(target_app.state, "container", state),
            mcp_server=mcp_mounted,
            fake_oidc_provider=shared_provider,
            app_settings=current_settings,
        )
        state = await builder.build()

        if (
            current_settings.auth_mode == "fake-oidc"
            and shared_provider is None
            and builder.fake_oidc_provider is not None
        ):
            target_app.include_router(
                _public_fake_oidc_router(builder.fake_oidc_provider),
                prefix="/api/fake-oidc",
            )

        # Mounted conditionally: without an ingestion service every route would
        # 503, so the surface stays out of OpenAPI entirely.
        if state.ingestion_service is not None:
            target_app.include_router(ingestion_router)
            logger.info("Ingestion router mounted")

        async with AsyncExitStack() as stack:
            # The MCP streamable-HTTP transport needs its session manager running
            # for the lifetime of the app. It is created at import time (see the
            # `mount_mcp_server` call below) because the ASGI route must exist
            # before the first request; entering it here is what starts it.
            if mcp_mounted is not None:
                await stack.enter_async_context(mcp_mounted.session)
            try:
                yield
            finally:
                await builder.aclose()
                # Drain both backend pools (#279). `close_driver` drains the Neo4j
                # pool (every (uri, user) entry, not just the env-based one); the
                # OpenSearch pool is drained explicitly.
                from infra.neo4j import close_driver
                from infra.opensearch_pool import get_pool as get_opensearch_pool

                await close_driver()
                await get_opensearch_pool().close_all()
                del target_app.router.routes[initial_route_count:]
                if previous_container is _UNSET:
                    if hasattr(target_app.state, "container"):
                        delattr(target_app.state, "container")
                else:
                    target_app.state.container = previous_container

    target_app = FastAPI(
        title="Docling Studio",
        description="Document analysis studio powered by Docling",
        lifespan=_app_lifespan,
    )
    # Service and domain errors become HTTP answers here, for every router.
    install_error_handlers(target_app)

    # Middlewares run outermost-last-added: the Host check, then the rate limiter,
    # then CORS, then centralized `/api/*` RBAC & `AccessScope` binding (inside
    # CORS so 401/403 answers carry CORS headers, and outside the import body
    # limit so unauthorized uploads are refused before buffering), then the import
    # body limit.
    target_app.add_middleware(
        BodySizeLimitMiddleware,
        path="/api/analyses/import",  # `import_analysis` in api/analyses.py
        max_bytes=MAX_IMPORT_SIZE_MB * 1024 * 1024,
        detail=f"Docling JSON too large (max {MAX_IMPORT_SIZE_MB} MB)",
    )
    target_app.add_middleware(AccessPolicyMiddleware)
    target_app.add_middleware(
        CORSMiddleware,
        allow_origins=boot_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "Range",
            "X-Admin-Token",
            "X-API-Key",
            "X-Docling-Workspace",
            # MCP streamable HTTP: browser-based MCP clients send these on
            # `/mcp` and must read the session id and the OAuth challenge back.
            "Mcp-Session-Id",
            "Mcp-Protocol-Version",
            "Last-Event-ID",
        ],
        expose_headers=[
            "Accept-Ranges",
            "Content-Range",
            "Content-Length",
            "Content-Disposition",
            "WWW-Authenticate",
            "Mcp-Session-Id",
        ],
    )
    if boot_settings.rate_limit_rpm > 0:
        target_app.add_middleware(
            RateLimiterMiddleware,
            requests_per_window=boot_settings.rate_limit_rpm,
            window_seconds=60,
        )
    # Outermost: a request for a foreign Host is refused before it counts
    # against the rate limit or reaches a route.
    if is_host_check_on(boot_settings.api_allowed_hosts):
        target_app.add_middleware(
            ApiHostGuardMiddleware,
            allowed_hosts=boot_settings.api_allowed_hosts,
        )
    if active_settings is None:
        log_host_check(boot_settings.api_allowed_hosts)

    target_app.include_router(auth_router)
    target_app.include_router(org_router)
    target_app.include_router(workspaces_router)
    if fake_oidc_provider is not None:
        target_app.include_router(
            _public_fake_oidc_router(fake_oidc_provider),
            prefix="/api/fake-oidc",
        )
    # Before the documents router: its `/{doc_id}` would take `/analysis-overview`.
    target_app.include_router(library_router)
    target_app.include_router(documents_router)
    target_app.include_router(document_shares_router)
    target_app.include_router(share_links_router)
    target_app.include_router(access_requests_router)
    target_app.include_router(sample_document_router)
    target_app.include_router(document_chunks_router)
    target_app.include_router(analyses_router)
    target_app.include_router(analysis_edits_router)
    target_app.include_router(page_reviews_router)
    target_app.include_router(stores_router)
    # Document versions (#267) — workspace History timeline.
    target_app.include_router(document_versions_router)
    # Graph view — mounted regardless; individual requests 503 if Neo4j is absent.
    target_app.include_router(graph_router)
    # Ask (#462): a question about an analysis, answered as a stream.
    target_app.include_router(ask_router)
    target_app.include_router(reasoning_retired_router)
    # Runtime config (#317, #364) — admin panel read/write over the knobs of the
    # model that writes Ask's answers, and the MCP ones.
    target_app.include_router(config_router)
    # What the MCP transport publishes (#364) — answers even when it is off.
    target_app.include_router(mcp_router)

    # MCP document server (read-only agent surface) — mounted at import time so
    # the ASGI route and its session manager exist before the first request; the
    # lifespan above enters its session and hands the server to the builder, which
    # describes it to the admin panel. `None` when MCP_ENABLED is off, in which
    # case nothing is mounted at all.
    if boot_settings.mcp_enabled:
        mcp_mounted = mount_mcp_server(target_app)

    @target_app.get("/api/health", response_model=HealthResponse)
    @public_endpoint
    async def health() -> HealthResponse:
        """Health check endpoint — verifies database connectivity."""
        db_status = await _probe_database()
        effective = active_settings if active_settings is not None else settings

        # Tolerates a missing container: the app is importable (and this endpoint
        # answerable) before lifespan has run, which is how the API tests mount it.
        state: AppState = getattr(target_app.state, "container", None) or AppState()
        ask_level = state.ask_service.level if state.ask_service is not None else "off"
        return HealthResponse(
            status="ok" if db_status == "ok" else "degraded",
            version=effective.app_version,
            engine=effective.conversion_engine,
            deployment_mode=effective.deployment_mode,
            database=db_status,
            max_page_count=effective.max_page_count if effective.max_page_count > 0 else None,
            max_file_size_mb=(
                effective.max_file_size_mb if effective.max_file_size_mb > 0 else None
            ),
            max_paste_image_size_mb=(
                effective.max_paste_image_size_mb if effective.max_paste_image_size_mb > 0 else None
            ),
            paste_allowed_image_types=effective.paste_allowed_image_types,
            ingestion_available=state.ingestion_service is not None,
            ask_level=ask_level,
            ask_remote=_ask_remote_provider(state),
            settings_protected=bool(state.admin_token) and effective.auth_mode == "disabled",
            ask_mode=effective.ask_mode,
            # 0.6.1 — Surface flags (#257).
            studio_mode_enabled=effective.studio_mode_enabled,
            rag_pipeline_enabled=effective.rag_pipeline_enabled,
            # 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257).
            inspect_mode_enabled=effective.inspect_mode_enabled,
            linked_mode_enabled=effective.linked_mode_enabled,
            analysis_editor_enabled=effective.analysis_editor_enabled,
            sample_document_enabled=effective.sample_document_enabled,
        )

    return target_app


def _public_fake_oidc_router(provider: FakeOidcProvider) -> APIRouter:
    """The dev identity provider's router, every endpoint marked public: it is the login."""
    router = create_fake_oidc_router(provider)
    for route in router.routes:
        public_endpoint(route.endpoint)  # type: ignore[attr-defined]
    return router


def _ask_remote_provider(state: AppState) -> str | None:
    """Who Ask sends what it reads to, or None when its model is local."""
    provider = getattr(state.ask_service, "remote_provider", None)
    return provider if isinstance(provider, str) else None


async def _probe_database() -> str:
    """`"ok"` when the database answers a trivial query, else `"error"`."""
    db_status = "ok"
    try:
        await probe_database()
    except Exception:
        db_status = "error"
        logger.warning("Health check: database unreachable", exc_info=True)
    return db_status


app = create_app()
lifespan = app.router.lifespan_context
