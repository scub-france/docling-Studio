"""Adapter + service factories for the composition root (#306 review).

Every binding between a configuration value and a concrete adapter lives here,
so `bootstrap.builder` reads as a wiring sequence rather than a pile of
conditionals. Split out of a single `bootstrap.py` to hold the project's
300-line-per-file standard.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from domain.app_config import ReasoningConfig
from domain.mcp_config import McpRuntimeConfig
from infra.docling_agent_reasoning import (
    DoclingAgentReasoningRunner,
    describe_deps_provenance,
    has_usable_deps,
)
from infra.llm.ollama_provider import OllamaProvider
from infra.settings import Settings, settings
from persistence.database import get_connection
from services.analysis_service import AnalysisConfig, AnalysisService
from services.citation_image_service import CitationImageService
from services.citation_service import CitationService
from services.document_service import DocumentConfig, DocumentService
from services.document_tools import DocumentTools
from services.feature_flag_admin_service import FeatureFlagAdminService
from services.feature_flag_service import FeatureFlagService
from services.google_drive_service import GoogleDriveService
from services.ingestion_service import IngestionConfig, IngestionService
from services.navigation_config import NavigationConfig
from services.navigation_service import NavigationService
from services.parse_loader import ParseLoader
from services.source_service import SourceService
from services.store_backend_resolver import StoreBackendResolver

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import httpx

    from domain.identity import AuthMode, ClaimPreset
    from domain.ports import TokenVerifier
    from infra.auth import FakeOidcProvider
    from infra.feature_flags import EnvAndRuleProvider
    from persistence.analysis_repo import SqliteAnalysisRepository
    from persistence.chunk_repo import SqliteChunkRepository
    from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
    from persistence.document_repo import SqliteDocumentRepository
    from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
    from persistence.store_repo import SqliteStoreRepository

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Adapter factories — the infra bindings the services are constructed with.
# ---------------------------------------------------------------------------


def build_converter(active_settings: Settings | None = None):
    """Build the converter adapter based on configuration."""
    s = active_settings if active_settings is not None else settings
    if s.conversion_engine == "remote":
        from infra.serve_converter import ServeConverter

        logger.info("Using remote Docling Serve at %s", s.docling_serve_url)
        return ServeConverter(
            base_url=s.docling_serve_url,
            api_key=s.docling_serve_api_key,
            timeout=s.conversion_timeout,
        )
    from infra.local_converter import LocalConverter

    logger.info("Using local Docling converter")
    return LocalConverter()


def build_chunker():
    """Build the chunker adapter.

    Uses LocalChunker in all modes — in remote mode it chunks the
    DoclingDocument JSON returned by Docling Serve, so docling-core
    (lightweight) is the only local dependency needed.
    """
    from infra.local_chunker import LocalChunker

    return LocalChunker()


def build_env_reasoning_config(active_settings: Settings | None = None) -> ReasoningConfig:
    """Bootstrap defaults for the runtime-configurable reasoning knobs (#317).

    Env vars seed the config; `app_settings` rows override them at runtime via
    `AppConfigService`.
    """
    s = active_settings if active_settings is not None else settings
    return ReasoningConfig(
        enabled=s.reasoning_enabled,
        ollama_host=s.ollama_host,
        model_id=s.reasoning_model_id,
        max_iterations=s.reasoning_max_iterations,
    )


def build_reasoning_runner(config: ReasoningConfig) -> DoclingAgentReasoningRunner | None:
    """Wire the reasoning runner for `config` if enabled and deps are
    importable. The runner talks to Ollama only; the deprecated
    `LLM_PROVIDER_TYPE` set to anything else keeps Ask off, as before, with a
    logged warning + None so the rest of the app boots cleanly (04-4.2).
    """
    if not config.enabled:
        return None
    if not has_usable_deps():
        logger.warning(
            "Reasoning is enabled but the stack is unusable (%s) — runner "
            "disabled, /api/reasoning will 503. Expected docling-agent >= 0.6.0 + mellea; "
            "a bare `uvicorn` resolves against the ambient interpreter, not the project venv.",
            describe_deps_provenance(),
        )
        return None
    if settings.llm_provider_type != "ollama":
        logger.warning(
            "Unsupported LLM_PROVIDER_TYPE=%s — reasoning runner disabled. The variable "
            "is deprecated: reasoning runs on Ollama only; unset it to turn Ask back on "
            "(see https://github.com/docling-project/docling-agent/issues/26)",
            settings.llm_provider_type,
        )
        return None

    provider = OllamaProvider(host=config.ollama_host, default_model_id=config.model_id)
    logger.info("Reasoning runner enabled (%s)", describe_deps_provenance())
    return DoclingAgentReasoningRunner(provider=provider, max_iterations=config.max_iterations)


async def check_store_secret_key() -> None:
    """Refuse to boot if sealed credentials exist but no key is set.

    0.6.1 (#279) — store passwords are sealed with a Fernet key from
    `STORE_SECRET_KEY`. Sealed values are unreadable without the key, so any
    boot that has them and no key would surface as a hard "wrong password" the
    moment a push tries to use a store. Better to fail fast at boot than wait
    for the first user action.

    Stores with NULL `connection_password_sealed` (e.g. the seeded `default`
    row) don't require the key — booting without it is fine for a fresh
    install or a Neo4j-only stack that has not yet set per-store passwords.
    """
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM stores WHERE connection_password_sealed IS NOT NULL"
        )
        row = await cursor.fetchone()
    sealed_count = row["n"] if row else 0
    if sealed_count == 0:
        return
    if not settings.store_secret_key:
        raise RuntimeError(
            f"STORE_SECRET_KEY is required: {sealed_count} store row(s) hold "
            "encrypted credentials and cannot be opened without the key. "
            "Set STORE_SECRET_KEY in the backend environment before "
            "booting, or null the connection_password_sealed columns "
            "manually if the seal is lost."
        )


async def init_neo4j():
    """Warm the env-based Neo4j driver and bootstrap schema.

    Returns the env-based driver so legacy callers (`AnalysisService`,
    `IngestionService` service-level defaults) keep working. New per-store
    callers go through the pool directly (#279) — schema bootstrap is now the
    pool's job and runs once per (uri, user).
    """
    if not settings.neo4j_uri:
        logger.info("Neo4j disabled (NEO4J_URI not set)")
        return None

    if settings.neo4j_password == "changeme":
        # The dev compose stack ships with "changeme" so `docker compose up`
        # works immediately. Anyone running the backend against a non-dev
        # Neo4j with this password almost certainly forgot to override it.
        logger.warning(
            "Neo4j is configured with the dev default password 'changeme'. "
            "Override NEO4J_PASSWORD before deploying outside localhost."
        )

    from infra.neo4j import get_driver

    try:
        return await get_driver(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    except Exception:
        logger.exception("Neo4j init failed — continuing without graph storage")
        return None


def build_backend_resolver(store_repo) -> StoreBackendResolver:
    """0.6.1 (#279) — bridges per-store CRUD to the (uri, user)-keyed
    driver pools. Env vars feed the transitional fallback for the seeded
    `default` store and any pre-#279 row without its own credentials."""
    from infra.neo4j.driver_pool import get_pool as get_neo4j_pool
    from infra.neo4j.graph_adapter import Neo4jGraphWriter
    from infra.opensearch_pool import get_pool as get_opensearch_pool

    return StoreBackendResolver(
        store_repo=store_repo,
        neo4j_pool=get_neo4j_pool(),
        opensearch_pool=get_opensearch_pool(),
        # Injected as a factory so services/ never has to import infra at
        # runtime (#audit-01) — the composition root owns the binding.
        graph_writer_factory=Neo4jGraphWriter,
        env_neo4j_uri=settings.neo4j_uri,
        env_neo4j_user=settings.neo4j_user,
        env_neo4j_password=settings.neo4j_password,
        env_opensearch_url=settings.opensearch_url,
    )


def build_analysis_service(
    document_repo,
    analysis_repo,
    graph_writer,
    *,
    active_settings: Settings | None = None,
) -> AnalysisService:
    from infra.docling_importer import DoclingDocumentImporter

    s = active_settings if active_settings is not None else settings
    converter = (
        build_converter(active_settings) if active_settings is not None else build_converter()
    )
    return AnalysisService(
        converter=converter,
        analysis_repo=analysis_repo,
        document_repo=document_repo,
        chunker=build_chunker(),
        config=AnalysisConfig(
            default_table_mode=s.default_table_mode,
            batch_page_size=s.batch_page_size,
            conversion_timeout=s.conversion_timeout,
            max_concurrent=s.max_concurrent_analyses,
        ),
        graph_writer=graph_writer,
        docling_importer=DoclingDocumentImporter(),
        pdf_inspector=_build_pdf_inspector(),
    )


def build_document_file_store(active_settings: Settings | None = None):
    """The store of uploaded document files, rooted at the configured upload dir."""
    from infra.document_file_store import LocalDocumentFileStore

    s = active_settings if active_settings is not None else settings
    return LocalDocumentFileStore(upload_dir=s.upload_dir)


@dataclass(frozen=True)
class Repositories:
    """The SQLite repositories, one instance of each, shared by every service."""

    document_repo: SqliteDocumentRepository
    document_analysis_repo: SqliteDocumentAnalysisRepository
    analysis_repo: SqliteAnalysisRepository
    store_repo: SqliteStoreRepository
    link_repo: SqliteDocumentStoreLinkRepository
    chunk_repo: SqliteChunkRepository


def build_document_service(
    repos: Repositories,
    *,
    file_store,
    active_settings: Settings | None = None,
) -> DocumentService:
    s = active_settings if active_settings is not None else settings
    return DocumentService(
        document_repo=repos.document_repo,
        analysis_repo=repos.analysis_repo,
        config=DocumentConfig(
            max_file_size_mb=s.max_file_size_mb,
            max_page_count=s.max_page_count,
        ),
        link_repo=repos.link_repo,
        store_repo=repos.store_repo,
        pdf_inspector=_build_pdf_inspector(),
        file_store=file_store,
    )


def build_env_mcp_config(active_settings: Settings | None = None) -> McpRuntimeConfig:
    """Bootstrap defaults for the runtime-configurable MCP knobs (#364).

    Env vars seed the config; `app_settings` rows override them at runtime via
    `McpConfigService`.
    """
    s = active_settings if active_settings is not None else settings
    return McpRuntimeConfig(
        max_rounds=s.mcp_max_rounds,
        max_read_tokens=s.mcp_max_read_tokens,
        studio_base_url=s.mcp_studio_base_url,
        enabled=s.mcp_enabled,
    )


def build_parse_loader(document_repo, analysis_repo, current_analysis) -> ParseLoader:
    """The parse index shared by the document-agent services.

    Built once and kept across runtime config changes (#364): it only reads
    the cache bounds from its config, which are not runtime-configurable, so a
    rebuild of the services above it keeps every indexed parse.
    """
    return ParseLoader(
        document_repo=document_repo,
        analysis_repo=analysis_repo,
        current_analysis=current_analysis,
        tree_reader=_build_tree_reader(),
        config=NavigationConfig(),
    )


def build_document_tools(parses: ParseLoader, runtime: McpRuntimeConfig) -> DocumentTools:
    """The document-agent services (MCP lot 1+), on `runtime`'s budgets.

    Wired unconditionally: they are orchestration over repositories the app
    already has, so there is nothing to fail at boot. Whether the surface is
    *exposed* is a separate decision (`MCP_ENABLED`), taken in `main.py`.

    One `ParseLoader` is shared by all four so a document read, then cited,
    then shown on its page, then mapped as a source is indexed once.
    """
    config = NavigationConfig.from_runtime(runtime)
    citations = CitationService(parses=parses, config=config)
    navigation = NavigationService(parses=parses, citations=citations, config=config)
    return DocumentTools(
        navigation=navigation,
        citations=citations,
        images=CitationImageService(parses=parses, rasterizer=_build_rasterizer(), config=config),
        sources=SourceService(
            parses=parses,
            navigation=navigation,
            citations=citations,
            config=config,
            page_text=_build_page_text(),
        ),
        config=config,
    )


def _build_page_text():
    from infra.page_text import PdfPageTextReader

    return PdfPageTextReader()


def _build_pdf_inspector():
    from infra.pdf_inspector import PdfiumInspector

    return PdfiumInspector()


def _build_rasterizer():
    from infra.page_raster import PdfPageRasterizer

    return PdfPageRasterizer()


def _build_tree_reader():
    from infra.docling_tree import DoclingTreeReader

    return DoclingTreeReader()


def build_ingestion_service(graph_writer) -> IngestionService | None:
    """Ingestion (#199) — available as soon as `EMBEDDING_URL` is set AND
    at least one store backend is configured (`OPENSEARCH_URL` and/or
    `NEO4J_URI`). The historical precondition required both embedding +
    OpenSearch, which conflated the embedding pipeline with the store."""
    if not settings.embedding_url:
        logger.info("Ingestion disabled (EMBEDDING_URL not set)")
        return None

    has_opensearch = bool(settings.opensearch_url)
    if not has_opensearch and graph_writer is None:
        logger.info(
            "Ingestion disabled (no store backend configured — set OPENSEARCH_URL or NEO4J_URI)"
        )
        return None

    from infra.embedding_client import EmbeddingClient

    vector_store = _build_vector_store()
    logger.info(
        "Ingestion enabled (embedding=%s, opensearch=%s, neo4j=%s)",
        settings.embedding_url,
        settings.opensearch_url or "off",
        "on" if graph_writer is not None else "off",
    )
    return IngestionService(
        EmbeddingClient(settings.embedding_url),
        vector_store,
        IngestionConfig(embedding_dimension=settings.embedding_dimension),
        graph_writer=graph_writer,
    )


def _build_vector_store():
    """The OpenSearch store when `OPENSEARCH_URL` is set, else `None`."""
    if not settings.opensearch_url:
        return None
    from infra.opensearch_store import OpenSearchStore

    return OpenSearchStore(settings.opensearch_url)


# ---------------------------------------------------------------------------
# Multi-tenant OIDC authentication & OpenFeature flag factories
# ---------------------------------------------------------------------------

_DEFAULT_OIDC_SCOPES: tuple[str, ...] = ("openid", "profile", "email")


@dataclass(frozen=True)
class AuthComponents:
    """Wired `TokenVerifier`, `/api/auth/config` dictionary, and optional Fake OIDC handles."""

    token_verifier: TokenVerifier
    auth_config: dict[str, Any]
    fake_oidc_provider: FakeOidcProvider | None = None
    http_client: httpx.AsyncClient | None = None


def build_fake_oidc_provider(
    active_settings: Settings | None = None,
) -> FakeOidcProvider | None:
    """Create the in-memory `FakeOidcProvider` when `auth_mode == 'fake-oidc'`."""
    s = active_settings if active_settings is not None else settings
    if s.auth_mode != "fake-oidc":
        return None
    from infra.auth import FakeOidcProvider

    return FakeOidcProvider(
        claim_preset=cast("ClaimPreset", s.oidc_claim_preset),
        issuer_url=s.oidc_issuer_url or None,
        default_audience=s.oidc_audience or s.oidc_client_id,
    )


def build_auth_components(
    active_settings: Settings | None = None,
    *,
    fake_oidc_provider: FakeOidcProvider | None = None,
) -> AuthComponents:
    """Build `TokenVerifier` and public `auth_config` dictionary for `settings.auth_mode`."""
    import httpx
    from fastapi import FastAPI

    from infra.auth import (
        ClaimMapper,
        DisabledTokenVerifier,
        OidcJwksTokenVerifier,
        create_fake_oidc_router,
    )

    s = active_settings if active_settings is not None else settings
    preset = cast("ClaimPreset", s.oidc_claim_preset)

    if s.auth_mode == "disabled":
        return AuthComponents(
            token_verifier=DisabledTokenVerifier(),
            auth_config={
                "mode": "disabled",
                "issuer_url": None,
                "client_id": None,
                "scopes": [],
                "personas": [],
            },
        )

    claim_mapper = ClaimMapper(
        preset=preset,
        org_id_claim=s.oidc_org_id_claim,
        roles_claim=s.oidc_roles_claim,
    )

    if s.auth_mode == "fake-oidc":
        provider = fake_oidc_provider or build_fake_oidc_provider(s)
        assert provider is not None
        fake_oidc_subapp = FastAPI()
        fake_oidc_subapp.include_router(
            create_fake_oidc_router(provider),
            prefix="/api/fake-oidc",
        )
        http_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fake_oidc_subapp),
            base_url="http://localhost:8000",
        )
        verifier_issuer = (
            s.oidc_issuer_url
            if s.oidc_issuer_url.startswith(("http://", "https://"))
            else "http://localhost:8000/api/fake-oidc"
        )
        verifier = OidcJwksTokenVerifier(
            issuer_url=verifier_issuer,
            claim_mapper=claim_mapper,
            audience=s.oidc_audience or None,
            http_client=http_client,
            verify_issuer=False,
        )
        return AuthComponents(
            token_verifier=verifier,
            auth_config={
                "mode": "fake-oidc",
                "issuer_url": s.oidc_issuer_url or "/api/fake-oidc",
                "client_id": s.oidc_client_id,
                "scopes": list(_DEFAULT_OIDC_SCOPES),
                "personas": provider.list_personas(),
            },
            fake_oidc_provider=provider,
            http_client=http_client,
        )

    verifier = OidcJwksTokenVerifier(
        issuer_url=s.oidc_issuer_url,
        claim_mapper=claim_mapper,
        audience=s.oidc_audience or None,
    )
    return AuthComponents(
        token_verifier=verifier,
        auth_config={
            "mode": "oidc",
            "issuer_url": s.oidc_issuer_url,
            "client_id": s.oidc_client_id,
            "scopes": list(_DEFAULT_OIDC_SCOPES),
            "personas": [],
        },
    )


@dataclass(frozen=True)
class FeatureFlagComponents:
    """Wired `FeatureFlagService`, runtime-reloadable provider, and `FeatureFlagAdminService`."""

    service: FeatureFlagService
    admin_service: FeatureFlagAdminService
    provider: EnvAndRuleProvider


def build_feature_flag_components(
    active_settings: Settings | None = None,
    *,
    capabilities_probe: Callable[[], Mapping[str, bool]] | None = None,
    known_personas: list[dict[str, Any]] | None = None,
) -> FeatureFlagComponents:
    """Seed `EnvAndRuleProvider`, register OpenFeature, and wire read + admin flag services."""
    import openfeature.api

    from infra.feature_flags import (
        EnvAndRuleProvider,
        OpenFeatureAdapter,
        env_defaults_from_settings,
        scan_flag_blast_radius,
    )
    from persistence.feature_flag_override_repo import SqliteFeatureFlagOverrideRepository

    s = active_settings if active_settings is not None else settings
    env_defaults = env_defaults_from_settings(s)
    provider = EnvAndRuleProvider(
        env_defaults=env_defaults,
        rules_path=s.feature_flags_rules_path or None,
    )
    openfeature.api.set_provider(provider)
    adapter = OpenFeatureAdapter()
    flag_service = FeatureFlagService(
        evaluator=adapter,
        capabilities_probe=capabilities_probe,
    )
    blast_radius_cache: dict[str, Any] = {}

    def _blast_radius_probe():
        if not blast_radius_cache:
            blast_radius_cache.update(scan_flag_blast_radius())
        return blast_radius_cache

    admin_service = FeatureFlagAdminService(
        repo=SqliteFeatureFlagOverrideRepository(),
        flag_service=flag_service,
        env_defaults=env_defaults,
        apply_overrides=provider.set_runtime_overrides,
        auth_mode=cast("AuthMode", s.auth_mode),
        deployment_mode=s.deployment_mode,
        read_only=s.deployment_mode == "huggingface" or not s.admin_config_write_enabled,
        known_personas=known_personas or (),
        blast_radius_probe=_blast_radius_probe,
    )
    return FeatureFlagComponents(
        service=flag_service,
        admin_service=admin_service,
        provider=provider,
    )


def build_feature_flag_service(
    active_settings: Settings | None = None,
    *,
    capabilities_probe: Callable[[], Mapping[str, bool]] | None = None,
) -> FeatureFlagService:
    """Seed `EnvAndRuleProvider` from `settings`, register OpenFeature, and wire `FeatureFlagService`."""
    return build_feature_flag_components(
        active_settings,
        capabilities_probe=capabilities_probe,
    ).service


def build_google_drive_service(
    repos: Repositories,
    analysis_service: AnalysisService,
    active_settings: Settings | None = None,
) -> GoogleDriveService | None:
    """Wire `GoogleDriveService` for `fake` or `google` mode, or `None` when disabled."""
    s = active_settings if active_settings is not None else settings
    if s.google_drive_mode == "disabled":
        return None

    from infra.google_drive import FakeGoogleDriveClient, GoogleDriveHttpClient
    from infra.secrets import FernetBox, get_fernet_box
    from persistence.drive_connection_repo import SqliteDriveConnectionRepository
    from persistence.drive_document_link_repo import SqliteDriveDocumentLinkRepository

    if s.google_drive_mode == "fake":
        drive_client = FakeGoogleDriveClient(
            scopes=s.google_drive_scopes,
            client_id=s.google_drive_client_id or "fake-google-drive-client",
        )
        secret_box = FernetBox(s.store_secret_key or FernetBox.generate_key())
    elif s.google_drive_mode == "google":
        drive_client = GoogleDriveHttpClient(
            client_id=s.google_drive_client_id,
            client_secret=s.google_drive_client_secret,
            scopes=s.google_drive_scopes,
        )
        secret_box = (
            FernetBox(s.store_secret_key)
            if s.store_secret_key and not os.environ.get("STORE_SECRET_KEY")
            else get_fernet_box()
        )
    else:
        raise ValueError(f"Unsupported google_drive_mode: {s.google_drive_mode!r}")

    logger.info("Google Drive integration wired (mode=%s)", s.google_drive_mode)
    return GoogleDriveService(
        drive_client=drive_client,
        connection_repo=SqliteDriveConnectionRepository(),
        link_repo=SqliteDriveDocumentLinkRepository(),
        document_repo=repos.document_repo,
        analysis_repo=repos.analysis_repo,
        analysis_importer=analysis_service,
        secret_box=secret_box,
    )
