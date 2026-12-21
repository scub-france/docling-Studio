"""`AppStateBuilder` — the boot sequence that produces the typed `AppState`.

`main.py` used to build every repository, adapter and service inline in
`lifespan`, publishing each onto the untyped `app.state` as it went: ~150 lines
where the order of assignments was load-bearing and nothing was checked. The
builder owns that sequence instead and hands back a single typed container
(`api.state.AppState`).

It outlives boot on purpose: it keeps the published container so runtime
rewiring — Ask rebuilt when its model or its budgets change — is a
`dataclasses.replace` plus one atomic rebind, rather than a scatter of `app.state.x = y` writes.

This package is the only place allowed to reach across every layer (infra +
persistence + services + domain); the architecture tests scope their rules to
the layer packages, and a composition root is by definition outside them.
"""

from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from api.state import AppState
from bootstrap.factories import (
    Repositories,
    build_analysis_service,
    build_auth_components,
    build_backend_resolver,
    build_chat_model,
    build_chunker,
    build_document_file_store,
    build_document_service,
    build_document_tools,
    build_env_ask_model_config,
    build_env_mcp_config,
    build_ingestion_service,
    build_parse_loader,
    build_section_ranker,
    check_store_secret_key,
    describe_section_ranker,
    init_neo4j,
    warn_if_settings_exposed,
)
from bootstrap.mcp_mount import describe_mcp_server
from domain.app_config import AskModelConfig, AskModelDiagnostics
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_doclang import DoclingDocLangSerializer
from infra.docling_tree import DoclingTreeReader
from infra.llm.anthropic_probe import AnthropicProbe
from infra.llm.ollama_probe import OllamaProbe
from infra.llm.ollama_pull import OllamaPuller
from infra.llm.openai_chat import OPENAI_ENDPOINTS
from infra.llm.openai_probe import OpenAIProbe
from infra.page_raster import PdfPageRasterizer
from infra.page_text import PdfPageTextReader
from infra.pdf_inspector import PdfiumInspector
from infra.preview_cache import PreviewCache
from infra.sample_document_source import BundledSampleDocument
from infra.secrets.app_secret_box import build_app_secret_box
from infra.settings import Settings, settings
from persistence.access_request_repo import SqliteAccessRequestRepository
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.analysis_setup_repo import SqliteAnalysisSetupRepository
from persistence.api_key_repo import SqliteApiKeyRepository
from persistence.app_settings_repo import SqliteAppSettingsRepository
from persistence.artifact_store import LocalFileArtifactStore
from persistence.ask_thread_repo import SqliteAskThreadRepository
from persistence.chunk_push_repo import SqliteChunkPushRepository
from persistence.chunk_repo import SqliteChunkRepository
from persistence.database import configure_database, init_db
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_share_repo import SqliteDocumentShareRepository
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from persistence.document_version_repo import SqliteDocumentVersionRepository
from persistence.group_repo import SqliteGroupRepository
from persistence.org_member_repo import SqliteOrgMemberRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from persistence.resource_access_resolver import SqliteResourceAccessResolver
from persistence.share_link_repo import SqliteShareLinkRepository
from persistence.store_repo import SqliteStoreRepository
from persistence.workspace_repo import SqliteWorkspaceRepository
from services.access_request_service import AccessRequestService
from services.analysis_edit_service import AnalysisEditService
from services.api_key_service import ApiKeyService
from services.app_config_service import AppConfigService
from services.ask_document import AskDocumentLoader
from services.ask_service import AskConfig, AskService
from services.chunk_push_service import ChunkPushService
from services.chunk_service import ChunkService
from services.current_analysis import CurrentAnalysisResolver
from services.document_share_service import DocumentShareService
from services.document_tree_service import DocumentTreeService
from services.export_service import ExportService
from services.graph_service import GraphService
from services.group_service import GroupService
from services.library_service import LibraryService
from services.mcp_config_service import McpConfigService
from services.navigation_config import NavigationConfig
from services.page_review_service import PageReviewService
from services.preview_service import PreviewService
from services.sample_document_service import SampleDocumentService
from services.share_link_service import ShareLinkService
from services.store_service import StoreService
from services.version_service import VersionService
from services.workspace_service import WorkspaceService

