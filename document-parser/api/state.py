"""Typed application state container (#306 review).

FastAPI's `app.state` is an untyped namespace: every read is a `getattr` that
returns `Any`, so a typo surfaces as an `AttributeError` at request time and no
checker can help. This module replaces that with a single frozen `AppState`
holding the wired services, published once on `app.state.container` by
`bootstrap.AppStateBuilder`, and read through the typed `get_app_state`
dependency.

Fields are `X | None` because state is legitimately partial: the container is
absent before wiring (tests that mount one router), and some subsystems are
genuinely optional at runtime (`ingestion_service` without `EMBEDDING_URL`). `api.deps` narrows each one and
raises the endpoint's documented status when it is missing, so routers keep
receiving non-optional services.

The container is immutable on purpose: runtime rewiring (the rebuild of Ask
when its model changes, #317) publishes a *new* container via `dataclasses.replace`, a single atomic
rebind. In-flight requests keep the container they resolved and finish on it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, Request

if TYPE_CHECKING:
    from domain.ports import (
        Authorizer,
        CurrentAnalysisReader,
        OrgMemberRepository,
        RequestAuthenticator,
        ResourceAccessResolver,
        TokenVerifier,
    )
    from services.access_request_service import AccessRequestService
    from services.analysis_edit_service import AnalysisEditService
    from services.analysis_service import AnalysisService
    from services.api_key_service import ApiKeyService
    from services.app_config_service import AppConfigService
    from services.ask_service import AskService
    from services.chunk_push_service import ChunkPushService
    from services.chunk_service import ChunkService
    from services.document_service import DocumentService
    from services.document_share_service import DocumentShareService
    from services.document_tools import DocumentTools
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


@dataclass(frozen=True)
class AppState:
    """Everything the HTTP layer may reach for, wired at boot.

    Only what is consumed outside the composition root lives here — pure
    wiring intermediates (converter, chunker, tree reader, graph driver,
    backend resolver) stay locals of the builder.
    """

    # The rule naming a document's current analysis, read by the document route.
    current_analysis: CurrentAnalysisReader | None = None

    # Use-case services.
    document_service: DocumentService | None = None
    preview_service: PreviewService | None = None
    analysis_service: AnalysisService | None = None
    analysis_edit_service: AnalysisEditService | None = None
    # Static rollout flag for the analysis editor, copied from Settings at boot.
    analysis_editor_enabled: bool = True
    # The token writes to the runtime settings need (#466); None: they need none.
    admin_token: str | None = field(default=None, repr=False)
    # A deployment where nothing is configured at runtime (the Hugging Face Space).
    read_only: bool = False
    export_service: ExportService | None = None
    # The documents list's view of each document's analyses (#460).
    library_service: LibraryService | None = None
    # Verified pages of an analysis (#459).
    page_review_service: PageReviewService | None = None
    # The sample document (#458): its service, and the flag that offers it.
    sample_document_service: SampleDocumentService | None = None
    sample_document_enabled: bool = True
    store_service: StoreService | None = None
    chunk_service: ChunkService | None = None
    chunk_push_service: ChunkPushService | None = None
    document_tree_service: DocumentTreeService | None = None
    graph_service: GraphService | None = None
    version_service: VersionService | None = None
    ingestion_service: IngestionService | None = None
    # Document navigation (map / read / cite / show) — consumed by the MCP
    # adapter, and by the HTTP layer the day it grows an outline route.
    document_tools: DocumentTools | None = None
    # Ask (#462): rebuilt in place when the model or the reading budgets
    # change in Settings.
    ask_service: AskService | None = None
    app_config_service: AppConfigService | None = None
    # MCP runtime config (#364) — owns the `document_tools` rebuild.
    mcp_config_service: McpConfigService | None = None
    # Whether the mounted `/mcp` answers. Turned off in Settings, it answers
    # 503; True until the MCP config is wired, so boot order changes nothing.
    mcp_serving: bool = True

    # Authentication, authorization, and caller identity resolution.
    request_authenticator: RequestAuthenticator | None = None
    token_verifier: TokenVerifier | None = None
    authorizer: Authorizer | None = None
    api_key_service: ApiKeyService | None = None
    auth_config: dict[str, Any] | None = None
    resource_access_resolver: ResourceAccessResolver | None = None
    org_member_repo: OrgMemberRepository | None = None
    workspace_service: WorkspaceService | None = None
    document_share_service: DocumentShareService | None = None
    share_link_service: ShareLinkService | None = None
    group_service: GroupService | None = None
    access_request_service: AccessRequestService | None = None


def get_app_state(request: Request) -> AppState:
    """Typed accessor for the wired container.

    Raises 503 when nothing was published — the app is being served before (or
    without) `AppStateBuilder`, which is a wiring bug rather than a user error.
    """
    state = getattr(request.app.state, "container", None)
    if state is None:
        raise HTTPException(status_code=503, detail="Application state not wired")
    return state


def require[T](value: T | None, *, detail: str, status_code: int = 503) -> T:
    """Narrow an optional slot to its service, or fail with the documented status."""
    if value is None:
        raise HTTPException(status_code=status_code, detail=detail)
    return value
