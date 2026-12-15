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

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.analyses import router as analyses_router
from api.analysis_edits import router as analysis_edits_router
from api.ask import retired_router as reasoning_retired_router
from api.ask import router as ask_router
from api.chat import router as chat_router
from api.chat_turns import router as chat_turns_router
from api.config import router as config_router
from api.deps import read_chat_level
from api.document_chunks import router as document_chunks_router
from api.document_versions import router as document_versions_router
from api.documents import router as documents_router
from api.errors import install_error_handlers
from api.graph import router as graph_router
from api.ingestion import router as ingestion_router
from api.library import router as library_router
from api.mcp import router as mcp_router
from api.page_reviews import router as page_reviews_router
from api.sample_document import router as sample_document_router
from api.schemas import HealthResponse
from api.state import AppState
from api.stores import router as stores_router
from api.tags import router as tags_router
from bootstrap import AppStateBuilder
from bootstrap.mcp_mount import mount_mcp_server
from infra.body_limit import BodySizeLimitMiddleware
from infra.host_guard import ApiHostGuardMiddleware, is_host_check_on, log_host_check
from infra.rate_limiter import RateLimiterMiddleware
from infra.settings import settings
from persistence.database import probe_database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

# Body ceiling of `POST /api/analyses/import`. Page images embedded as base64
# make a Docling JSON large; nginx bounds every `/api` body before this.
MAX_IMPORT_SIZE_MB = 200


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    builder = AppStateBuilder(
        publish=lambda state: setattr(app.state, "container", state),
        mcp_server=_mcp,
    )
    state = await builder.build()

    # Mounted conditionally: without an ingestion service every route would
    # 503, so the surface stays out of OpenAPI entirely.
    if state.ingestion_service is not None:
        app.include_router(ingestion_router)
        logger.info("Ingestion router mounted")

    async with AsyncExitStack() as stack:
        # The MCP streamable-HTTP transport needs its session manager running
        # for the lifetime of the app. It is created at import time (see the
        # `mount_mcp_server` call below) because the ASGI route must exist
        # before the first request; entering it here is what starts it.
        if _mcp is not None:
            await stack.enter_async_context(_mcp.session)
        try:
            yield
        finally:
            # Drain both backend pools (#279). `close_driver` drains the Neo4j
            # pool (every (uri, user) entry, not just the env-based one); the
            # OpenSearch pool is drained explicitly.
            from infra.neo4j import close_driver
            from infra.opensearch_pool import get_pool as get_opensearch_pool

            await close_driver()
            await get_opensearch_pool().close_all()
            # The chat turns still running stop with the process; the next
            # one finds them stored as running and marks them interrupted.
            if state.chat_turn_runner is not None:
                await state.chat_turn_runner.shutdown()


app = FastAPI(
    title="Docling Studio",
    description="Document analysis studio powered by Docling",
    lifespan=lifespan,
)
# Service and domain errors become HTTP answers here, for every router.
install_error_handlers(app)

# Middlewares run outermost-last-added: the Host check, then the rate limiter,
# then CORS, then the import body limit (inside CORS, so its 413 carries the
# CORS headers the browser needs to read it).
app.add_middleware(
    BodySizeLimitMiddleware,
    path="/api/analyses/import",  # `import_analysis` in api/analyses.py
    max_bytes=MAX_IMPORT_SIZE_MB * 1024 * 1024,
    detail=f"Docling JSON too large (max {MAX_IMPORT_SIZE_MB} MB)",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
if settings.rate_limit_rpm > 0:
    app.add_middleware(
        RateLimiterMiddleware,
        requests_per_window=settings.rate_limit_rpm,
        window_seconds=60,
    )
# Outermost: a request for a foreign Host is refused before it counts
# against the rate limit or reaches a route.
if is_host_check_on(settings.api_allowed_hosts):
    app.add_middleware(ApiHostGuardMiddleware, allowed_hosts=settings.api_allowed_hosts)
log_host_check(settings.api_allowed_hosts)

# Before the documents router: its `/{doc_id}` would take `/analysis-overview`.
app.include_router(library_router)
# Tags (#485): `/api/tags`, and fixed paths under `/api/documents`.
app.include_router(tags_router)
app.include_router(documents_router)
app.include_router(sample_document_router)
app.include_router(document_chunks_router)
app.include_router(analyses_router)
app.include_router(analysis_edits_router)
app.include_router(page_reviews_router)
app.include_router(stores_router)
# Document versions (#267) — workspace History timeline.
app.include_router(document_versions_router)
# Graph view — mounted regardless; individual requests 503 if Neo4j is absent.
app.include_router(graph_router)
# Ask (#462): a question about an analysis, answered as a stream.
app.include_router(ask_router)
app.include_router(reasoning_retired_router)
# Chat (#487): conversations over the library, and the turns asked in them.
app.include_router(chat_router)
app.include_router(chat_turns_router)
# Runtime config (#317, #364) — admin panel read/write over the knobs of the
# model that writes Ask's answers, and the MCP ones.
app.include_router(config_router)
# What the MCP transport publishes (#364) — answers even when it is off.
app.include_router(mcp_router)

# MCP document server (read-only agent surface) — mounted at import time so
# the ASGI route and its session manager exist before the first request; the
# lifespan above enters its session and hands the server to the builder, which
# describes it to the admin panel. `None` when MCP_ENABLED is off, in which
# case nothing is mounted at all.
_mcp = mount_mcp_server(app)


def _ask_remote_provider(state: AppState) -> str | None:
    """Who Ask sends what it reads to, or None when its model is local."""
    provider = getattr(state.ask_service, "remote_provider", None)
    return provider if isinstance(provider, str) else None


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Health check endpoint — verifies database connectivity."""
    db_status = await _probe_database()

    # Tolerates a missing container: the app is importable (and this endpoint
    # answerable) before lifespan has run, which is how the API tests mount it.
    state: AppState = getattr(app.state, "container", None) or AppState()
    ask_level = state.ask_service.level if state.ask_service is not None else "off"
    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        version=settings.app_version,
        engine=settings.conversion_engine,
        deployment_mode=settings.deployment_mode,
        database=db_status,
        max_page_count=settings.max_page_count if settings.max_page_count > 0 else None,
        max_file_size_mb=settings.max_file_size_mb if settings.max_file_size_mb > 0 else None,
        max_paste_image_size_mb=(
            settings.max_paste_image_size_mb if settings.max_paste_image_size_mb > 0 else None
        ),
        paste_allowed_image_types=settings.paste_allowed_image_types,
        ingestion_available=state.ingestion_service is not None,
        ask_level=ask_level,
        ask_remote=_ask_remote_provider(state),
        settings_protected=bool(state.admin_token),
        ask_mode=settings.ask_mode,
        chat_level=read_chat_level(state),
        chat_mode=settings.chat_mode,
        # 0.6.1 — Surface flags (#257).
        studio_mode_enabled=settings.studio_mode_enabled,
        rag_pipeline_enabled=settings.rag_pipeline_enabled,
        # 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257).
        inspect_mode_enabled=settings.inspect_mode_enabled,
        linked_mode_enabled=settings.linked_mode_enabled,
        analysis_editor_enabled=settings.analysis_editor_enabled,
        sample_document_enabled=settings.sample_document_enabled,
    )


async def _probe_database() -> str:
    """`"ok"` when the database answers a trivial query, else `"error"`."""
    db_status = "ok"
    try:
        await probe_database()
    except Exception:
        db_status = "error"
        logger.warning("Health check: database unreachable", exc_info=True)
    return db_status
