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
    field_validator,
    model_validator,
)

from domain.analysis_editing import CommandType
from domain.app_config import (
    HOSTED_PROVIDERS,
    AskModelConfigView,
    AskProvider,
    ConfigSource,
    LLMHostProbeResult,
    PullProgress,
    name_model_setting,
)
from domain.ask import QUESTION_MAX_CHARS, AskConfidence, AskLevel, AskMessage, AskThread
from domain.identity import AuthMode
from domain.table_grid import MAX_CELL_TEXT_LENGTH, MAX_TABLE_COLS, MAX_TABLE_ROWS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    # Only the `from_*` constructors name these — no model field does, so
    # Pydantic never resolves them.
    from domain.authorization import AccessScope
    from domain.identity import IssuedApiKey, Principal, ScopedApiKey
    from domain.mcp_config import McpRuntimeConfigView, McpServerStatus
    from domain.models import AnalysisJob
    from domain.value_objects import AnalysisSetup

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
    # How far Ask goes (#462): "off" (no ranker could be built), "find" (the
    # sections that speak of it, no model) or "answer" (a model words the
    # answer). Says nothing of whether the model host answers: that is found
    # out when a question is asked.
    ask_level: AskLevel = "off"
    # Who writes the answers when it is a model outside this machine (#464):
    # "Anthropic" or "OpenAI". The passages Ask reads are sent to them, and
    # the interface says so. None for a local model, or none.
    ask_remote: str | None = None
    # The server has an admin token: changing Settings needs it (#466).
    settings_protected: bool = False
    # ASK_MODE: "hidden" or "visible". Whether the UI shows Ask at all, apart
    # from how far it goes (`ask_level`).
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
    # Whether the sample document is offered while the library is empty (#458).
    sample_document_enabled: bool = True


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
    # chunking, exports, Ask and the MCP tools read by default (the one its
    # state selects). Only on `GET /api/documents/{id}`; None when it has none.
    current_analysis_id: str | None = None
    # The sample document shipped with the application (#458).
    is_sample: bool = False
    visibility: Literal["org", "private"] = "org"
    workspace_id: str | None = None
    created_by_user_id: str = "system"
    can_edit: bool = True
    can_delete: bool = True
    can_manage_access: bool = True
    deleted_at: str | datetime | None = None
    deleted_by_user_id: str | None = None


class DocumentUpdateRequest(_CamelModel):
    """Mutable metadata fields on a document (partial update)."""

    visibility: Literal["org", "private"] | None = None
    workspace_id: str | None = None


class SampleDocumentResponse(_CamelModel):
    """The sample document as the library offers it (#458)."""

    filename: str
    title: str
    page_count: int
    table_count: int
    picture_count: int
    # The document it became once opened, None until then.
    document_id: str | None = None


class OpenedSampleResponse(_CamelModel):
    """The sample document and the analysis to open it on (#458)."""

    document_id: str
    analysis_id: str


class PageSizeResponse(_CamelModel):
    """Size of one page of a document's PDF, in points (#352)."""

    page_number: int
    width: float
    height: float


class ConversionOptionsResponse(_CamelModel):
    """The 10 effective conversion options an analysis ran with (#451)."""

    do_ocr: bool
    do_table_structure: bool
    table_mode: str
    do_code_enrichment: bool
    do_formula_enrichment: bool
    do_picture_classification: bool
    do_picture_description: bool
    generate_picture_images: bool
    generate_page_images: bool
    images_scale: float


class AnalysisSetupResponse(_CamelModel):
    """The content-addressed setup an analysis was made with (#451)."""

    setup_hash: str
    schema_version: int
    conversion_options: ConversionOptionsResponse
    batch_page_size: int
    # "local", "remote_serve" or "json_import".
    engine_kind: str
    engine_version: str
    output_format: str

    @classmethod
    def from_setup(cls, setup: AnalysisSetup) -> AnalysisSetupResponse:
        return cls(
            setup_hash=setup.setup_hash,
            schema_version=setup.schema_version,
            conversion_options=ConversionOptionsResponse(**asdict(setup.conversion_options)),
            batch_page_size=setup.batch_page_size,
            engine_kind=setup.engine_kind.value,
            engine_version=setup.engine_version,
            output_format=setup.output_format,
        )