if TYPE_CHECKING:
    from collections.abc import Callable

    import httpx

    from bootstrap.mcp_mount import MountedMcpServer
    from domain.mcp_config import McpRuntimeConfig, McpServerStatus
    from domain.ports import ChatModel, PageTextReader, SectionRanker
    from infra.auth import FakeOidcProvider
    from services.analysis_service import AnalysisService
    from services.document_service import DocumentService
    from services.ingestion_service import IngestionService

logger = logging.getLogger(__name__)


class AppStateBuilder:
    """Builds — and then owns — the application's typed state container.

    `build()` runs the boot sequence once. Afterwards the builder stays alive
    behind the runtime-config services so a rebuild of Ask can publish a new
    container through `_update()`.
    """

    def __init__(
        self,
        *,
        publish: Callable[[AppState], None],
        mcp_server: MountedMcpServer | None = None,
        fake_oidc_provider: FakeOidcProvider | None = None,
        app_settings: Settings | None = None,
    ) -> None:
        self._publish = publish
        self._mcp_server = mcp_server
        self._fake_oidc_provider = fake_oidc_provider
        self._settings = app_settings if app_settings is not None else settings
        self._auth_http_client: httpx.AsyncClient | None = None
        self._state = AppState(
            analysis_editor_enabled=self._settings.analysis_editor_enabled,
            sample_document_enabled=self._settings.sample_document_enabled,
            admin_token=self._settings.admin_token or None,
            read_only=self._settings.read_only,
        )
        if self._settings.auth_mode == "disabled":
            warn_if_settings_exposed(
                self._settings.admin_token,
                self._settings.api_allowed_hosts,
                read_only=self._settings.read_only,
            )
        # What Ask is rebuilt from; set by `_wire_ask`.
        self._ask: _AskParts | None = None

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def fake_oidc_provider(self) -> FakeOidcProvider | None:
        return self._fake_oidc_provider

    async def aclose(self) -> None:
        """Release any background HTTP clients owned by the builder."""
        if self._auth_http_client is not None:
            await self._auth_http_client.aclose()
            self._auth_http_client = None

    def _update(self, **changes) -> AppState:
        """Publish a new container with `changes` applied — one atomic rebind."""
        self._state = replace(self._state, **changes)
        self._publish(self._state)
        return self._state

    async def build(self) -> AppState:
        s = self._settings
        configure_database(
            s.db_path,
            s.default_embedder,
            os.environ.get("ARTIFACT_DIR") or None,
        )
        await init_db()
        await check_store_secret_key()
        api_key_repo = SqliteApiKeyRepository()
        auth = build_auth_components(
            s,
            fake_oidc_provider=self._fake_oidc_provider,
            api_key_repo=api_key_repo,
        )
        self._fake_oidc_provider = auth.fake_oidc_provider
        self._auth_http_client = auth.http_client
        repos = _build_repositories()
        assert repos.workspace_repo is not None
        assert repos.document_share_repo is not None
        api_key_service = ApiKeyService(repo=api_key_repo, workspace_repo=repos.workspace_repo)
        group_repo = SqliteGroupRepository()
        workspace_service = WorkspaceService(
            workspace_repo=repos.workspace_repo,
            org_member_repo=repos.org_member_repo,
            group_repo=group_repo,
        )
        document_share_service = DocumentShareService(
            document_repo=repos.document_repo,
            share_repo=repos.document_share_repo,
            group_repo=group_repo,
        )
        share_link_service = ShareLinkService(
            document_repo=repos.document_repo,
            link_repo=SqliteShareLinkRepository(),
        )
        group_service = GroupService(group_repo, org_member_repo=repos.org_member_repo)
        resource_access_resolver = SqliteResourceAccessResolver()
        graph_writer, graph_reader = await self._build_graph_adapters()
        ingestion_service = build_ingestion_service(graph_writer)
        backend_resolver = build_backend_resolver(repos.store_repo)
        current_analysis = _build_current_analysis(repos)
        core = _build_analysis_services(repos, current_analysis, graph_writer, active_settings=s)
        files = _build_file_services(repos, core.analysis_edit_service, active_settings=s)
        stores = _build_store_services(repos, backend_resolver, ingestion_service)
        structure = _build_structure_services(repos, core.analysis_edit_service, graph_reader)
        self._update(
            current_analysis=current_analysis,
            document_service=files.document_service,
            preview_service=files.preview_service,
            analysis_service=core.analysis_service,
            analysis_edit_service=core.analysis_edit_service,
            analysis_editor_enabled=s.analysis_editor_enabled,
            page_review_service=core.page_review_service,
            library_service=core.library_service,
            export_service=files.export_service,
            sample_document_service=SampleDocumentService(
                source=BundledSampleDocument(),
                documents=files.document_service,
                analyses=core.analysis_service,
                current_analysis=current_analysis,
            ),
            store_service=stores.store_service,
            chunk_service=core.chunk_service,
            chunk_push_service=stores.chunk_push_service,
            document_tree_service=structure.document_tree_service,
            graph_service=structure.graph_service,
            version_service=core.version_service,
            ingestion_service=ingestion_service,
            request_authenticator=auth.request_authenticator,
            token_verifier=auth.token_verifier,
            authorizer=auth.authorizer,
            api_key_service=api_key_service,
            auth_config=auth.auth_config,
            resource_access_resolver=resource_access_resolver,
            org_member_repo=repos.org_member_repo,
            workspace_service=workspace_service,
            document_share_service=document_share_service,
            share_link_service=share_link_service,
            group_service=group_service,
            access_request_service=AccessRequestService(
                request_repo=SqliteAccessRequestRepository(),
                document_repo=repos.document_repo,
                share_service=document_share_service,
            ),
        )
        await self._wire_ask(repos, core.analysis_edit_service)
        await self._wire_mcp(repos.document_repo, repos.analysis_repo, current_analysis)
        logger.info(
            "Docling Studio backend ready (engine=%s, auth_mode=%s)",
            s.conversion_engine,
            s.auth_mode,
        )
        return self._state

    # ------------------------------------------------------------------
    # Wiring steps
    # ------------------------------------------------------------------

    async def _build_graph_adapters(self):
        """Wrap the env-based Neo4j driver in its port adapters (#audit-01) so
        the service layer never touches the raw driver. `(None, None)` when
        Neo4j isn't wired — both consumers keep their soft-fail behavior."""
        driver = await init_neo4j()
        if driver is None:
            return None, None
        from infra.neo4j.graph_adapter import Neo4jGraphReader, Neo4jGraphWriter

        logger.info("Neo4j ready (uri=%s)", settings.neo4j_uri)
        return Neo4jGraphWriter(driver), Neo4jGraphReader(driver)

    async def _wire_ask(self, repos: Repositories, edit_service: AnalysisEditService) -> None:
        """Ask (#462), and the runtime config of the model that writes its
        answers (#317).

        Env vars are bootstrap defaults; `app_settings` rows override them and
        a write rebuilds the chat model and the service in place, with no
        restart. The ranker, the indexed documents and the thread repository
        are built once and survive every rebuild. Services may not import
        infra, so the infra bindings (chat model, Ollama probe, diagnostics)
        are injected from here.
        """
        self._ask = _build_ask_parts(repos, edit_service)
        self._update(app_config_service=self._build_app_config_service())
        # Applies persisted overrides on top of the env defaults — this is what
        # actually builds the chat model and the first AskService.
        await self._state.app_config_service.apply_effective()

    def _build_app_config_service(self) -> AppConfigService:
        """The runtime config of Ask's model: a write rebuilds the chat model,
        then Ask around it."""

        def apply_config(config: AskModelConfig) -> None:
            self._ask = replace(self._ask, chat=build_chat_model(config))
            self._publish_ask()

        s = self._settings
        return AppConfigService(
            repo=SqliteAppSettingsRepository(),
            env_defaults=build_env_ask_model_config(s),
            read_only=s.read_only,
            probe=OllamaProbe(),
            key_probes={
                "anthropic": AnthropicProbe(),
                **{name: OpenAIProbe(end) for name, end in OPENAI_ENDPOINTS.items()},
                "custom": OpenAIProbe(None),
            },
            secret_box=build_app_secret_box(s.db_path),
            apply_config=apply_config,
            diagnostics_provider=self._read_ask_diagnostics,
            puller=OllamaPuller(),
        )

    def _publish_ask(self) -> None:
        """A new AskService from the parts as they are now: one rebind."""
        parts = self._ask
        self._update(
            ask_service=AskService(
                documents=parts.documents,
                threads=parts.threads,
                ranker=parts.ranker,
                chat=parts.chat,
                page_text=parts.page_text,
                rank_executor=parts.rank_executor,
                config=AskConfig(
                    sections_per_round=settings.ask_sections_per_round,
                    max_reads=parts.budgets.max_rounds,
                    read_tokens=min(
                        parts.budgets.default_read_tokens, parts.budgets.max_read_tokens
                    ),
                ),
            )
        )

    def _read_ask_diagnostics(self) -> AskModelDiagnostics:
        """What the admin panel shows about Ask as it is wired now."""
        service = self._state.ask_service
        ranker = self._ask.ranker if self._ask else None
        return AskModelDiagnostics(
            provenance=describe_section_ranker(ranker),
            available=service is not None and service.level == "answer",
        )

    async def _wire_mcp(self, document_repo, analysis_repo, current_analysis) -> None:
        """MCP runtime config (#364) + the document-agent services it budgets.

        Same shape as `_wire_ask`: env vars are bootstrap defaults,
        `app_settings` rows override them, and a write rebuilds the services in
        place. The MCP tools resolve `document_tools` on every call, so the
        next call runs on the new budgets. The parse index is built once, here,
        and survives every rebuild. Ask reads with the same budgets, so it is
        rebuilt with them.
        """
        parses = build_parse_loader(document_repo, analysis_repo, current_analysis)
        mounted = self._mcp_server

        def apply_config(config: McpRuntimeConfig) -> None:
            # One rebind: the next request sees the new budgets and the switch
            # together.
            self._update(
                document_tools=build_document_tools(parses, config),
                mcp_serving=config.enabled,
            )
            self._ask = replace(self._ask, budgets=NavigationConfig.from_runtime(config))
            self._publish_ask()

        async def get_server_status() -> McpServerStatus:
            return await describe_mcp_server(mounted)

        s = self._settings
        self._update(
            mcp_config_service=McpConfigService(
                repo=SqliteAppSettingsRepository(),
                env_defaults=build_env_mcp_config(s),
                read_only=s.read_only,
                apply_config=apply_config,
                status_provider=get_server_status,
                mounted=mounted is not None,
            )
        )
        # Builds the first DocumentTools, with persisted overrides applied.
        await self._state.mcp_config_service.apply_effective()


