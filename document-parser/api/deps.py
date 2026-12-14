"""Shared FastAPI dependencies, resolved from the typed `AppState` container.

Each accessor narrows one optional slot of `api.state.AppState` and raises the
status that endpoint documents when the subsystem is not wired — so routers
receive a non-optional service and never touch `app.state` themselves.
"""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Query

from api.state import AppState, get_app_state, require
from domain.chat import ChatLevel, ChatOffError
from domain.ports import CurrentAnalysisReader
from services.analysis_edit_service import AnalysisEditService
from services.analysis_service import AnalysisService
from services.app_config_service import AppConfigService
from services.ask_service import AskService
from services.chat_conversation_service import ChatConversationService
from services.chat_turn_runner import ChatTurnRunner
from services.chunk_push_service import ChunkPushService
from services.chunk_service import ChunkService
from services.document_service import DocumentService
from services.document_tree_service import DocumentTreeService
from services.export_service import ExportService
from services.graph_service import GraphService
from services.ingestion_service import IngestionService
from services.library_service import LibraryService
from services.mcp_config_service import McpConfigService
from services.page_review_service import PageReviewService
from services.preview_service import PreviewService
from services.sample_document_service import SampleDocumentService
from services.store_service import StoreService
from services.tag_service import TagService
from services.version_service import VersionService

# `?analysisId=` on a document route: the analysis to read, or None for the
# document's current one.
AnalysisIdQuery = Annotated[str | None, Query(alias="analysisId")]

AppStateDep = Annotated[AppState, Depends(get_app_state)]

# Said when a write to the runtime settings lacks the admin token (#466).
SETTINGS_LOCKED = (
    "Settings are locked: this server has an admin token. Unlock Settings with it to change them."
)


def is_settings_admin(
    state: AppStateDep,
    admin_token: Annotated[str | None, Header(alias="X-Admin-Token")] = None,
) -> bool:
    """Whether the request may change the runtime settings (#466): always
    when the server has no admin token, otherwise only with that token,
    compared in constant time."""
    expected = state.admin_token
    if not expected:
        return True
    return admin_token is not None and hmac.compare_digest(admin_token.encode(), expected.encode())


SettingsAdminDep = Annotated[bool, Depends(is_settings_admin)]

# Said when a store is changed on a deployment that allows no configuration.
STORES_READ_ONLY = "Stores are read-only on this deployment."


def require_settings_admin(admin: SettingsAdminDep) -> None:
    """Refuse a write to the runtime settings without the admin token (401)."""
    if not admin:
        raise HTTPException(status_code=401, detail=SETTINGS_LOCKED)


def require_store_admin(state: AppStateDep, admin: SettingsAdminDep) -> None:
    """Guard what changes a store or connects to its backend: refused on a
    read-only deployment (403), and without the admin token when the server
    has one (401), as the runtime settings are."""
    if state.read_only:
        raise HTTPException(status_code=403, detail=STORES_READ_ONLY)
    require_settings_admin(admin)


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


def get_tag_service(state: AppStateDep) -> TagService:
    return require(state.tag_service, detail="Tag service not available")


TagServiceDep = Annotated[TagService, Depends(get_tag_service)]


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


def read_chat_level(state: AppState) -> ChatLevel:
    """How far Chat goes on this server: off without a ranker, and on a
    read-only deployment, where every visitor would share the conversations."""
    if state.read_only or state.chat_service is None:
        return "off"
    return state.chat_service.level


def get_chat_service(state: AppStateDep) -> ChatConversationService:
    """Chat, where it runs: not hidden (CHAT_MODE), and not off."""
    if not state.chat_visible or read_chat_level(state) == "off":
        raise ChatOffError("Chat does not run on this server")
    return require(state.chat_service, detail="Chat service not available")


ChatServiceDep = Annotated[ChatConversationService, Depends(get_chat_service)]


def get_chat_turn_runner(
    state: AppStateDep,
    # Not used: asked for, so that the runner is refused where the conversations are.
    _service: ChatServiceDep,
) -> ChatTurnRunner:
    return require(state.chat_turn_runner, detail="Chat turn runner not available")


ChatTurnRunnerDep = Annotated[ChatTurnRunner, Depends(get_chat_turn_runner)]


def get_app_config_service(state: AppStateDep) -> AppConfigService:
    return require(state.app_config_service, detail="App config service not available")


AppConfigServiceDep = Annotated[AppConfigService, Depends(get_app_config_service)]


def get_mcp_config_service(state: AppStateDep) -> McpConfigService:
    return require(state.mcp_config_service, detail="MCP config service not available")


McpConfigServiceDep = Annotated[McpConfigService, Depends(get_mcp_config_service)]