class AnalysisResponse(_CamelModel):
    id: str
    document_id: str = ""
    document_filename: str | None = None
    status: str
    content_markdown: str | None = None
    content_html: str | None = None
    pages_json: str | None = None
    chunks_json: str | None = None
    # Docling's confidence scores as JSON, None when the analysis has none
    # (made before they were kept, or the engine returned none).
    confidence_json: str | None = None
    has_document_json: bool = False
    error_message: str | None = None
    progress_current: int | None = None
    progress_total: int | None = None
    started_at: str | datetime | None = None
    completed_at: str | datetime | None = None
    created_at: str | datetime
    # Provenance (#451): None on analyses made before it was recorded.
    setup_hash: str | None = None
    source_sha256: str | None = None
    result_hash: str | None = None
    # The setup behind `setup_hash`, given by the single-analysis read.
    setup: AnalysisSetupResponse | None = None

    @classmethod
    def from_job(cls, job: AnalysisJob, setup: AnalysisSetup | None = None) -> AnalysisResponse:
        resolved_setup = setup if setup is not None else getattr(job, "setup", None)
        return cls(
            id=job.id,
            document_id=job.document_id,
            document_filename=job.document_filename,
            status=job.status.value,
            content_markdown=job.content_markdown,
            content_html=job.content_html,
            pages_json=job.pages_json,
            chunks_json=job.chunks_json,
            confidence_json=job.confidence_json,
            has_document_json=job.has_document_json or job.document_json is not None,
            error_message=job.error_message,
            progress_current=job.progress_current,
            progress_total=job.progress_total,
            started_at=str(job.started_at) if job.started_at else None,
            completed_at=str(job.completed_at) if job.completed_at else None,
            created_at=str(job.created_at),
            setup_hash=job.setup_hash,
            source_sha256=job.source_sha256,
            result_hash=job.result_hash,
            setup=AnalysisSetupResponse.from_setup(resolved_setup)
            if resolved_setup is not None
            else None,
        )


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


TableOperation = Literal[
    "setCellText",
    "mergeCells",
    "splitCell",
    "insertRow",
    "deleteRow",
    "insertColumn",
    "deleteColumn",
    "setHeaderRow",
]

# What each table operation needs besides the element and the operation.
_TABLE_OPERATION_FIELDS: dict[str, tuple[str, ...]] = {
    "setCellText": ("row", "col", "text"),
    "mergeCells": ("row", "col", "row_span", "col_span"),
    "splitCell": ("row", "col"),
    "insertRow": ("row",),
    "deleteRow": ("row",),
    "insertColumn": ("col",),
    "deleteColumn": ("col",),
    "setHeaderRow": ("row", "header"),
}


class EditTableEditRequest(_CamelModel):
    """One correction of a table's grid (#461). Rows and columns count from 0.

    One command type for every table operation: `operation` names it, and the
    other fields are those it needs (`_TABLE_OPERATION_FIELDS`), null otherwise.
    """

    type: Literal["editTable"]
    element_id: ElementId
    operation: TableOperation
    row: int | None = Field(default=None, ge=0, le=MAX_TABLE_ROWS)
    col: int | None = Field(default=None, ge=0, le=MAX_TABLE_COLS)
    row_span: int | None = Field(default=None, ge=1, le=MAX_TABLE_ROWS)
    col_span: int | None = Field(default=None, ge=1, le=MAX_TABLE_COLS)
    text: str | None = Field(default=None, max_length=MAX_CELL_TEXT_LENGTH)
    header: bool | None = None

    @model_validator(mode="after")
    def _check_operation_fields(self) -> EditTableEditRequest:
        needed = _TABLE_OPERATION_FIELDS[self.operation]
        missing = [name for name in needed if getattr(self, name) is None]
        if missing:
            raise ValueError(f"{self.operation} needs {', '.join(missing)}")
        return self