# ----------------------------------------------------------------------
# Boot steps, in dependency order
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class _AskParts:
    """What an AskService is built from. The first five are built once; the
    chat model follows the model settings, the budgets the MCP ones."""

    ranker: SectionRanker | None
    rank_executor: ThreadPoolExecutor
    documents: AskDocumentLoader
    threads: SqliteAskThreadRepository
    page_text: PageTextReader
    chat: ChatModel | None = None
    budgets: NavigationConfig = field(default_factory=NavigationConfig)


def _build_ask_parts(repos: Repositories, edit_service: AnalysisEditService) -> _AskParts:
    """The parts of Ask built once, which every rebuild keeps."""
    return _AskParts(
        ranker=build_section_ranker(),
        # One ranking at a time, on a thread of its own: a cross-encoder
        # over a long outline must not hold the threads everything else
        # (the database, the page reads) is run on.
        rank_executor=ThreadPoolExecutor(max_workers=1, thread_name_prefix="ask-ranker"),
        documents=AskDocumentLoader(
            analysis_repo=repos.analysis_repo,
            document_repo=repos.document_repo,
            results=edit_service,
            tree_reader=DoclingTreeReader(),
        ),
        threads=SqliteAskThreadRepository(),
        page_text=PdfPageTextReader(),
    )


