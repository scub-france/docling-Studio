"""Adapter + service factories for the composition root (#306 review).

Every binding between a configuration value and a concrete adapter lives here,
so `bootstrap.builder` reads as a wiring sequence rather than a pile of
conditionals. Split out of a single `bootstrap.py` to hold the project's
300-line-per-file standard.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any

from domain.app_config import (
    ASK_PROVIDERS,
    DEFAULT_HOSTED_MODELS,
    KEY_OPTIONAL_PROVIDERS,
    AskModelConfig,
)
from domain.mcp_config import McpRuntimeConfig
from domain.value_objects import EngineKind
from infra.llm.ollama_chat import OllamaChatModel
from infra.llm.ollama_probe import is_resolved_target_blocked
from infra.llm.openai_chat import OPENAI_ENDPOINTS, OpenAIChatModel, build_custom_endpoint
from infra.llm.stub_chat import StubChatModel
from infra.rankers.cross_encoder import CrossEncoderRanker, has_cross_encoder_deps
from infra.rankers.fallback import FallbackRanker
from infra.rankers.lexical import LexicalRanker
from infra.rankers.prefilter import PrefilteredRanker
from infra.settings import Settings, settings
from persistence.store_repo import SqliteStoreRepository
from services.analysis_service import AnalysisConfig, AnalysisService
from services.citation_image_service import CitationImageService
from services.citation_service import CitationService
from services.document_service import DocumentConfig, DocumentService
from services.document_tools import DocumentTools
from services.ingestion_service import IngestionConfig, IngestionService
from services.navigation_config import NavigationConfig
from services.navigation_service import NavigationService
from services.parse_loader import ParseLoader
from services.source_service import SourceService
from services.store_backend_resolver import StoreBackendResolver

if TYPE_CHECKING:
    import httpx

    from domain.ports import (
        ApiKeyRepository,
        Authorizer,
        ChatModel,
        RequestAuthenticator,
        SectionRanker,
        TokenVerifier,
    )
    from infra.auth import FakeOidcProvider
    from persistence.analysis_repo import SqliteAnalysisRepository
    from persistence.chunk_repo import SqliteChunkRepository
    from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
    from persistence.document_repo import SqliteDocumentRepository
    from persistence.document_share_repo import SqliteDocumentShareRepository
    from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
    from persistence.org_member_repo import SqliteOrgMemberRepository
    from persistence.workspace_repo import SqliteWorkspaceRepository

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


def build_env_ask_model_config(active_settings: Settings | None = None) -> AskModelConfig:
    """Bootstrap defaults for the runtime-configurable knobs of the model that
    writes Ask's answers (#317).

    Env vars seed the config; `app_settings` rows override them at runtime via
    `AppConfigService`.
    """
    s = active_settings if active_settings is not None else settings
    return AskModelConfig(
        enabled=s.ask_model_enabled,
        ollama_host=s.ollama_host,
        ollama_model=s.ollama_model,
        # The provider to start on; Settings can change it. "stub" is not one.
        provider=(
            s.ask_provider  # type: ignore[arg-type]
            if s.ask_provider in ASK_PROVIDERS
            else "ollama"
        ),
        tetra_host=s.tetra_host,
        tetra_model=s.tetra_model,
        hosted_models={
            **DEFAULT_HOSTED_MODELS,
            "anthropic": s.ask_anthropic_model,
            "openai": s.ask_openai_model,
        },
        # Only handed on: a key in effect is this one unless Settings saved
        # another. `<PROVIDER>_API_KEY`, as each provider names it (#468).
        hosted_keys=dict(s.hosted_api_keys),
    )


def build_section_ranker() -> SectionRanker | None:
    """The ranker Ask chooses sections with (`ASK_RANKER`, #462).

    `auto` prefers the cross-encoder and never leaves Ask without a ranker:
    lexical where `torch` is not installed (the `remote` image), and lexical
    from the first question on where the model cannot be loaded. Asked for by
    name, the cross-encoder is not replaced: None without its dependencies,
    and Ask is off.
    """
    kind = settings.ask_ranker
    if kind == "lexical":
        return LexicalRanker()
    if not has_cross_encoder_deps():
        if kind == "cross-encoder":
            logger.warning(
                "ASK_RANKER=cross-encoder but torch and transformers are not installed: "
                "Ask is off. Use ASK_RANKER=auto or lexical on this image."
            )
            return None
        logger.info("Ask ranks sections lexically (torch is not installed)")
        return LexicalRanker()
    encoder = CrossEncoderRanker(settings.ask_ranker_model)
    logger.info("Ask ranks sections with %s (loaded on the first question)", encoder.model_id)
    # A long outline is narrowed lexically before the model reads it.
    ranker = PrefilteredRanker(encoder, LexicalRanker())
    return ranker if kind == "cross-encoder" else FallbackRanker(ranker, LexicalRanker())


def describe_section_ranker(ranker: SectionRanker | None) -> str:
    """One line for the admin panel: what ranks the sections right now."""
    if ranker is None:
        return "no section ranker"
    if isinstance(ranker, LexicalRanker):
        return "sections ranked lexically (BM25)"
    if isinstance(ranker, FallbackRanker) and ranker.is_degraded:
        return f"sections ranked lexically (BM25): {settings.ask_ranker_model} could not be loaded"
    return f"sections ranked by {settings.ask_ranker_model}"


def build_chat_model(config: AskModelConfig) -> ChatModel | None:
    """The model that words Ask's answers, or None: Ask then stops at the
    sections it found (level "find").

    `ASK_CHAT_MODEL=stub` is the deterministic model of the test suites.
    Otherwise the provider is the one of the config: a hosted one (#464,
    #468), or a local runtime, Ollama or Tetra (#470).
    """
    if settings.ask_provider == "stub":
        logger.warning("ASK_CHAT_MODEL=stub: Ask answers with the test model, not a real one")
        return StubChatModel()
    if not config.enabled:
        return None
    runtime = config.local_runtime(config.provider)
    if runtime is None:
        return _build_hosted_chat_model(config)
    # Tetra speaks Ollama's API (#470): the same adapter, at its address.
    return OllamaChatModel(runtime.host, runtime.model, temperature=settings.ask_temperature)


def _build_hosted_chat_model(config: AskModelConfig) -> ChatModel | None:
    """The model of a hosted provider, when it has what it needs: a key
    (saved in Settings, or the server's), and for "custom" an address and a
    model, its key being optional. Without them Ask finds and does not answer."""
    provider = config.provider
    model_id, api_key = config.hosted_model(provider), config.hosted_key(provider)
    missing = _find_missing_hosted_setting(config)
    if missing is not None:
        logger.warning("%s Ask has no model to write answers.", missing)
        return None
    logger.warning(
        "Ask answers with %s through %s: the passages it reads leave this machine",
        model_id,
        provider,
    )
    if provider == "anthropic":
        from infra.llm.anthropic_chat import AnthropicChatModel

        return AnthropicChatModel(model_id, api_key=api_key or "")
    endpoint = (
        build_custom_endpoint(config.custom_base_url.strip())
        if provider == "custom"
        else OPENAI_ENDPOINTS[provider]
    )
    return OpenAIChatModel(model_id, api_key, endpoint=endpoint)


def _find_missing_hosted_setting(config: AskModelConfig) -> str | None:
    """What keeps the hosted provider of `config` from answering, said for
    the log, or None when it has all it needs."""
    provider = config.provider
    if not config.hosted_key(provider) and provider not in KEY_OPTIONAL_PROVIDERS:
        return f"Ask is set to answer through {provider} but has no API key: enter one in Settings."
    if provider != "custom":
        return None
    base_url = config.custom_base_url.strip()
    if is_resolved_target_blocked(base_url):
        return (
            "Ask is set to answer through an OpenAI-compatible API at a link-local, "
            "metadata or reserved address: refused."
        )
    if not (base_url and config.hosted_model(provider).strip()):
        return (
            "Ask is set to answer through an OpenAI-compatible API but has no address "
            "or no model: set them in Settings."
        )
    return None


_LOOPBACK_NAMES = frozenset({"localhost", "127.0.0.1", "[::1]", "::1"})


def warn_if_settings_exposed(
    admin_token: str, api_allowed_hosts: list[str], *, read_only: bool = False
) -> None:
    """Say at start when Settings is open to others (#466): `/api` answers
    names other than loopback and no admin token guards the runtime settings,
    so whoever reaches Studio can change them and the API keys saved there.
    A read-only deployment (the Space) has nothing to guard."""
    if admin_token or read_only:
        return
    exposed = [host for host in api_allowed_hosts if host.lower() not in _LOOPBACK_NAMES]
    if exposed:
        logger.warning(
            "API_ALLOWED_HOSTS lets %s reach Studio and ADMIN_TOKEN is not set: anyone who "
            "reaches it can change Settings and the API keys saved there. Set ADMIN_TOKEN.",
            ", ".join(exposed),
        )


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
    sealed_count = await SqliteStoreRepository().count_sealed_passwords()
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


def _package_version(package: str) -> str:
    """The installed version of `package`, "unknown" when it is not installed."""
    try:
        return version(package)
    except PackageNotFoundError:
        return "unknown"


def conversion_engine_identity(active_settings: Settings | None = None) -> tuple[EngineKind, str]:
    """The engine a run records in its setup (#451), and its version.

    Docling Serve does not tell its version through the converter: a remote
    run records the address it was sent to instead.
    """
    s = active_settings if active_settings is not None else settings
    if s.conversion_engine == "remote":
        return EngineKind.REMOTE_SERVE, f"docling-serve@{s.docling_serve_url}"
    return EngineKind.LOCAL, f"docling {_package_version('docling')}"


def build_analysis_service(
    document_repo,
    analysis_repo,
    graph_writer,
    *,
    active_settings: Settings | None = None,
    setup_repo=None,
    file_store=None,
) -> AnalysisService:
    from infra.docling_importer import DoclingDocumentImporter

    s = active_settings if active_settings is not None else settings
    converter = (
        build_converter(active_settings) if active_settings is not None else build_converter()
    )
    engine_kind, engine_version = conversion_engine_identity(s)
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
            engine_kind=engine_kind,
            engine_version=engine_version,
            import_engine_version=f"docling-core {_package_version('docling-core')}",
        ),
        graph_writer=graph_writer,
        docling_importer=DoclingDocumentImporter(),
        pdf_inspector=_build_pdf_inspector(),
        setup_repo=setup_repo,
        file_store=file_store,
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
    org_member_repo: SqliteOrgMemberRepository | None = None
    workspace_repo: SqliteWorkspaceRepository | None = None
    document_share_repo: SqliteDocumentShareRepository | None = None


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
        workspace_repo=repos.workspace_repo,
        org_member_repo=repos.org_member_repo,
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
# Multi-tenant OIDC authentication factories
# ---------------------------------------------------------------------------

_DEFAULT_OIDC_SCOPES: tuple[str, ...] = ("openid", "profile", "email")


@dataclass(frozen=True)
class AuthComponents:
    """Wired authn/authz ports, `/api/auth/config`, and Fake OIDC handles."""

    request_authenticator: RequestAuthenticator
    token_verifier: TokenVerifier
    authorizer: Authorizer
    auth_config: dict[str, Any]
    fake_oidc_provider: FakeOidcProvider | None = None
    http_client: httpx.AsyncClient | None = None


def build_authorizer(active_settings: Settings | None = None) -> Authorizer:
    """Build the authorization strategy for `auth_mode` (`LocalAuthorizer` vs `RbacAuthorizer`)."""
    from domain.authorization import LocalAuthorizer, RbacAuthorizer

    s = active_settings if active_settings is not None else settings
    if s.auth_mode == "disabled":
        return LocalAuthorizer(
            read_only=s.read_only,
            admin_token_configured=bool(s.admin_token),
        )
    if s.admin_token:
        logger.warning(
            "ADMIN_TOKEN is set while AUTH_MODE=%s; ignoring ADMIN_TOKEN and enforcing "
            "OIDC RBAC roles instead.",
            s.auth_mode,
        )
    return RbacAuthorizer(
        read_only=s.read_only,
        role_map=s.oidc_role_map,
        allow_org_admin_settings=not s.oidc_settings_require_superadmin,
        auth_mode=s.auth_mode,  # type: ignore[arg-type]
    )


def build_fake_oidc_provider(
    active_settings: Settings | None = None,
) -> FakeOidcProvider | None:
    """Create the in-memory `FakeOidcProvider` when `auth_mode == 'fake-oidc'`."""
    s = active_settings if active_settings is not None else settings
    if s.auth_mode != "fake-oidc":
        return None
    from infra.auth import FakeOidcProvider

    return FakeOidcProvider(
        issuer_url=s.oidc_issuer_url or None,
        default_audience=s.oidc_audience or s.oidc_client_id,
        org_id_claim=s.oidc_org_id_claim.split(",")[0].strip() or "org_id",
        roles_claim=s.oidc_roles_claim.split(",")[0].strip() or "roles",
    )


def build_auth_components(
    active_settings: Settings | None = None,
    *,
    fake_oidc_provider: FakeOidcProvider | None = None,
    api_key_repo: ApiKeyRepository | None = None,
) -> AuthComponents:
    """Build `RequestAuthenticator`, `TokenVerifier`, and public `auth_config` for `auth_mode`."""
    import httpx
    from fastapi import FastAPI

    from infra.auth import (
        ApiKeyAuthenticator,
        BearerTokenAuthenticator,
        ClaimMapper,
        CompositeRequestAuthenticator,
        DisabledTokenVerifier,
        OidcJwksTokenVerifier,
        create_fake_oidc_router,
    )
    from persistence.api_key_repo import SqliteApiKeyRepository

    s = active_settings if active_settings is not None else settings
    authorizer = build_authorizer(s)

    def _build_api_key_auth(*, enabled: bool) -> ApiKeyAuthenticator | None:
        if not enabled:
            return None
        repo = api_key_repo if api_key_repo is not None else SqliteApiKeyRepository()
        return ApiKeyAuthenticator(repo)

    if s.auth_mode == "disabled":
        verifier: TokenVerifier = DisabledTokenVerifier()
        return AuthComponents(
            request_authenticator=CompositeRequestAuthenticator(
                BearerTokenAuthenticator(verifier),
                _build_api_key_auth(enabled=s.api_keys_enabled),
            ),
            token_verifier=verifier,
            authorizer=authorizer,
            auth_config={
                "mode": "disabled",
                "issuer_url": None,
                "client_id": None,
                "scopes": [],
                "personas": [],
            },
        )

    claim_mapper = ClaimMapper(
        org_id_claim=s.oidc_org_id_claim,
        roles_claim=s.oidc_roles_claim,
        role_map=s.oidc_role_map,
        default_org_id=s.default_org_id or None,
        default_org_roles=frozenset(s.default_org_roles) if s.default_org_id else frozenset(),
        admin_subjects=tuple(s.admin_subjects) if s.default_org_id else (),
    )
    if s.default_org_id and not s.oidc_audience:
        logger.warning(
            "DEFAULT_ORG_ID=%s is set and OIDC_AUDIENCE is empty: a token issued to any "
            "client of %s joins the organization. Set OIDC_AUDIENCE to Studio's client "
            "audience.",
            s.default_org_id,
            s.oidc_issuer_url or "the issuer",
        )
    api_key_auth = _build_api_key_auth(enabled=True)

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
            request_authenticator=CompositeRequestAuthenticator(
                BearerTokenAuthenticator(verifier),
                api_key_auth,
            ),
            token_verifier=verifier,
            authorizer=authorizer,
            auth_config={
                "mode": "fake-oidc",
                "issuer_url": s.oidc_issuer_url or "/api/fake-oidc",
                "client_id": s.oidc_client_id,
                "scopes": list(s.oidc_scopes) or list(_DEFAULT_OIDC_SCOPES),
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
        request_authenticator=CompositeRequestAuthenticator(
            BearerTokenAuthenticator(verifier),
            api_key_auth,
        ),
        token_verifier=verifier,
        authorizer=authorizer,
        auth_config={
            "mode": "oidc",
            "issuer_url": s.oidc_issuer_url,
            "client_id": s.oidc_client_id,
            "scopes": list(s.oidc_scopes) or list(_DEFAULT_OIDC_SCOPES),
            "personas": [],
        },
    )