AnalysisEditCommandRequest = Annotated[
    ReplaceTextEditRequest
    | MergeTextEditRequest
    | SetHeadingLevelEditRequest
    | MoveElementEditRequest
    | DeleteElementEditRequest
    | DeleteElementsEditRequest
    | EditTableEditRequest,
    Field(discriminator="type"),
]


class AnalysisEditRequest(_CamelModel):
    commands: list[AnalysisEditCommandRequest] = Field(
        default_factory=list, max_length=MAX_EDIT_COMMANDS
    )
    expected_applied_through_sequence: int | None = None
    expected_head_edit_id: str | None = Field(default=None, max_length=200)


# The editor responses forbid unknown keys: the model is decoded from the JSON
# `infra/docling_projector.py` writes, and a key it adds without this contract
# must fail the API tests rather than vanish from the response.


class EditorProvenanceResponse(_CamelModel):
    """Where an element sits: a page and a [left, top, right, bottom] box."""

    model_config = ConfigDict(extra="forbid")

    page: int
    bbox: tuple[float, float, float, float]


class EditorTableCellResponse(_CamelModel):
    """One cell of a table (#461). Rows and columns count from 0."""

    model_config = ConfigDict(extra="forbid")

    row: int
    col: int
    row_span: int
    col_span: int
    text: str
    column_header: bool
    row_header: bool
    # [left, top, right, bottom] on the table's page; null when unknown.
    bbox: tuple[float, float, float, float] | None


class EditorTableResponse(_CamelModel):
    """The grid of a table element: its size and its cells in reading order."""

    model_config = ConfigDict(extra="forbid")

    row_count: int
    col_count: int
    cells: list[EditorTableCellResponse]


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
    # The grid of a table element (#461); null for every other element.
    table: EditorTableResponse | None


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
    head_edit_id: str | None = None
    chunks_stale: bool


class AnalysisEditSaveResponse(_CamelModel):
    result: AnalysisResponse
    base_analysis_id: str
    applied_through_sequence: int
    head_edit_id: str | None = None
    chunks_stale: bool
    # The editor state and the history after the save, so that the client
    # needs no second and third request to show them; null when unknown.
    editor: AnalysisEditorResponse | None = None
    history: list[AnalysisEditHistoryEntryResponse] | None = None


class AnalysisEditHistoryActionRequest(_CamelModel):
    active: bool
    expected_applied_through_sequence: int
    expected_head_edit_id: str | None = Field(default=None, max_length=200)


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


class EditTablePayloadResponse(_StoredPayload):
    element_id: str
    operation: TableOperation
    row: int | None
    col: int | None
    row_span: int | None
    col_span: int | None
    text: str | None
    header: bool | None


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
    | EditTablePayloadResponse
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
    created_by_user_id: str | None = None
    created_by_name: str | None = None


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
    # Pages verified and unchanged since (#459).
    verified_page_count: int = 0


class DocumentAnalysisOverviewResponse(_CamelModel):
    """The analyses of one document, as its row in the library sums them up (#460)."""

    document_id: str
    # The analysis the document opens on; None when it has none.
    current_analysis_id: str | None = None
    analysis_count: int = 0
    # The most recent analysis, whatever its status; None when it has none.
    latest_analysis: AnalysisSummaryResponse | None = None
    # Pages of the current analysis verified and unchanged since (#459).
    verified_page_count: int = 0


class SelectCurrentAnalysisRequest(_CamelModel):
    analysis_id: str = Field(min_length=1, max_length=200)


class CurrentAnalysisResponse(_CamelModel):
    document_id: str
    current_analysis_id: str


class PageReviewResponse(_CamelModel):
    """One verified page of an analysis (#459)."""

    page_number: int
    verified_at: str | datetime
    # The page changed after it was verified, and asks for another look.
    modified_since: bool = False
    verified_by_user_id: str | None = None
    verified_by_name: str | None = None