def _build_repositories() -> Repositories:
    return Repositories(
        document_repo=SqliteDocumentRepository(),
        document_analysis_repo=SqliteDocumentAnalysisRepository(),
        # The payloads of analyses live beside the database (#451).
        analysis_repo=SqliteAnalysisRepository(artifact_store=LocalFileArtifactStore()),
        store_repo=SqliteStoreRepository(),
        link_repo=SqliteDocumentStoreLinkRepository(),
        chunk_repo=SqliteChunkRepository(),
        org_member_repo=SqliteOrgMemberRepository(),
        workspace_repo=SqliteWorkspaceRepository(),
        document_share_repo=SqliteDocumentShareRepository(),
    )


def _build_current_analysis(repos: Repositories) -> CurrentAnalysisResolver:
    # One rule for "the document's current analysis", shared by every
    # reader below (02-2.3.1).
    return CurrentAnalysisResolver(
        state_repo=repos.document_analysis_repo,
        analysis_repo=repos.analysis_repo,
    )


@dataclass(frozen=True)
class _AnalysisServices:
    """The services over a document's analysis: run it, edit it, chunk it, version it."""

    analysis_service: AnalysisService
    analysis_edit_service: AnalysisEditService
    page_review_service: PageReviewService
    library_service: LibraryService
    chunk_service: ChunkService
    version_service: VersionService


