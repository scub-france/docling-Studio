"""Pydantic schemas — API request/response DTOs.

All responses use camelCase serialization to match the existing frontend contract
(originally served by the Spring Boot backend).
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
)

from domain.analysis_editing import CommandType
from domain.app_config import (
    MAX_ITERATIONS_MAX,
    MAX_ITERATIONS_MIN,
    ConfigSource,
    LLMHostProbeResult,
    ReasoningConfigView,
)
from domain.identity import AuthMode
from domain.value_objects import (
    ReasoningStep,
    ReasoningStepKind,
    ReasoningStepPayload,
    ReasoningTrace,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    # Only the `from_*` constructors name these — no model field does, so
    # Pydantic never resolves them.
    from domain.feature_flags import FlagOverride, FlagResolution
    from domain.google_drive import (
        DriveConnection,
        DriveFolderListing,
        DriveSisterFile,
    )
    from domain.identity import Principal
    from domain.mcp_config import McpRuntimeConfigView, McpServerStatus
    from services.feature_flag_admin_service import (
        FeatureFlagAdminView,
        FlagAdminEntryView,
    )

# Document lifecycle status — currently single-state (uploaded). Kept as a
# constant so future statuses (e.g. "archived", "deleted") can extend the
# vocabulary without hunting magic strings across the codebase.
DOCUMENT_STATUS_UPLOADED = "uploaded"


def _to_camel(name: str) -> str:
    parts = name.split("_")
    return parts[0] + "".join(w.capitalize() for w in parts[1:])


class _CamelModel(BaseModel):
    """Base model that serializes field names to camelCase."""

    model_config = ConfigDict(
        alias_generator=_to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
    )


class HealthResponse(_CamelModel):
    status: str
    version: str
    engine: str
    deployment_mode: str
    database: str
    max_page_count: int | None = None
    max_file_size_mb: int | None = None
    max_paste_image_size_mb: int | None = None
    paste_allowed_image_types: list[str] = Field(default_factory=list)
    ingestion_available: bool = False
    # True when the live-reasoning runner (docling-agent + Ollama) is
    # available: REASONING_ENABLED=true AND deps importable. Doesn't imply
    # Ollama itself is reachable — that's checked per-call.
    reasoning_available: bool = False
    # ASK_MODE: "hidden" or "visible". Whether the UI shows Ask at all, apart
    # from whether the runner is wired (`reasoning_available`).
    ask_mode: str = "hidden"
    # 0.6.1 — Surface flags (#257). Master flags select which surface(s)
    # the frontend exposes. Defaults match the production target (RAG only).
    studio_mode_enabled: bool = False
    rag_pipeline_enabled: bool = True
    # 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257). Default true
    # so frontends pointed at an older backend keep every mode visible.
    inspect_mode_enabled: bool = True
    linked_mode_enabled: bool = True
    # Independent rollout flag for the analysis editor UI and API.
    analysis_editor_enabled: bool = True


class DocStoreLinkResponse(_CamelModel):
    """Per-store ingestion link surfaced on a document (#283 fix).

    The frontend has shipped a `Document.storeLinks` type since #224
    but the backend was never actually populating it — only the
    audit log (`chunk_pushes`) was. The Ingest tab redesign uncovered
    this gap (modal showed NotPushed even when history listed pushes).
    The `store` field carries the store slug (stable identity used
    by the frontend's `link.store` lookup); `state` mirrors the
    `DocumentStoreLinkState` enum values.
    """

    store: str
    state: str
    pushed_at: str | None = None


class DocumentResponse(_CamelModel):
    id: str
    filename: str
    status: str = DOCUMENT_STATUS_UPLOADED
    content_type: str | None = None
    file_size: int | None = None
    page_count: int | None = None
    created_at: str | datetime
    # 0.6.0 — Document lifecycle state machine (#202). The lifecycle
    # describes the document as a whole; `status` above is kept for
    # backwards compat and currently still maps to `DOCUMENT_STATUS_UPLOADED`.
    lifecycle_state: str = "Uploaded"
    lifecycle_state_at: str | datetime | None = None
    # 0.6.1 (#283) — per-store ingestion state. Always present on
    # `GET /api/documents/{id}`; the list endpoint omits it to keep
    # the listing payload light (callers that need it can drill in).
    store_links: list[DocStoreLinkResponse] | None = None
    # 0.7.4 (02-2.3.1) — the analysis the document workspace, the editor,
    # chunking, exports, Ask and the MCP tools read by default (its active
    # selection). Only on `GET /api/documents/{id}`; None when it has none.
    current_analysis_id: str | None = None


class PageSizeResponse(_CamelModel):
    """Size of one page of a document's PDF, in points (#352)."""

    page_number: int
    width: float
    height: float


class AnalysisResponse(_CamelModel):
    id: str
    document_id: str = ""
    document_filename: str | None = None
    status: str
    content_markdown: str | None = None
    content_html: str | None = None
    pages_json: str | None = None
    chunks_json: str | None = None
    has_document_json: bool = False
    error_message: str | None = None
    progress_current: int | None = None
    progress_total: int | None = None
    started_at: str | datetime | None = None
    completed_at: str | datetime | None = None
    created_at: str | datetime


# Editor request bounds (08 MIN). Far above any real document, low enough that
# one request cannot make the replay engine chew on megabytes of junk.
# An element id is "<analysis id>:#/texts/<n>", about 60 characters.
MAX_ELEMENT_ID_LENGTH = 1_000
# A text element is a paragraph, a heading or a merge of a few of them; a
# million characters is a 300-page book in one element.
MAX_ELEMENT_TEXT_LENGTH = 1_000_000
# A merge separator is a space or a line break.
MAX_SEPARATOR_LENGTH = 1_000
# A 1,000-page document has some tens of thousands of elements.
MAX_ELEMENT_IDS = 100_000
# The commands a user makes between two saves.
MAX_EDIT_COMMANDS = 10_000

ElementId = Annotated[str, Field(max_length=MAX_ELEMENT_ID_LENGTH)]


class ReplaceTextEditRequest(_CamelModel):
    type: Literal["replaceText"]
    element_id: ElementId
    text: str = Field(max_length=MAX_ELEMENT_TEXT_LENGTH)


class MergeTextEditRequest(_CamelModel):
    type: Literal["mergeText"]
    element_ids: list[ElementId] = Field(max_length=MAX_ELEMENT_IDS)
    separator: str = Field(default=" ", max_length=MAX_SEPARATOR_LENGTH)


class SetHeadingLevelEditRequest(_CamelModel):
    type: Literal["setHeadingLevel"]
    element_id: ElementId
    level: int


class MoveElementEditRequest(_CamelModel):
    type: Literal["moveElement"]
    element_id: ElementId
    target_element_id: ElementId
    placement: Literal["before", "after", "inside"]


class DeleteElementEditRequest(_CamelModel):
    type: Literal["deleteElement"]
    element_id: ElementId


class DeleteElementsEditRequest(_CamelModel):
    type: Literal["deleteElements"]
    element_ids: list[ElementId] = Field(max_length=MAX_ELEMENT_IDS)


AnalysisEditCommandRequest = Annotated[
    ReplaceTextEditRequest
    | MergeTextEditRequest
    | SetHeadingLevelEditRequest
    | MoveElementEditRequest
    | DeleteElementEditRequest
    | DeleteElementsEditRequest,
    Field(discriminator="type"),
]


class AnalysisEditRequest(_CamelModel):
    commands: list[AnalysisEditCommandRequest] = Field(
        default_factory=list, max_length=MAX_EDIT_COMMANDS
    )
    expected_applied_through_sequence: int = 0


# The editor responses forbid unknown keys: the model is decoded from the JSON
# `infra/docling_projector.py` writes, and a key it adds without this contract
# must fail the API tests rather than vanish from the response.


class EditorProvenanceResponse(_CamelModel):
    """Where an element sits: a page and a [left, top, right, bottom] box."""

    model_config = ConfigDict(extra="forbid")

    page: int
    bbox: tuple[float, float, float, float]


class EditorElementResponse(_CamelModel):
    """One element of the editor model, as the projector emits it.

    Every key is always emitted; the nullable ones carry null, not absence.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    self_ref: str
    parent_id: str | None
    type: str
    # None for groups and pictures; a table's text is its Markdown.
    text: str | None
    heading_level: int | None
    children: list[str]
    provenance: list[EditorProvenanceResponse]
    editable: bool
    supported_operations: list[CommandType]
    non_editable_reason: str | None


class AnalysisEditorModelResponse(_CamelModel):
    model_config = ConfigDict(extra="forbid")

    base_analysis_id: str
    elements: list[EditorElementResponse]


class EditorTreeNodeResponse(_CamelModel):
    """A node of the editor outline: body items nested under their headings."""

    model_config = ConfigDict(extra="forbid")

    element_id: str
    type: str
    label: str
    children: list[EditorTreeNodeResponse]


# Forward-ref resolution (children references the same class).
EditorTreeNodeResponse.model_rebuild()


class AnalysisEditorResponse(_CamelModel):
    model_config = ConfigDict(extra="forbid")

    model: AnalysisEditorModelResponse
    tree: list[EditorTreeNodeResponse]
    reading_order: list[str] = Field(default_factory=list)
    result: AnalysisResponse
    applied_through_sequence: int
    chunks_stale: bool


class AnalysisEditSaveResponse(_CamelModel):
    result: AnalysisResponse
    base_analysis_id: str
    applied_through_sequence: int
    chunks_stale: bool


class AnalysisEditHistoryActionRequest(_CamelModel):
    active: bool
    expected_applied_through_sequence: int


# A stored command's payload: the fields of its request model, without `type`
# and without the bounds: what was stored must read back whatever the request
# limits become.
# Payloads are written with every key (`_to_edit_commands`, the history
# toggle); with unknown keys forbidden, each one matches exactly one model.
# tests/test_schemas.py keeps each one in step with its request.


class _StoredPayload(_CamelModel):
    model_config = ConfigDict(extra="forbid")


class ReplaceTextPayloadResponse(_StoredPayload):
    element_id: str
    text: str


class MergeTextPayloadResponse(_StoredPayload):
    element_ids: list[str]
    separator: str


class SetHeadingLevelPayloadResponse(_StoredPayload):
    element_id: str
    level: int


class MoveElementPayloadResponse(_StoredPayload):
    element_id: str
    target_element_id: str
    placement: Literal["before", "after", "inside"]


class DeleteElementPayloadResponse(_StoredPayload):
    element_id: str


class DeleteElementsPayloadResponse(_StoredPayload):
    element_ids: list[str]


class SetCommandActivePayloadResponse(_StoredPayload):
    """A revert (`active: false`) or reapply of the saved edit `targetSequence`."""

    target_sequence: int
    active: bool


# A plain union: the payload carries no `type` key to discriminate on.
EditCommandPayloadResponse = (
    ReplaceTextPayloadResponse
    | MergeTextPayloadResponse
    | SetHeadingLevelPayloadResponse
    | MoveElementPayloadResponse
    | DeleteElementPayloadResponse
    | DeleteElementsPayloadResponse
    | SetCommandActivePayloadResponse
)


class AnalysisEditHistoryEntryResponse(_CamelModel):
    id: str
    sequence: int
    command_version: int
    command_type: str
    payload: EditCommandPayloadResponse
    command_hash: str
    created_at: str | datetime
    active: bool | None = None


class AnalysisSummaryResponse(_CamelModel):
    """An analysis without its content, to follow many statuses at once (#354)."""

    id: str
    document_id: str
    document_filename: str | None = None
    status: str
    error_message: str | None = None
    progress_current: int | None = None
    progress_total: int | None = None
    started_at: str | datetime | None = None
    completed_at: str | datetime | None = None
    created_at: str | datetime


class PipelineOptionsRequest(BaseModel):
    """Docling pipeline configuration options."""

    model_config = ConfigDict(populate_by_name=True)

    do_ocr: bool = Field(default=True, validation_alias=AliasChoices("do_ocr", "doOcr"))
    do_table_structure: bool = Field(
        default=True, validation_alias=AliasChoices("do_table_structure", "doTableStructure")
    )
    table_mode: str = Field(
        default="accurate", validation_alias=AliasChoices("table_mode", "tableMode")
    )
    do_code_enrichment: bool = Field(
        default=False, validation_alias=AliasChoices("do_code_enrichment", "doCodeEnrichment")
    )
    do_formula_enrichment: bool = Field(
        default=False, validation_alias=AliasChoices("do_formula_enrichment", "doFormulaEnrichment")
    )
    do_picture_classification: bool = Field(
        default=False,
        validation_alias=AliasChoices("do_picture_classification", "doPictureClassification"),
    )
    do_picture_description: bool = Field(
        default=False,
        validation_alias=AliasChoices("do_picture_description", "doPictureDescription"),
    )
    generate_picture_images: bool = Field(
        default=False,
        validation_alias=AliasChoices("generate_picture_images", "generatePictureImages"),
    )
    generate_page_images: bool = Field(
        default=False, validation_alias=AliasChoices("generate_page_images", "generatePageImages")
    )
    images_scale: float = Field(
        default=1.0, validation_alias=AliasChoices("images_scale", "imagesScale")
    )

    @field_validator("table_mode")
    @classmethod
    def validate_table_mode(cls, v: str) -> str:
        if v not in ("accurate", "fast"):
            raise ValueError('table_mode must be "accurate" or "fast"')
        return v

    @field_validator("images_scale")
    @classmethod
    def validate_images_scale(cls, v: float) -> float:
        if v <= 0 or v > 10:
            raise ValueError("images_scale must be between 0 (exclusive) and 10")
        return v


class ChunkingOptionsRequest(BaseModel):
    """Docling chunking configuration options."""

    model_config = ConfigDict(populate_by_name=True)

    chunker_type: str = Field(
        default="hybrid", validation_alias=AliasChoices("chunker_type", "chunkerType")
    )
    max_tokens: int = Field(default=512, validation_alias=AliasChoices("max_tokens", "maxTokens"))
    merge_peers: bool = Field(
        default=True, validation_alias=AliasChoices("merge_peers", "mergePeers")
    )
    repeat_table_header: bool = Field(
        default=True, validation_alias=AliasChoices("repeat_table_header", "repeatTableHeader")
    )

    @field_validator("chunker_type")
    @classmethod
    def validate_chunker_type(cls, v: str) -> str:
        if v not in ("hybrid", "hierarchical"):
            raise ValueError('chunker_type must be "hybrid" or "hierarchical"')
        return v

    @field_validator("max_tokens")
    @classmethod
    def validate_max_tokens(cls, v: int) -> int:
        if v < 64 or v > 8192:
            raise ValueError("max_tokens must be between 64 and 8192")
        return v


class ChunkBboxResponse(_CamelModel):
    page: int
    bbox: list[float]


class ChunkResponse(_CamelModel):
    text: str
    headings: list[str] = []
    source_page: int | None = None
    token_count: int = 0
    bboxes: list[ChunkBboxResponse] = []
    modified: bool = False
    deleted: bool = False


class UpdateChunkTextRequest(BaseModel):
    text: str


class CreateAnalysisRequest(BaseModel):
    documentId: str = Field(validation_alias=AliasChoices("documentId", "document_id"))
    pipelineOptions: PipelineOptionsRequest | None = Field(
        default=None, validation_alias=AliasChoices("pipelineOptions", "pipeline_options")
    )
    chunkingOptions: ChunkingOptionsRequest | None = Field(
        default=None, validation_alias=AliasChoices("chunkingOptions", "chunking_options")
    )


class ImportAnalysisRequest(BaseModel):
    """A completed analysis supplied as a serialized DoclingDocument."""

    documentId: str = Field(validation_alias=AliasChoices("documentId", "document_id"))
    document: dict


class RechunkRequest(BaseModel):
    chunkingOptions: ChunkingOptionsRequest = Field(
        validation_alias=AliasChoices("chunkingOptions", "chunking_options")
    )


class IngestionResponse(_CamelModel):
    doc_id: str
    chunks_indexed: int
    embedding_dimension: int


class IngestionStatusResponse(_CamelModel):
    available: bool
    opensearch_connected: bool = False


class SearchResultItem(_CamelModel):
    """A single search result with content and metadata."""

    doc_id: str
    filename: str
    content: str
    chunk_index: int
    page_number: int
    score: float
    headings: list[str] = []
    highlights: list[str] = []


class SearchResponse(_CamelModel):
    results: list[SearchResultItem]
    total: int
    query: str


# ---------------------------------------------------------------------------
# Stores (#251)
# ---------------------------------------------------------------------------


class StoreInfoResponse(_CamelModel):
    """Read model for `GET /api/stores`."""

    name: str
    slug: str
    type: str
    embedder: str
    is_default: bool
    document_count: int
    chunk_count: int
    connected: bool
    error_message: str | None = None


class StoreResponse(_CamelModel):
    """Detailed read model for `GET /api/stores/{slug}`.

    Connection identity (#279) is exposed via `connectionUri` /
    `connectionUsername`. The password is **never** serialised — the
    response carries a `hasConnectionPassword` boolean indicator so
    the UI can show "password set" without ever seeing the value.
    """

    id: str
    name: str
    slug: str
    kind: str
    embedder: str
    is_default: bool
    config: dict
    connection_uri: str | None = None
    connection_username: str | None = None
    has_connection_password: bool = False
    created_at: str | datetime


class StoreCreateRequest(_CamelModel):
    """Create a store (#251) + optional connection identity (#279).

    `connectionPassword` is write-only — it never appears on a
    response. Empty string is treated as "no password" (= NULL on
    the column).
    """

    name: str
    slug: str
    kind: str
    embedder: str
    config: dict = Field(default_factory=dict)
    is_default: bool = False
    connection_uri: str | None = None
    connection_username: str | None = None
    connection_password: str | None = None


class StoreUpdateRequest(_CamelModel):
    """Partial update — every field is optional. Use `slug` to rename.

    For `connectionPassword` (#279):
      - `None` (field absent) → leave the existing seal untouched
      - empty string `""` → clear the password (NULL the column)
      - non-empty string → seal the new value
    """

    name: str | None = None
    slug: str | None = None
    kind: str | None = None
    embedder: str | None = None
    config: dict | None = None
    is_default: bool | None = None
    connection_uri: str | None = None
    connection_username: str | None = None
    connection_password: str | None = None


class StoreTestConnectionResponse(_CamelModel):
    """Result of `POST /api/stores/{slug}/test-connection` (#279)."""

    ok: bool
    error_message: str | None = None


class StoreDocEntryResponse(_CamelModel):
    doc_id: str
    filename: str
    state: str
    chunk_count: int
    pushed_at: str | None = None


# ---------------------------------------------------------------------------
# Doc-centric chunks (#256) — canonical chunkset, distinct from analysis chunks
# ---------------------------------------------------------------------------


class ChunkDocItemResponse(_CamelModel):
    """Wire shape for a chunk's source element reference (Docling `self_ref` + label)."""

    self_ref: str
    label: str


class DocChunkResponse(_CamelModel):
    """Canonical doc chunk — wire shape consumed by `features/chunks` on the front.

    Carries `bboxes` and `docItems` (#264) so the Linked view can correlate
    a chunk card with the element bboxes drawn on the page preview.
    """

    id: str
    doc_id: str
    sequence: int
    text: str
    headings: list[str] = []
    source_page: int | None = None
    token_count: int | None = None
    bboxes: list[ChunkBboxResponse] = []
    doc_items: list[ChunkDocItemResponse] = []
    created_at: str | datetime
    updated_at: str | datetime


class AddChunkRequest(_CamelModel):
    text: str
    after_id: str | None = None


class UpdateChunkRequest(_CamelModel):
    """Either or both fields. Empty body is a 400 — handled in the router."""

    text: str | None = None
    title: str | None = None  # surfaced as first heading; future: dedicated field


class SplitChunkRequest(_CamelModel):
    cursor_offset: int


class MergeChunksRequest(_CamelModel):
    ids: list[str]


class DocRechunkRequest(_CamelModel):
    """Optional chunking options. Empty body uses defaults."""

    chunking_options: ChunkingOptionsRequest | None = None


class DocTreeNodeResponse(_CamelModel):
    ref: str
    type: str
    label: str
    children: list[DocTreeNodeResponse] = []


# Forward-ref resolution (children references the same class).
DocTreeNodeResponse.model_rebuild()


class ChunkDiffResponse(_CamelModel):
    chunk_id: str
    status: str  # 'added' | 'modified' | 'removed' | 'unchanged'
    text_diff: str | None = None


class PushSummaryResponse(_CamelModel):
    embeds: int
    tokens: int


class PushChunksResponse(_CamelModel):
    push_id: str
    summary: PushSummaryResponse


class PushChunksRequest(_CamelModel):
    store: str


# ---------------------------------------------------------------------------
# Push history (#283) — newest-first paginated feed for the Ingest tab.
# ---------------------------------------------------------------------------


class ChunkPushEntryResponse(_CamelModel):
    """One row of the document's push history.

    `storeSlug` / `storeName` / `storeKind` are None when the store
    row was deleted after the push — the audit log survives, the
    UI shows a "deleted store" badge.
    """

    id: str
    document_id: str
    store_id: str
    store_slug: str | None = None
    store_name: str | None = None
    store_kind: str | None = None
    chunkset_hash: str
    chunk_count: int
    pushed_at: str | None = None


class ChunkPushListResponse(_CamelModel):
    """Paginated envelope for `GET /api/documents/{id}/chunks/pushes`."""

    items: list[ChunkPushEntryResponse]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Document versions (#267) — frozen (analysis_id, chunks_snapshot) pairs.
# ---------------------------------------------------------------------------


class DocumentVersionResponse(_CamelModel):
    """Frozen pair surfaced by the workspace History drawer."""

    id: str
    document_id: str
    kind: str  # "analysis" | "chunks"
    analysis_id: str | None = None
    chunks_source_analysis_id: str | None = None
    chunks_source_result_hash: str | None = None
    chunks_snapshot_size: int = 0  # number of chunks captured, not the raw JSON
    summary: str = ""
    created_at: str | datetime


# ---------------------------------------------------------------------------
# Reasoning (#303) — Parse-view trace timeline contract.
# ---------------------------------------------------------------------------


class ReasoningRunRequest(_CamelModel):
    """Body for `POST /api/documents/{id}/reasoning`.

    `modelId` is an optional per-run override; it falls back to the runner's
    configured default model. `_CamelModel` accepts both `modelId` (wire) and
    `model_id` (populate_by_name).
    """

    query: str
    model_id: str | None = None


class StepId(RootModel[str]):
    """Identifier of a trace step — `s{iteration}` ("s1", "s2", …).

    A `RootModel` rather than a bare `str` (#306 review): the id becomes a
    named type in the OpenAPI schema instead of yet another anonymous string,
    while serializing transparently as the string itself.
    """

    root: str


class ReasoningStepPayloadResponse(_CamelModel):
    """Raw iteration fields behind a trace step — what the debugger drawer
    expands. 1:1 mirror of `domain.value_objects.ReasoningStepPayload`;
    `_CamelModel` owns the snake_case → camelCase wire aliasing, so the UI
    still binds `payload.canAnswer`.
    """

    iteration: int = Field(description="1-based index of the loop iteration")
    section_ref: str = Field(description="Docling self_ref of the visited section")
    reason: str = Field(description="The model's stated motivation for this section")
    section_text_length: int = Field(description="Characters read from the section")
    can_answer: bool = Field(description="Whether the model could answer from this section")
    response: str = Field(description="The answer attempt produced at this step")
    duration_ms: int = Field(
        default=0,
        description="Step duration in milliseconds; 0 when upstream reported no timing",
    )

    @classmethod
    def from_payload(cls, payload: ReasoningStepPayload) -> ReasoningStepPayloadResponse:
        return cls(**asdict(payload))


class ReasoningStepResponse(_CamelModel):
    """One projected reasoning step rendered as a trace-timeline row."""

    id: StepId
    kind: ReasoningStepKind
    title: str = Field(description="Step label — the model's reason, truncated to 96 chars")
    summary: str
    payload: ReasoningStepPayloadResponse
    duration_ms: int = Field(default=0, description="Step duration in milliseconds")
    token_count: int = Field(
        default=0, description="Tokens consumed by the step; 0 until mellea exposes usage"
    )
    citations: list[str] = Field(
        default_factory=list, description="Docling self_refs this step cites"
    )

    @classmethod
    def from_step(cls, step: ReasoningStep) -> ReasoningStepResponse:
        return cls(
            id=StepId(step.id),
            kind=step.kind,
            title=step.title,
            summary=step.summary,
            payload=ReasoningStepPayloadResponse.from_payload(step.payload),
            duration_ms=step.duration_ms,
            token_count=step.token_count,
            citations=step.citations,
        )


class ReasoningTraceResponse(_CamelModel):
    """Wire shape for a completed reasoning run — answer + ordered steps +
    run-level timing/usage/model metadata."""

    answer: str
    converged: bool
    steps: list[ReasoningStepResponse]
    total_duration_ms: int = Field(description="Total run duration in milliseconds")
    tokens_in: int = 0
    tokens_out: int = 0
    model_id: str = ""

    @classmethod
    def from_trace(cls, trace: ReasoningTrace) -> ReasoningTraceResponse:
        """Project a domain `ReasoningTrace` onto its wire shape — the router
        maps no fields of its own (#306 review: keep the mapping with the
        model it produces)."""
        return cls(
            answer=trace.answer,
            converged=trace.converged,
            steps=[ReasoningStepResponse.from_step(step) for step in trace.steps],
            total_duration_ms=trace.total_duration_ms,
            tokens_in=trace.tokens_in,
            tokens_out=trace.tokens_out,
            model_id=trace.model_id,
        )


class ReasoningDiagnosticsResponse(_CamelModel):
    """Read-only reasoning-stack diagnostics (#317) — docling-agent
    provenance + effective availability, mirrored from
    `domain.app_config.ReasoningDiagnostics`."""

    deps_present: bool
    provenance: str
    available: bool


class ReasoningConfigSourcesResponse(_CamelModel):
    """Where each effective config value comes from — `env` (bootstrap
    default) or `db` (persisted override).

    A model rather than a `dict[str, str]` (#306 review): the four keys are
    known and closed, the `ConfigSource` literal is enforced instead of a bare
    `str`, and `_CamelModel` aliases the keys to camelCase for free — Pydantic
    does not alias dict *contents*, which previously forced the router to
    rename every key by hand.
    """

    enabled: ConfigSource
    ollama_host: ConfigSource
    model_id: ConfigSource
    max_iterations: ConfigSource


class ReasoningConfigResponse(_CamelModel):
    """Effective reasoning runtime config (#317)."""

    enabled: bool
    ollama_host: str
    model_id: str
    max_iterations: int = Field(
        ge=MAX_ITERATIONS_MIN,
        le=MAX_ITERATIONS_MAX,
        description="RAG loop iteration cap (count, not a duration)",
    )
    sources: ReasoningConfigSourcesResponse
    provider_type: str
    read_only: bool
    diagnostics: ReasoningDiagnosticsResponse

    @classmethod
    def from_view(cls, view: ReasoningConfigView) -> ReasoningConfigResponse:
        """Project the service's `ReasoningConfigView` onto its wire shape."""
        return cls(
            enabled=view.config.enabled,
            ollama_host=view.config.ollama_host,
            model_id=view.config.model_id,
            max_iterations=view.config.max_iterations,
            # Keys are the `ReasoningConfig` field names, which are exactly
            # this model's field names — `populate_by_name` accepts them.
            sources=ReasoningConfigSourcesResponse(**view.sources),
            provider_type=view.provider_type,
            read_only=view.read_only,
            diagnostics=ReasoningDiagnosticsResponse(**asdict(view.diagnostics)),
        )


class ReasoningConfigUpdateRequest(_CamelModel):
    """Body for `PUT /api/config/reasoning` — full-state replace (#317).

    All four knobs are required by design: the panel submits the whole form,
    sparse PATCH semantics were rejected in the design doc (§6-B).
    """

    enabled: bool
    ollama_host: str
    model_id: str
    max_iterations: int


class ReasoningProbeRequest(_CamelModel):
    """Body for `POST /api/config/reasoning/test`."""

    host: str


class ReasoningProbeResponse(_CamelModel):
    """Probe outcome — an unreachable host is a 200 with `reachable: false`."""

    reachable: bool
    models: list[str] = Field(default_factory=list)
    error: str | None = None

    @classmethod
    def from_result(cls, result: LLMHostProbeResult) -> ReasoningProbeResponse:
        return cls(**asdict(result))


# ---------------------------------------------------------------------------
# MCP (#364) — runtime config + the running server, for the admin panel.
# ---------------------------------------------------------------------------


class McpConfigSourcesResponse(_CamelModel):
    """Where each effective MCP value comes from — `env` or `db`."""

    max_rounds: ConfigSource
    max_read_tokens: ConfigSource
    studio_base_url: ConfigSource
    enabled: ConfigSource


class McpConfigDefaultsResponse(_CamelModel):
    """The environment's values: what each field returns to on a reset."""

    max_rounds: int
    max_read_tokens: int
    studio_base_url: str
    enabled: bool


class McpConfigResponse(_CamelModel):
    """Effective MCP runtime config (#364). No bounds on the fields: an env
    value outside the panel's bounds is still the effective one."""

    max_rounds: int = Field(description="Round cap (count, not a duration)")
    max_read_tokens: int = Field(description="Ceiling on one read, in tokens")
    studio_base_url: str
    # Whether the mounted server answers; off, `/mcp` answers 503.
    enabled: bool
    sources: McpConfigSourcesResponse
    read_only: bool
    defaults: McpConfigDefaultsResponse

    @classmethod
    def from_view(cls, view: McpRuntimeConfigView) -> McpConfigResponse:
        return cls(
            max_rounds=view.config.max_rounds,
            max_read_tokens=view.config.max_read_tokens,
            studio_base_url=view.config.studio_base_url,
            enabled=view.config.enabled,
            sources=McpConfigSourcesResponse(**view.sources),
            read_only=view.read_only,
            defaults=McpConfigDefaultsResponse(
                max_rounds=view.defaults.max_rounds,
                max_read_tokens=view.defaults.max_read_tokens,
                studio_base_url=view.defaults.studio_base_url,
                enabled=view.defaults.enabled,
            ),
        )


class McpConfigUpdateRequest(_CamelModel):
    """Body for `PUT /api/config/mcp` — full-state replace, like reasoning.

    Every field is required: an omitted base URL must not silently clear the
    deep links, an omitted switch must not turn the server back on. Send `""`
    to clear the links.
    """

    max_rounds: int
    max_read_tokens: int
    studio_base_url: str
    enabled: bool


class McpToolResponse(_CamelModel):
    name: str
    visibility: list[str]
    card: bool


class McpServerResponse(_CamelModel):
    """The MCP HTTP transport as mounted at boot (#364) — restart-only facts."""

    # MCP_ENABLED at boot: whether `/mcp` exists. Whether it answers is the
    # runtime config's `enabled`.
    enabled: bool
    path: str
    allowed_hosts: list[str]
    apps_enabled: bool
    citation_card: bool
    auth_mode: str
    resource_url: str
    tools: list[McpToolResponse]
    prompts: list[str]

    @classmethod
    def from_status(cls, status: McpServerStatus) -> McpServerResponse:
        return cls(
            enabled=status.enabled,
            path=status.path,
            allowed_hosts=list(status.allowed_hosts),
            apps_enabled=status.apps_enabled,
            citation_card=status.citation_card,
            auth_mode=status.auth_mode,
            resource_url=status.resource_url,
            tools=[
                McpToolResponse(name=t.name, visibility=list(t.visibility), card=t.card)
                for t in status.tools
            ],
            prompts=list(status.prompts),
        )


# ---------------------------------------------------------------------------
# Multi-tenant OIDC Authentication & OFREP v1 Feature Flags
# ---------------------------------------------------------------------------

StrictFlagValue = StrictBool | StrictInt | StrictFloat | StrictStr


class DevPersonaResponse(_CamelModel):
    """Pre-seeded developer persona surfaced when `AUTH_MODE=fake-oidc`."""

    id: str
    email: str
    display_name: str
    org_id: str
    org_name: str
    roles: list[str] = Field(default_factory=list)


class AuthConfigResponse(_CamelModel):
    """Public authentication discovery payload for `GET /api/auth/config`."""

    mode: AuthMode = "disabled"
    issuer_url: str | None = None
    client_id: str | None = None
    scopes: list[str] = Field(default_factory=list)
    personas: list[DevPersonaResponse] = Field(default_factory=list)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> AuthConfigResponse:
        if raw is None:
            return cls()
        return cls.model_validate(raw)


class PrincipalResponse(_CamelModel):
    """Authenticated caller identity returned by `GET /api/auth/me`."""

    user_id: str
    org_id: str
    roles: list[str] = Field(default_factory=list)
    email: str | None = None
    display_name: str | None = None
    issuer: str | None = None

    @classmethod
    def from_principal(cls, principal: Principal) -> PrincipalResponse:
        return cls(
            user_id=principal.user_id,
            org_id=principal.org_id,
            roles=sorted(principal.roles),
            email=principal.email,
            display_name=principal.display_name,
            issuer=principal.issuer,
        )


class OfrepFlagEvaluationResponse(_CamelModel):
    """Single evaluated flag payload conforming to OFREP v1."""

    key: str
    value: StrictFlagValue
    reason: str
    variant: str | None = None
    metadata: dict[str, StrictFlagValue] = Field(default_factory=dict)

    @classmethod
    def from_resolution(cls, resolution: FlagResolution) -> OfrepFlagEvaluationResponse:
        meta: dict[str, StrictFlagValue] = dict(resolution.metadata)
        if resolution.blocked_by is not None and "blockedBy" not in meta:
            meta["blockedBy"] = resolution.blocked_by
        return cls(
            key=resolution.key,
            value=resolution.value,
            reason=resolution.reason,
            variant=resolution.variant,
            metadata=meta,
        )


class OfrepBulkEvaluationResponse(_CamelModel):
    """Bulk evaluation response returned by `POST /api/ofrep/v1/evaluate/flags`."""

    flags: list[OfrepFlagEvaluationResponse] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Google Drive Integration (`/api/drive/*`)
# ---------------------------------------------------------------------------


class DriveConnectionStatusResponse(_CamelModel):
    """Per-`(org_id, user_id)` Google Drive connection state (`GET /api/drive/connection`)."""

    connected: bool
    mode: str
    account_email: str | None = None
    account_name: str | None = None
    scopes: list[str] = Field(default_factory=list)
    updated_at: str | None = None

    @classmethod
    def from_connection(
        cls,
        conn: DriveConnection | None,
        *,
        mode: str,
    ) -> DriveConnectionStatusResponse:
        if conn is None:
            return cls(
                connected=False,
                mode=mode,
                account_email=None,
                account_name=None,
                scopes=[],
                updated_at=None,
            )
        return cls(
            connected=True,
            mode=mode,
            account_email=conn.account_email,
            account_name=conn.account_name,
            scopes=list(conn.scopes),
            updated_at=conn.updated_at or None,
        )


class DriveAuthorizeUrlRequest(_CamelModel):
    """Body for `POST /api/drive/oauth/authorize-url`."""

    redirect_uri: str
    code_challenge: str | None = None


class DriveAuthorizeUrlResponse(_CamelModel):
    """Response for `POST /api/drive/oauth/authorize-url`."""

    authorization_url: str
    state: str


class DriveOAuthExchangeRequest(_CamelModel):
    """Body for `POST /api/drive/oauth/exchange`."""

    code: str
    redirect_uri: str | None = None
    state: str | None = None
    code_verifier: str | None = None


class DriveConnectFakeRequest(_CamelModel):
    """Optional body for `POST /api/drive/connect-fake` in `GOOGLE_DRIVE_MODE=fake`."""

    code: str | None = None
    email: str | None = None
    display_name: str | None = None


class DriveSisterFileResponse(_CamelModel):
    """Metadata of a paired `.docling.json` sister file sitting beside a Drive PDF."""

    id: str
    name: str
    size_bytes: int | None = None
    modified_time: str | None = None
    md5_checksum: str | None = None

    @classmethod
    def from_domain(cls, sister: DriveSisterFile) -> DriveSisterFileResponse:
        return cls(
            id=sister.id,
            name=sister.name,
            size_bytes=sister.size_bytes,
            modified_time=sister.modified_time,
            md5_checksum=sister.md5_checksum,
        )


class DriveFolderItemResponse(_CamelModel):
    """Child folder item in a Google Drive folder listing."""

    id: str
    name: str
    parent_id: str
    modified_time: str | None = None


class DrivePdfItemResponse(_CamelModel):
    """PDF item in a Drive folder listing with sister `.docling.json` pairing metadata."""

    id: str
    name: str
    parent_id: str
    size_bytes: int | None = None
    modified_time: str | None = None
    md5_checksum: str | None = None
    has_docling_sister: bool
    sister_file: DriveSisterFileResponse | None = None
    opened_document_id: str | None = None
    opened_analysis_id: str | None = None


class DriveFolderListingResponse(_CamelModel):
    """Paginated folder contents returned by `GET /api/drive/nodes`."""

    folder_id: str
    folders: list[DriveFolderItemResponse] = Field(default_factory=list)
    pdfs: list[DrivePdfItemResponse] = Field(default_factory=list)
    next_page_token: str | None = None

    @classmethod
    def from_listing(cls, listing: DriveFolderListing) -> DriveFolderListingResponse:
        return cls(
            folder_id=listing.folder_id,
            folders=[
                DriveFolderItemResponse(
                    id=folder.id,
                    name=folder.name,
                    parent_id=folder.parent_id,
                    modified_time=folder.modified_time,
                )
                for folder in listing.folders
            ],
            pdfs=[
                DrivePdfItemResponse(
                    id=pdf.id,
                    name=pdf.name,
                    parent_id=pdf.parent_id,
                    size_bytes=pdf.size_bytes,
                    modified_time=pdf.modified_time,
                    md5_checksum=pdf.md5_checksum,
                    has_docling_sister=pdf.has_docling_sister,
                    sister_file=(
                        DriveSisterFileResponse.from_domain(pdf.sister_file)
                        if pdf.sister_file is not None
                        else None
                    ),
                    opened_document_id=pdf.opened_document_id,
                    opened_analysis_id=pdf.opened_analysis_id,
                )
                for pdf in listing.pdfs
            ],
            next_page_token=listing.next_page_token,
        )


class OpenDriveAnalysisRequest(_CamelModel):
    """Optional body for `POST /api/drive/files/{file_id}/open-analysis`."""

    sister_file_id: str | None = None


class OpenDriveAnalysisResponse(_CamelModel):
    """Response for `POST /api/drive/files/{file_id}/open-analysis`."""

    document_id: str
    analysis_id: str
    filename: str
    page_count: int | None = None
    reused: bool


# ---------------------------------------------------------------------------
# Feature Flag Admin Dashboard (`/api/config/feature-flags`)
# ---------------------------------------------------------------------------


class FlagPreconditionResponse(_CamelModel):
    """Prerequisite value an ancestor flag must resolve to before a child flag applies."""

    flag: str
    equals: StrictFlagValue


class FlagOverrideCountsResponse(_CamelModel):
    """Visible DB override counts per scope for one feature flag."""

    global_count: int = Field(alias="global")
    org_count: int = Field(alias="org")
    user_count: int = Field(alias="user")


class FlagOverrideResponse(_CamelModel):
    """One persisted runtime feature-flag override row."""

    scope_type: Literal["global", "org", "user"]
    org_id: str
    user_id: str
    flag_key: str
    value: StrictFlagValue
    updated_by: str
    updated_at: str

    @classmethod
    def from_override(cls, ov: FlagOverride) -> FlagOverrideResponse:
        return cls(
            scope_type=ov.scope_type,
            org_id=ov.org_id,
            user_id=ov.user_id,
            flag_key=ov.flag_key,
            value=ov.value,
            updated_by=ov.updated_by,
            updated_at=ov.updated_at,
        )


class FlagTargetScopeResponse(_CamelModel):
    """Active scope targeted by an admin feature-flags view."""

    scope_type: Literal["global", "org", "user"]
    org_id: str = ""
    user_id: str = ""


class FlagBlastRadiusResponse(_CamelModel):
    """Static blast-radius counts and runtime consumer paths for a feature flag."""

    consumer_count: int = 0
    plumbing_count: int = 0
    test_count: int = 0
    consumer_files: list[str] = Field(default_factory=list)


class FlagAdminEntryResponse(_CamelModel):
    """Catalog metadata, policy value, effective outcome, and override state for one flag."""

    key: str
    value_type: Literal["boolean", "integer", "string", "float"]
    default_value: StrictFlagValue
    env_default_value: StrictFlagValue
    description: str
    legacy_env_var: str | None = None
    preconditions: list[FlagPreconditionResponse] = Field(default_factory=list)
    required_capability: str | None = None
    allowed_values: list[str] | None = None
    min_value: int | float | None = None
    max_value: int | float | None = None
    configured_value: StrictFlagValue
    configured_source: Literal["user_db", "org_db", "rule", "global_db", "env", "default"]
    effective_value: StrictFlagValue
    effective_reason: str
    blocked_by: str | None = None
    scope_override_value: StrictFlagValue | None = None
    override_counts: FlagOverrideCountsResponse
    lifecycle: Literal["permanent", "migration", "deprecated"] = "permanent"
    remove_by: str | None = None
    lifecycle_note: str = ""
    blast_radius: FlagBlastRadiusResponse = Field(default_factory=FlagBlastRadiusResponse)

    @classmethod
    def from_entry(cls, entry: FlagAdminEntryView) -> FlagAdminEntryResponse:
        return cls(
            key=entry.key,
            value_type=entry.value_type,
            default_value=entry.default_value,
            env_default_value=entry.env_default_value,
            description=entry.description,
            legacy_env_var=entry.legacy_env_var,
            preconditions=[
                FlagPreconditionResponse(flag=p.flag, equals=p.equals) for p in entry.preconditions
            ],
            required_capability=entry.required_capability,
            allowed_values=list(entry.allowed_values) if entry.allowed_values is not None else None,
            min_value=entry.min_value,
            max_value=entry.max_value,
            configured_value=entry.configured_value,
            configured_source=entry.configured_source,
            effective_value=entry.effective_value,
            effective_reason=entry.effective_reason,
            blocked_by=entry.blocked_by,
            scope_override_value=entry.scope_override_value,
            override_counts=FlagOverrideCountsResponse(
                **{
                    "global": entry.override_counts.global_count,
                    "org": entry.override_counts.org_count,
                    "user": entry.override_counts.user_count,
                }
            ),
            lifecycle=entry.lifecycle,
            remove_by=entry.remove_by,
            lifecycle_note=entry.lifecycle_note,
            blast_radius=FlagBlastRadiusResponse(
                consumer_count=entry.blast_radius.consumer_count,
                plumbing_count=entry.blast_radius.plumbing_count,
                test_count=entry.blast_radius.test_count,
                consumer_files=list(entry.blast_radius.consumer_files),
            ),
        )


class FeatureFlagAdminViewResponse(_CamelModel):
    """Admin dashboard snapshot scoped to the authenticated admin's permissions."""

    read_only: bool
    can_edit_global: bool
    allowed_org_id: str | None = None
    known_orgs: list[str] = Field(default_factory=list)
    known_users: list[str] = Field(default_factory=list)
    capabilities: dict[str, bool] = Field(default_factory=dict)
    target: FlagTargetScopeResponse
    flags: list[FlagAdminEntryResponse] = Field(default_factory=list)
    overrides: list[FlagOverrideResponse] = Field(default_factory=list)

    @classmethod
    def from_view(cls, view: FeatureFlagAdminView) -> FeatureFlagAdminViewResponse:
        return cls(
            read_only=view.read_only,
            can_edit_global=view.can_edit_global,
            allowed_org_id=view.allowed_org_id,
            known_orgs=list(view.known_orgs),
            known_users=list(view.known_users),
            capabilities=dict(view.capabilities),
            target=FlagTargetScopeResponse(
                scope_type=view.target.scope_type,
                org_id=view.target.org_id,
                user_id=view.target.user_id,
            ),
            flags=[FlagAdminEntryResponse.from_entry(entry) for entry in view.flags],
            overrides=[FlagOverrideResponse.from_override(ov) for ov in view.overrides],
        )


class FeatureFlagOverrideUpsertRequest(_CamelModel):
    """Body for `PUT /api/config/feature-flags/overrides`."""

    scope_type: Literal["global", "org", "user"]
    org_id: str = ""
    user_id: str = ""
    flag_key: str
    value: StrictFlagValue