class PageReviewStateResponse(_CamelModel):
    """Where the verification of an analysis stands (#459)."""

    analysis_id: str
    page_count: int
    # Pages verified and unchanged since.
    verified_count: int
    # The verified pages only, by page number.
    pages: list[PageReviewResponse]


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


class StoreConfigResponse(_CamelModel):
    """The application knobs of a store (#251): the index its chunks go to and,
    on Neo4j, the database. Only these keys go out — the connection identity
    has its own fields and secrets never travel here.

    A store's config is written as `indexName` or `index_name`; it is read
    back as `indexName`.
    """

    index_name: str | None = None
    database: str | None = None

    @classmethod
    def from_config(cls, config: dict[str, object]) -> StoreConfigResponse:
        index_name = config.get("index_name") or config.get("indexName")
        database = config.get("database")
        return cls(
            index_name=index_name if isinstance(index_name, str) else None,
            database=database if isinstance(database, str) else None,
        )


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
    config: StoreConfigResponse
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
      - `None` (field absent) → leave the existing seal untouched; refused
        when `connectionUri` or `kind` changes and a password is stored, so that it
        never reaches another server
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
    created_by_user_id: str | None = None
    created_by_name: str | None = None


# ---------------------------------------------------------------------------
# Ask (#462) — the chat over one analysis: a turn streamed as events, and the
# thread kept with the analysis. Shapes frozen in docs/design/462-ask-local-chat.md §8.
# ---------------------------------------------------------------------------

_ASK_REF_MAX_LENGTH = 500
AskRef = Annotated[str, Field(min_length=1, max_length=_ASK_REF_MAX_LENGTH)]