def _build_analysis_services(
    repos: Repositories,
    current_analysis: CurrentAnalysisResolver,
    graph_writer,
    *,
    active_settings: Settings | None = None,
) -> _AnalysisServices:
    analysis_service = build_analysis_service(
        repos.document_repo,
        repos.analysis_repo,
        graph_writer,
        active_settings=active_settings,
        # Reproducible runs (#451): the setups they recorded, and the hash
        # of the file each one read.
        setup_repo=SqliteAnalysisSetupRepository(),
        file_store=build_document_file_store(active_settings),
    )
    analysis_edit_service = _build_analysis_edit_service(repos, current_analysis, graph_writer)
    # Verified pages (#459) read the edited result, and hear of every saved edit.
    review_repo = SqlitePageReviewRepository()
    page_review_service = PageReviewService(
        analysis_repo=repos.analysis_repo,
        review_repo=review_repo,
        results=analysis_edit_service,
    )
    analysis_edit_service.set_result_listener(page_review_service)
    library_service = LibraryService(
        document_repo=repos.document_repo,
        analysis_repo=repos.analysis_repo,
        current_analysis=current_analysis,
        review_repo=review_repo,
        results=analysis_edit_service,
        graph_writer=graph_writer,
    )
    # Doc-centric chunks (#256).
    chunk_service = ChunkService(
        chunk_repo=repos.chunk_repo,
        document_repo=repos.document_repo,
        current_result_service=analysis_edit_service,
        chunker=build_chunker(),
    )
    version_service = _build_version_service(repos, current_analysis)

    # 0.6.1 — Document versions (#267): frozen (analysis, chunks)
    # snapshots written on each version-creating trigger.
    analysis_service.set_version_recorder(version_service)
    chunk_service.set_version_recorder(version_service)
    return _AnalysisServices(
        analysis_service=analysis_service,
        analysis_edit_service=analysis_edit_service,
        page_review_service=page_review_service,
        library_service=library_service,
        chunk_service=chunk_service,
        version_service=version_service,
    )