class AskRequest(_CamelModel):
    """Body of `POST /api/analyses/{id}/ask`."""

    question: str = Field(description="1 to 2000 characters after trimming")
    scope_ref: AskRef | None = Field(
        default=None, description="Ask inside this section only; any ref inside it works"
    )
    also_read: list[AskRef] = Field(
        default_factory=list,
        max_length=16,
        description="Sections to read whatever their rank",
    )

    @field_validator("question")
    @classmethod
    def _trim_question(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= QUESTION_MAX_CHARS:
            raise ValueError(f"question must be 1 to {QUESTION_MAX_CHARS} characters")
        return value


class AskScopeResponse(_CamelModel):
    ref: str
    title: str


class AskCandidateResponse(_CamelModel):
    rank: int
    ref: str
    title: str
    breadcrumb: str
    page_start: int
    page_end: int
    est_tokens: int
    score: float = Field(description="0 to 1, relative to the best candidate of the turn")
    read: bool = Field(description="False: offered, not read")
    snippet: str


class AskReadResponse(_CamelModel):
    ref: str
    title: str
    page_start: int
    page_end: int
    tokens: int
    element_refs: list[str]


class AskMarkResponse(_CamelModel):
    page: int
    rect: list[float] = Field(description="[l, t, r, b] in fractions of the page, top-left origin")


class AskCitationResponse(_CamelModel):
    n: int
    ref: str
    label: str
    section_ref: str
    section_title: str
    page: int | None
    bbox: list[float] | None = Field(description="[l, t, r, b] in page points, top-left origin")
    quote: str
    verified: bool = Field(description="False: the words are not in the element")
    marks: list[AskMarkResponse]


class AskSourcesResponse(_CamelModel):
    sections_read: int
    sections_total: int
    tokens_read: int
    tokens_total: int
    percent: int


class AskSelectionData(_CamelModel):
    """`selection` event: what was considered, and what is read first."""

    message_id: str
    level: AskLevel
    confidence: AskConfidence
    section_count: int
    scope: AskScopeResponse | None
    candidates: list[AskCandidateResponse]
    unreadable_sections: int = Field(
        description="Sections of the document left out: their text layer cannot be read"
    )


class AskRoundData(_CamelModel):
    round: int


class AskDeltaData(_CamelModel):
    text: str


class AskDoneData(_CamelModel):
    message_id: str
    found: bool
    answer: str | None
    model_id: str | None
    duration_ms: int


class AskErrorData(_CamelModel):
    message: str


class AskUserMessageResponse(_CamelModel):
    id: str
    role: Literal["user"] = "user"
    content: str
    created_at: str
    scope: AskScopeResponse | None


class AskAssistantMessageResponse(_CamelModel):
    id: str
    role: Literal["assistant"] = "assistant"
    content: str
    created_at: str
    level: AskLevel | None
    found: bool | None
    confidence: AskConfidence | None
    section_count: int | None
    unreadable_sections: int
    candidates: list[AskCandidateResponse]
    reads: list[AskReadResponse]
    citations: list[AskCitationResponse]
    sources: AskSourcesResponse | None
    model_id: str | None
    applied_sequence: int | None
    stale: bool = Field(description="The analysis has saved edits newer than the ones read")

    @classmethod
    def from_message(cls, message: AskMessage) -> AskAssistantMessageResponse:
        data = asdict(message)
        del data["role"], data["scope"]
        return cls(**{**data, "created_at": message.created_at.isoformat()})


class AskThreadResponse(_CamelModel):
    analysis_id: str
    messages: list[AskUserMessageResponse | AskAssistantMessageResponse]

    @classmethod
    def from_thread(cls, thread: AskThread) -> AskThreadResponse:
        return cls(
            analysis_id=thread.analysis_id,
            messages=[
                AskUserMessageResponse(
                    id=m.id,
                    content=m.content,
                    created_at=m.created_at.isoformat(),
                    scope=AskScopeResponse(**asdict(m.scope)) if m.scope else None,
                )
                if m.role == "user"
                else AskAssistantMessageResponse.from_message(m)
                for m in thread.messages
            ],
        )


# ---------------------------------------------------------------------------
# The Ask model config: the runtime config of the model that writes Ask's
# answers (#317), under `/api/config/ask`.
# ---------------------------------------------------------------------------


class AskModelDiagnosticsResponse(_CamelModel):
    """Read-only diagnostics of Ask (#317, #462) — what ranks the sections
    and whether a model writes the answers, mirrored from
    `domain.app_config.AskModelDiagnostics`."""

    provenance: str
    available: bool


class AskModelConfigSourcesResponse(_CamelModel):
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
    ollama_model: ConfigSource
    provider: ConfigSource
    custom_base_url: ConfigSource
    tetra_host: ConfigSource
    tetra_model: ConfigSource


class HostedProviderResponse(_CamelModel):
    """A hosted provider as Settings shows it (#464, #468): its model, where
    that model comes from, and where its key in effect comes from: "db"
    (saved in Settings), "env" (the server's environment), or null when it
    has none. The key itself is never sent back."""

    model: str
    model_source: ConfigSource
    key_source: ConfigSource | None


class AskModelConfigResponse(_CamelModel):
    """The Ask model config in effect (#317)."""

    enabled: bool
    # Who writes the answers (#464, #468, #470): "ollama" or "tetra" (local)
    # or a hosted one.
    provider: AskProvider
    # Each hosted provider by its id ("anthropic", "mistral", "custom"…).
    hosted: dict[str, HostedProviderResponse]
    # The address of the "custom" provider's OpenAI-compatible API.
    custom_base_url: str
    # The two local runtimes (#470), each its address and its model.
    ollama_host: str
    ollama_model: str
    tetra_host: str
    tetra_model: str
    sources: AskModelConfigSourcesResponse
    read_only: bool
    # The server has an admin token and the request did not bring it (#466):
    # the values are shown, read-only, until Settings is unlocked.
    locked: bool = False
    diagnostics: AskModelDiagnosticsResponse

    @classmethod
    def from_view(cls, view: AskModelConfigView, *, locked: bool = False) -> AskModelConfigResponse:
        """Project the service's `AskModelConfigView` onto its wire shape."""
        config, sources = view.config, view.sources
        return cls(
            enabled=config.enabled,
            provider=config.provider,
            hosted={
                provider: HostedProviderResponse(
                    model=config.hosted_model(provider),
                    model_source=sources.get(name_model_setting(provider), "env"),
                    key_source=view.key_sources.get(provider),
                )
                for provider in HOSTED_PROVIDERS
            },
            custom_base_url=config.custom_base_url,
            ollama_host=config.ollama_host,
            ollama_model=config.ollama_model,
            tetra_host=config.tetra_host,
            tetra_model=config.tetra_model,
            sources=AskModelConfigSourcesResponse(
                **{name: sources[name] for name in AskModelConfigSourcesResponse.model_fields}
            ),
            read_only=view.read_only or locked,
            locked=locked,
            diagnostics=AskModelDiagnosticsResponse(**asdict(view.diagnostics)),
        )


class AskModelConfigUpdateRequest(_CamelModel):
    """Body for `PUT /api/config/ask` — full-state replace (#317).

    Every knob is required by design: the panel submits the whole form,
    sparse PATCH semantics were rejected in the design doc (§6-B).

    `models` holds the model of each hosted provider by its id; one left out
    keeps its default. `api_keys` is write-only, by provider: absent or null
    keeps the saved key, an empty string forgets it, anything else replaces it.
    """

    enabled: bool
    provider: str
    ollama_host: str
    ollama_model: str
    tetra_host: str
    tetra_model: str
    custom_base_url: str
    models: dict[str, str] = Field(default_factory=dict)
    api_keys: dict[str, str | None] = Field(default_factory=dict, repr=False)


class KeyProbeRequest(_CamelModel):
    """Body for `POST /api/config/ask/test-key` (#464): the hosted
    provider, the model to check, and the key typed in the panel. Without a
    key, the one in effect is checked."""

    provider: str
    model: str
    api_key: str | None = Field(default=None, repr=False)
    # The address to check the "custom" provider at (#468); without one, the
    # saved address.
    base_url: str | None = None


class AskModelProbeRequest(_CamelModel):
    """Body for `POST /api/config/ask/test`: the address of a local runtime."""

    host: str


class ModelPullRequest(_CamelModel):
    """Body for `POST /api/config/ask/pull` (#470): the local runtime,
    its address as typed in the panel, and the model to download."""

    provider: str
    host: str
    model: str


class ModelPullStepResponse(_CamelModel):
    """One line of the download's NDJSON stream: what the runtime is doing,
    bytes done of bytes in all when it knows, and the error it stopped on."""

    status: str
    total: int | None = None
    completed: int | None = None
    error: str | None = None

    @classmethod
    def from_progress(cls, step: PullProgress) -> ModelPullStepResponse:
        return cls(**asdict(step))


class AskModelProbeResponse(_CamelModel):
    """Probe outcome — an unreachable host is a 200 with `reachable: false`."""

    reachable: bool
    models: list[str] = Field(default_factory=list)
    error: str | None = None

    @classmethod
    def from_result(cls, result: LLMHostProbeResult) -> AskModelProbeResponse:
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
    # The server has an admin token and the request did not bring it (#466):
    # the values are shown, read-only, until Settings is unlocked.
    locked: bool = False
    defaults: McpConfigDefaultsResponse

    @classmethod
    def from_view(cls, view: McpRuntimeConfigView, *, locked: bool = False) -> McpConfigResponse:
        return cls(
            max_rounds=view.config.max_rounds,
            max_read_tokens=view.config.max_read_tokens,
            studio_base_url=view.config.studio_base_url,
            enabled=view.config.enabled,
            sources=McpConfigSourcesResponse(**view.sources),
            read_only=view.read_only or locked,
            locked=locked,
            defaults=McpConfigDefaultsResponse(
                max_rounds=view.defaults.max_rounds,
                max_read_tokens=view.defaults.max_read_tokens,
                studio_base_url=view.defaults.studio_base_url,
                enabled=view.defaults.enabled,
            ),
        )


class McpConfigUpdateRequest(_CamelModel):
    """Body for `PUT /api/config/mcp` — full-state replace, like the Ask model config.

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
# Multi-tenant OIDC Authentication
# ---------------------------------------------------------------------------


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
    permissions: list[str] = Field(default_factory=list)
    email: str | None = None
    display_name: str | None = None
    issuer: str | None = None

    @classmethod
    def from_principal(
        cls,
        principal: Principal,
        *,
        scope: AccessScope | None = None,
    ) -> PrincipalResponse:
        roles = scope.roles if scope is not None else principal.roles
        permissions = sorted(p.key for p in scope.permissions) if scope is not None else []
        return cls(
            user_id=principal.user_id,
            org_id=principal.org_id,
            roles=sorted(roles),
            permissions=permissions,
            email=principal.email,
            display_name=principal.display_name,
            issuer=principal.issuer,
        )


class ApiKeyCreateRequest(_CamelModel):
    """Request payload for `POST /api/auth/tokens`."""

    name: str = Field(min_length=1, max_length=120)
    permissions: list[str] = Field(min_length=1)
    expires_at: datetime | None = None
    workspace_id: str | None = None


class ApiKeyMetadataResponse(_CamelModel):
    """Non-secret API key metadata returned by list and revoke endpoints."""

    id: str
    prefix: str
    key_prefix: str
    org_id: str
    created_by_user_id: str
    allowed_permissions: list[str] = Field(default_factory=list)
    name: str
    workspace_id: str | None = None
    expires_at: str | None = None
    revoked_at: str | None = None
    created_at: str
    active: bool

    @classmethod
    def from_api_key(cls, key: ScopedApiKey) -> ApiKeyMetadataResponse:
        return cls(
            id=key.id,
            prefix=key.prefix,
            key_prefix=key.key_prefix,
            org_id=key.org_id,
            created_by_user_id=key.created_by_user_id,
            allowed_permissions=sorted(p.key for p in key.allowed_permissions),
            name=key.name,
            workspace_id=key.workspace_id,
            expires_at=key.expires_at.isoformat() if key.expires_at is not None else None,
            revoked_at=key.revoked_at.isoformat() if key.revoked_at is not None else None,
            created_at=key.created_at.isoformat(),
            active=key.is_active(),
        )


class ApiKeyCreateResponse(ApiKeyMetadataResponse):
    """One-time creation response including the plaintext `token` (never stored or returned again)."""

    token: str

    @classmethod
    def from_issued(cls, issued: IssuedApiKey) -> ApiKeyCreateResponse:
        key = issued.api_key
        return cls(
            id=key.id,
            prefix=key.prefix,
            key_prefix=key.key_prefix,
            org_id=key.org_id,
            created_by_user_id=key.created_by_user_id,
            allowed_permissions=sorted(p.key for p in key.allowed_permissions),
            name=key.name,
            workspace_id=key.workspace_id,
            expires_at=key.expires_at.isoformat() if key.expires_at is not None else None,
            revoked_at=key.revoked_at.isoformat() if key.revoked_at is not None else None,
            created_at=key.created_at.isoformat(),
            active=key.is_active(),
            token=issued.plaintext_key,
        )


# ---------------------------------------------------------------------------
# Intra-tenant collaboration: org directory, workspaces, and document shares
# ---------------------------------------------------------------------------


class OrgMemberResponse(_CamelModel):
    """Directory entry returned by `GET /api/org/members`."""

    user_id: str
    email: str | None = None
    display_name: str | None = None
    roles: list[str] = Field(default_factory=list)
    last_seen_at: str


class WorkspaceCreateRequest(_CamelModel):
    """Request payload for `POST /api/workspaces`."""

    name: str = Field(min_length=1, max_length=120)
    slug: str | None = None
    description: str | None = None
    visibility: Literal["org", "restricted"] = "org"


class WorkspaceUpdateRequest(_CamelModel):
    """Partial update payload for `PATCH /api/workspaces/{workspace_id}`."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = None
    description: str | None = None
    visibility: Literal["org", "restricted"] | None = None


class WorkspaceResponse(_CamelModel):
    """Workspace metadata and effective caller capabilities."""

    id: str
    name: str
    slug: str
    description: str | None = None
    visibility: Literal["org", "restricted"] = "org"
    created_by_user_id: str
    created_at: str
    document_count: int = 0
    member_role: Literal["viewer", "editor", "admin"] | None = None
    can_write: bool = False
    can_manage: bool = False


class WorkspaceMemberUpsertRequest(_CamelModel):
    """Request payload for `POST /api/workspaces/{workspace_id}/members`.

    Targets a user (`userId` / `email`) or a group (`groupId`).
    """

    user_id: str | None = None
    email: str | None = None
    group_id: str | None = None
    role: Literal["viewer", "editor", "admin"]


class WorkspaceMemberResponse(_CamelModel):
    """Workspace membership record returned by `/api/workspaces/{workspace_id}/members`."""

    id: str
    workspace_id: str
    user_id: str | None = None
    email: str | None = None
    display_name: str | None = None
    role: Literal["viewer", "editor", "admin"]
    added_by_user_id: str
    created_at: str
    grantee_type: Literal["user", "group"] = "user"
    group_id: str | None = None
    group_name: str | None = None


class DocumentShareUpsertRequest(_CamelModel):
    """Request payload for `POST /api/documents/{doc_id}/shares`.

    Targets a user (`userId` / `email`) or a group (`groupId`).
    """

    user_id: str | None = None
    email: str | None = None
    group_id: str | None = None
    role: Literal["viewer", "editor"]
    # ISO 8601, must be in the future. `null` removes the expiry; omitted keeps an
    # existing grant's expiry (a new grant without it never expires).
    expires_at: datetime | None = None


class DocumentShareResponse(_CamelModel):
    """Per-document share record returned by `/api/documents/{doc_id}/shares`."""

    id: str
    document_id: str
    user_id: str | None = None
    email: str | None = None
    display_name: str | None = None
    role: Literal["viewer", "editor"]
    granted_by_user_id: str
    created_at: str
    expires_at: str | None = None
    expired: bool = False
    grantee_type: Literal["user", "group"] = "user"
    group_id: str | None = None
    group_name: str | None = None


class GroupCreateRequest(_CamelModel):
    """Request payload for `POST /api/org/groups`."""

    name: str = Field(min_length=1, max_length=120)


class GroupUpdateRequest(_CamelModel):
    """Request payload for `PATCH /api/org/groups/{group_id}` (rename)."""

    name: str = Field(min_length=1, max_length=120)


class GroupResponse(_CamelModel):
    """Org group returned by `/api/org/groups`."""

    id: str
    name: str
    member_count: int = 0
    created_at: str


class GroupMemberAddRequest(_CamelModel):
    """Request payload for `POST /api/org/groups/{group_id}/members`."""

    user_id: str = Field(min_length=1)


class GroupMemberResponse(_CamelModel):
    """Group member returned by `/api/org/groups/{group_id}/members`."""

    group_id: str
    user_id: str
    email: str | None = None
    display_name: str | None = None
    created_at: str


class ShareLinkCreateRequest(_CamelModel):
    """Request payload for `POST /api/documents/{doc_id}/share-links`."""

    # ISO 8601, must be in the future; omitted or `null` = the link never expires.
    expires_at: datetime | None = None


class ShareLinkResponse(_CamelModel):
    """View-only share link returned by `/api/documents/{doc_id}/share-links`.

    `token` is set only in the creation response: the server keeps a hash.
    """

    id: str
    document_id: str
    role: Literal["viewer"] = "viewer"
    created_by_user_id: str
    created_at: str
    expires_at: str | None = None
    revoked_at: str | None = None
    expired: bool = False
    revoked: bool = False
    active: bool = True
    token: str | None = None


class ShareLinkRedeemRequest(_CamelModel):
    """Request payload for `POST /api/share-links/redeem`."""

    token: str = Field(min_length=1, max_length=256)


class ShareLinkRedeemResponse(_CamelModel):
    """The document the caller can now open."""

    document_id: str


class OwnershipTransferRequest(_CamelModel):
    """Request payload for transferring document or workspace ownership."""

    owner_user_id: str = Field(min_length=1, max_length=256)