def _build_analysis_edit_service(
    repos: Repositories, current_analysis: CurrentAnalysisResolver, graph_writer
) -> AnalysisEditService:
    return AnalysisEditService(
        analysis_repo=repos.analysis_repo,
        document_repo=repos.document_repo,
        analysis_state_repo=repos.document_analysis_repo,
        current_analysis=current_analysis,
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
        graph_writer=graph_writer,
        chunk_repo=repos.chunk_repo,
    )


def _build_version_service(
    repos: Repositories, current_analysis: CurrentAnalysisResolver
) -> VersionService:
    return VersionService(
        version_repo=SqliteDocumentVersionRepository(),
        chunk_repo=repos.chunk_repo,
        document_repo=repos.document_repo,
        analysis_repo=repos.analysis_repo,
        analysis_state_repo=repos.document_analysis_repo,
        current_analysis=current_analysis,
    )


@dataclass(frozen=True)
class _FileServices:
    """The services that touch an uploaded file, over one shared file store."""

    document_service: DocumentService
    preview_service: PreviewService
    export_service: ExportService


def _build_file_services(
    repos: Repositories,
    current_result_service: AnalysisEditService,
    *,
    active_settings: Settings | None = None,
) -> _FileServices:
    # One file store for every service that touches an uploaded file.
    file_store = build_document_file_store(active_settings)
    return _FileServices(
        document_service=build_document_service(
            repos,
            file_store=file_store,
            active_settings=active_settings,
        ),
        preview_service=PreviewService(
            documents=repos.document_repo,
            files=file_store,
            rasterizer=PdfPageRasterizer(),
            inspector=PdfiumInspector(),
            cache=PreviewCache(),
        ),
        export_service=ExportService(
            document_repo=repos.document_repo,
            analysis_repo=repos.analysis_repo,
            current_result_service=current_result_service,
            file_store=file_store,
            doclang_serializer=DoclingDocLangSerializer(),
        ),
    )


@dataclass(frozen=True)
class _StoreServices:
    """The services over the vector and graph stores a document is pushed to."""

    store_service: StoreService
    chunk_push_service: ChunkPushService


def _build_store_services(
    repos: Repositories, backend_resolver, ingestion_service: IngestionService | None
) -> _StoreServices:
    return _StoreServices(
        store_service=StoreService(
            store_repo=repos.store_repo,
            link_repo=repos.link_repo,
            document_repo=repos.document_repo,
            backend_resolver=backend_resolver,
        ),
        chunk_push_service=ChunkPushService(
            chunk_repo=repos.chunk_repo,
            chunk_push_repo=SqliteChunkPushRepository(),
            document_repo=repos.document_repo,
            ingestion_service=ingestion_service,
            store_repo=repos.store_repo,
            link_repo=repos.link_repo,
            backend_resolver=backend_resolver,
        ),
    )


@dataclass(frozen=True)
class _StructureServices:
    """The document's structure: its element tree, and its graph when Neo4j is wired."""

    document_tree_service: DocumentTreeService
    graph_service: GraphService


def _build_structure_services(
    repos: Repositories, current_result_service: AnalysisEditService, graph_reader
) -> _StructureServices:
    return _StructureServices(
        document_tree_service=DocumentTreeService(
            document_repo=repos.document_repo,
            analysis_repo=repos.analysis_repo,
            tree_reader=DoclingTreeReader(),
            current_result_service=current_result_service,
        ),
        # 0.6.1 (#audit-01) — GraphService serves /graph so api/graph.py
        # stops reaching into infra. Reader is None without Neo4j (503).
        graph_service=GraphService(graph_reader=graph_reader),
    )
