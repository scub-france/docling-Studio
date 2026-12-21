"""Domain ports — abstract interfaces that infrastructure must implement.

These protocols define what the domain NEEDS, not how it's done.
Infrastructure adapters (local Docling, Docling Serve, etc.) implement these.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator, Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, BinaryIO, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime

    from domain.access_requests import AccessRequest, RequestableDocument
    from domain.analysis_editing import (
        EditCommand,
        EditedAnalysisCache,
        EditorSnapshot,
        EditStream,
        ExpectedHeadRevision,
        ProjectedAnalysis,
        StoredEditCommand,
    )
    from domain.app_config import LLMHostProbeResult, PullProgress
    from domain.ask import AskHistoryEntry, AskMessage, ChatMessage, Ranking
    from domain.authorization import AccessScope, Action, Resource, ResourceContext
    from domain.identity import Principal, RequestCredentials, ScopedApiKey
    from domain.models import (
        AnalysisJob,
        Chunk,
        ChunkPush,
        ChunkReplacement,
        Document,
        DocumentAnalysisState,
        DocumentShare,
        DocumentStoreLink,
        DocumentVersion,
        Group,
        GroupMember,
        OrgMember,
        ShareLink,
        Store,
        Workspace,
        WorkspaceMember,
    )
    from domain.navigation import RasterCrop
    from domain.page_review import PageReview
    from domain.quote_marks import Glyph
    from domain.value_objects import (
        AnalysisSetup,
        ArtifactKind,
        ChunkingOptions,
        ChunkResult,
        ConversionOptions,
        ConversionResult,
        DocumentLifecycleState,
        GraphPayload,
        PageDetail,
        SampleDescription,
        StoredArtifact,
    )
    from domain.vector_schema import IndexedChunk, SearchResult


class DocumentConverter(Protocol):
    """Port for document conversion.

    Any implementation (local Docling lib, remote Docling Serve, mock, etc.)
    must satisfy this contract.
    """

    async def convert(
        self,
        file_path: str,
        options: ConversionOptions,
        *,
        page_range: tuple[int, int] | None = None,
    ) -> ConversionResult: ...


@runtime_checkable
class PageBatchMerger(Protocol):
    """Optional port of a `DocumentConverter` that may convert a long document
    in page batches.

    The orchestrator slices such a document, calls `convert` with a
    `page_range` per batch, then asks the converter to merge the results. A
    converter that does not implement it (Docling Serve manages its own
    resources) converts the whole document in one call (#344)."""

    async def merge_batches(self, results: list[ConversionResult]) -> ConversionResult:
        """Merge the results of page-batched `convert` calls, in page order,
        into the result a single call would have produced."""
        ...


class DoclingDocumentImporter(Protocol):
    """Port for normalizing a serialized Docling document into domain data."""

    def deserialize(self, document: dict[str, Any]) -> ConversionResult: ...


class DocLangSerializer(Protocol):
    """Port for rendering a stored Docling document as DocLang XML."""

    def serialize(self, document_json: str) -> str:
        """The DocLang markup of `document_json`. Raises ValueError when the
        document cannot be read or rendered. CPU-bound: call it off the loop."""
        ...


class DocumentChunker(Protocol):
    """Port for document chunking.

    Takes a serialized DoclingDocument (JSON) and returns chunks.
    """

    async def chunk(
        self,
        document_json: str,
        options: ChunkingOptions,
    ) -> list[ChunkResult]: ...


class DocumentRepository(Protocol):
    """Port for document persistence."""

    async def insert(self, doc: Document) -> None: ...

    async def find_all(
        self,
        *,
        limit: int = 200,
        offset: int = 0,
        filename_like: str | None = None,
        workspace_id: str | None = None,
    ) -> list[Document]: ...

    async def find_by_id(self, doc_id: str) -> Document | None: ...

    async def find_by_id_including_deleted(self, doc_id: str) -> Document | None: ...

    async def find_trash(
        self,
        *,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Document]: ...

    async def find_by_ids(self, doc_ids: list[str]) -> dict[str, Document]: ...

    async def find_sample(self) -> Document | None:
        """The sample document, or None while it has not been opened."""
        ...

    async def update_page_count(self, doc_id: str, page_count: int) -> None: ...

    async def update_lifecycle(
        self,
        doc_id: str,
        state: DocumentLifecycleState,
        at: datetime,
    ) -> None: ...

    async def update_visibility(self, doc_id: str, visibility: str) -> Document | None: ...

    async def update_access(
        self,
        doc_id: str,
        *,
        visibility: str | None = None,
        workspace_id: str | None = None,
        update_workspace: bool = False,
    ) -> Document | None: ...

    async def soft_delete(
        self,
        doc_id: str,
        *,
        deleted_at: datetime,
        deleted_by_user_id: str,
    ) -> bool: ...

    async def restore(self, doc_id: str) -> Document | None: ...
    async def update_owner(self, doc_id: str, owner_user_id: str) -> Document | None: ...

    async def delete(self, doc_id: str) -> bool: ...


@runtime_checkable
class DocumentFileStore(Protocol):
    """Port for the files uploaded documents are stored in.

    A `storage_path` is the string a `Document` persists. Every method blocks
    on the filesystem: callers decide which calls leave the event loop.
    """

    def save(self, file_name: str, content: BinaryIO) -> str:
        """Copy `content`, from its current position, as `file_name` in the
        upload directory, creating the directory if needed, and return the
        absolute path it was stored at. Leaves no file behind on failure."""
        ...

    def discard(self, storage_path: str) -> None:
        """Remove a file `save` just returned, while the upload that wrote it
        is still running. Raises `OSError` when it cannot."""
        ...

    def delete(self, storage_path: str) -> None:
        """Remove a stored document's file, but only when it lies inside the
        upload directory. Logs every refusal or failure; never raises."""
        ...

    def has_file(self, storage_path: str) -> bool:
        """Whether `storage_path` is an existing regular file."""
        ...

    def resolve(self, storage_path: str) -> str:
        """The path to read a stored document from: `storage_path` when the
        file exists, else the file of the same name in the upload directory
        when that one exists (a Docker path read on the host), else
        `storage_path` unchanged."""
        ...

    def read_fingerprint(self, storage_path: str) -> tuple[int, int]:
        """The file's size in bytes and modification time in nanoseconds.
        Raises `FileNotFoundError` when the file is missing."""
        ...

    def compute_sha256(self, storage_path: str) -> str:
        """The SHA-256 of the stored file's bytes, as hex, read through
        `resolve`. Raises `OSError` when the file cannot be read."""
        ...


class ArtifactStore(Protocol):
    """Port for the payloads of analyses kept outside the database (#451).

    One payload per (analysis, kind); putting it again replaces it. A
    `storage_uri` is the opaque string `analysis_artifacts` persists. Every
    method blocks on its storage: callers decide which calls leave the event
    loop.
    """

    def put(self, analysis_id: str, kind: ArtifactKind, content: str) -> StoredArtifact:
        """Store `content` as the `kind` payload of `analysis_id`, atomically,
        and return where it went with its SHA-256 and size in bytes."""
        ...

    def get(self, storage_uri: str) -> str | None:
        """The payload stored at `storage_uri`, None when it is gone."""
        ...

    def delete_analysis(self, analysis_id: str) -> None:
        """Remove every payload of `analysis_id`. Never raises."""
        ...


# Source path, byte size, modification time, page, DPI, and image format.
type PreviewImageKey = tuple[str, int, int, int, int, str]


class SampleDocumentSource(Protocol):
    """Port for the sample document shipped with the application (#458).

    A PDF and the Docling analysis already made of it. Every method but
    `describe` blocks on the filesystem.
    """

    def describe(self) -> SampleDescription:
        """What the sample is, to show before it is opened."""
        ...

    def open_pdf(self) -> BinaryIO:
        """The PDF, as a seekable binary file the caller closes."""
        ...

    def load_docling_document(self) -> dict:
        """The Docling document the analysis of the PDF produced."""
        ...

    def read_thumbnail(self) -> bytes:
        """A small WebP image of the first page."""
        ...


class PreviewImageCache(Protocol):
    """Store rendered page images under an immutable source/page key."""

    def get(self, key: PreviewImageKey) -> bytes | None: ...

    def put(self, key: PreviewImageKey, image: bytes) -> None: ...


class DocumentAnalysisStateRepository(Protocol):
    """Reads the `DocumentAnalysisState` aggregate (02-2.4.3).

    Its two parts are written by the writers that change them, in their own
    transaction: `AnalysisRepository.complete_and_select` and
    `AnalysisRepository.delete` (selection), `ChunkRepository.replace_and_select`
    (chunk source and selection, on restore) and
    `ChunkRepository.replace_keeping_selection` (chunk source, on rechunk).
    """

    async def find_state(self, document_id: str) -> DocumentAnalysisState | None:
        """The document's state, or None when it has no state row at all."""
        ...

    async def find_states(self, document_ids: list[str]) -> dict[str, DocumentAnalysisState]:
        """The states of the documents that have a row, in one query."""
        ...


class CurrentAnalysisReader(Protocol):
    """Which analysis is a document's current one (02-2.3.1).

    One rule, `domain.models.resolve_current_analysis_id`, for every reader
    that picks an analysis without being told which. Implemented by
    `services.current_analysis.CurrentAnalysisResolver`.
    """

    async def find_current_analysis_id(self, document_id: str) -> str | None: ...

    async def find_current_parse_ids(self, document_ids: list[str]) -> dict[str, str]:
        """Each document's current analysis when it has a parse, in a fixed
        number of queries whatever the count."""
        ...

    async def load_current_original(self, document_id: str) -> AnalysisJob | None:
        """The current analysis as stored: the original result, without edits.

        `CurrentAnalysisResultReader.load_current_edited` reads the same
        analysis with its saved edits."""
        ...


class StoreRepository(Protocol):
    """Port for `Store` persistence (introduced by #203)."""

    async def insert(self, store: Store, *, password: str | None = None) -> None: ...

    async def find_all(self) -> list[Store]: ...

    async def find_by_slug(self, slug: str) -> Store | None: ...

    async def find_by_id(self, store_id: str) -> Store | None: ...

    async def find_by_name(self, name: str) -> Store | None: ...

    async def update(self, store: Store) -> None: ...

    async def clear_default_except(self, store_id: str) -> None: ...

    async def delete(self, store_id: str) -> bool: ...

    # Plaintext secret: never log or serialise it.
    async def get_connection_password(self, store_id: str) -> str | None: ...

    async def set_connection_password(self, store_id: str, plaintext: str | None) -> bool: ...


class DocumentStoreLinkRepository(Protocol):
    """Port for `DocumentStoreLink` persistence (introduced by #203)."""

    async def upsert(self, link: DocumentStoreLink) -> None:
        """Insert or update by (document_id, store_id)."""
        ...

    async def find_for_document(self, document_id: str) -> list[DocumentStoreLink]: ...

    async def find_for_store(self, store_id: str) -> list[DocumentStoreLink]: ...

    async def count_by_store(self) -> dict[str, int]: ...

    async def find_one(self, document_id: str, store_id: str) -> DocumentStoreLink | None: ...

    async def delete(self, document_id: str, store_id: str) -> bool: ...


class ChunkRepository(Protocol):
    """Port for first-class chunk persistence (introduced by #205)."""

    async def insert(self, chunk: Chunk) -> None: ...

    async def insert_many(self, chunks: list[Chunk]) -> None: ...

    async def update(self, chunk: Chunk) -> None: ...

    async def soft_delete(self, chunk_id: str, *, at: datetime) -> bool: ...

    async def soft_delete_many(self, chunk_ids: list[str], *, at: datetime) -> int: ...

    async def replace_and_select(self, replacement: ChunkReplacement) -> int:
        """Soft-delete the live chunks, insert `replacement.chunks` and write the
        document's analysis state, in one transaction. Returns how many chunks
        were soft-deleted. Used by a restore.

        `replacement.chunk_source` is recorded as given (None forgets it).
        `replacement.current_analysis_id` becomes the current analysis (None
        clears an existing selection).

        Raises:
            ValueError: `replacement.chunk_source` belongs to another document.
            AnalysisNotSelectableError: the analysis to select is gone or
                belongs to another document; nothing is written.
        """
        ...

    async def replace_keeping_selection(self, replacement: ChunkReplacement) -> int:
        """Soft-delete the live chunks, insert `replacement.chunks` and record
        `replacement.chunk_source`, in one transaction, keeping the document's
        selection. Returns how many chunks were soft-deleted. Used by a rechunk.

        `replacement.chunk_source` is recorded as given (None forgets it). A
        rechunk never changes an existing selection: an analysis that became
        current while the chunker ran stays current, and the new chunks report
        stale against it. `replacement.current_analysis_id`, the chunked
        analysis, only goes into a state row this write creates, so a document
        without one keeps the analysis the fallback rule gave it.

        Raises:
            ValueError: `replacement.chunk_source` belongs to another document.
            AnalysisNotSelectableError: the analysis to select is gone or
                belongs to another document; nothing is written.
        """
        ...

    async def shift_sequences(
        self,
        document_id: str,
        *,
        from_sequence: int,
        at: datetime,
        by: int = 1,
    ) -> int: ...

    async def find_for_document(
        self,
        document_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[Chunk]: ...

    async def find_by_id(self, chunk_id: str) -> Chunk | None: ...

    async def count_for_document(self, document_id: str) -> int: ...


class ChunkPushRepository(Protocol):
    """Port for chunk_pushes snapshots (introduced by #205)."""

    async def insert(self, push: ChunkPush) -> None: ...

    async def find_by_id(self, push_id: str) -> ChunkPush | None: ...

    async def find_latest(self, document_id: str, store_id: str) -> ChunkPush | None: ...

    async def find_for_document(
        self,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChunkPush]: ...

    async def count_for_document(self, document_id: str) -> int: ...


class DocumentVersionRepository(Protocol):
    """Port for frozen (analysis, chunks) document versions (#267)."""

    async def insert(self, version: DocumentVersion) -> None: ...

    async def find_by_id(self, version_id: str) -> DocumentVersion | None: ...

    async def find_for_document(self, document_id: str) -> list[DocumentVersion]: ...


class AnalysisRepository(Protocol):
    """Port for analysis job persistence."""

    async def insert(self, job: AnalysisJob) -> None: ...

    async def find_all(self, *, limit: int = 200, offset: int = 0) -> list[AnalysisJob]: ...

    async def find_all_summaries(self, *, limit: int = 200, offset: int = 0) -> list[AnalysisJob]:
        """Like `find_all`, without the content: to follow statuses (#354)."""
        ...

    async def find_summaries_by_document(self, document_id: str) -> list[AnalysisJob]:
        """Every analysis of one document, without the content and uncapped."""
        ...

    async def find_latest_summaries(self, document_ids: list[str]) -> dict[str, AnalysisJob]:
        """For each document that has any analysis, its most recent one,
        without its content, whatever its status (#460)."""
        ...

    async def count_by_document(self, document_ids: list[str]) -> dict[str, int]:
        """How many analyses each document has; documents with none are left out."""
        ...

    async def select_as_current(self, document_id: str, analysis_id: str) -> None:
        """Make `analysis_id` the current analysis of `document_id` (#460).

        Raises `AnalysisNotSelectableError` when the analysis is gone or
        belongs to another document."""
        ...

    async def find_by_id(self, analysis_id: str) -> AnalysisJob | None: ...

    async def find_summary_by_id(self, analysis_id: str) -> AnalysisJob | None:
        """Like `find_by_id`, without the content: to know an analysis is
        there, whose it is and how far it got."""
        ...

    async def find_by_document(
        self, document_id: str, *, limit: int = 200, offset: int = 0
    ) -> list[AnalysisJob]: ...

    # The parse lookups below read ids and one column, never whole rows: a
    # row carries the docling JSON, the HTML and the markdown.
    async def find_latest_parsed_ids(self, document_ids: list[str]) -> dict[str, str]:
        """Only the fallback of `resolve_current_analysis_id`: read it through
        `CurrentAnalysisReader`, never to pick a document's analysis."""
        ...

    async def find_parsed_document_id(self, analysis_id: str) -> str | None: ...

    async def find_parsed_ids(self, analysis_ids: list[str]) -> set[str]: ...

    async def parse_json(self, analysis_id: str) -> str | None: ...

    async def update_status(self, job: AnalysisJob) -> None: ...

    async def complete_and_select(self, job: AnalysisJob) -> None:
        """Persist a completed analysis and make it the current one, atomically."""
        ...

    async def update_progress(self, analysis_id: str, current: int, total: int) -> None: ...

    async def update_chunks(self, analysis_id: str, chunks_json: str) -> bool: ...

    async def delete(self, analysis_id: str) -> bool:
        """Delete an analysis; when it was the current one, select the latest
        remaining completed analysis with a Docling document, atomically."""
        ...

    async def delete_by_document(self, document_id: str) -> int: ...


class AnalysisSetupRepository(Protocol):
    """Port for the content-addressed setups analyses are made with (#451)."""

    async def save(self, setup: AnalysisSetup) -> str:
        """Keep `setup` once, whoever saves it first, and return its hash."""
        ...

    async def find_by_hash(self, setup_hash: str) -> AnalysisSetup | None: ...


class AnalysisEditRepository(Protocol):
    async def find_stream(self, analysis_id: str) -> EditStream | None: ...

    async def create_stream(self, stream: EditStream) -> None: ...

    async def list_commands(self, analysis_id: str) -> list[StoredEditCommand]: ...

    async def find_last_sequence(self, analysis_id: str) -> int:
        """The sequence of the last stored command, 0 for an empty stream:
        `list_commands` without reading a command."""
        ...

    async def find_cache(self, analysis_id: str) -> EditedAnalysisCache | None: ...

    async def save_commands_and_cache(
        self,
        *,
        stream: EditStream,
        commands: list[EditCommand],
        expected_sequence: int,
        cache: EditedAnalysisCache,
        expected_head: ExpectedHeadRevision | None = None,
    ) -> list[StoredEditCommand]:
        """Append `commands` and replace the working copy, in one transaction.

        The stream is stamped with `stream.engine_version`, the engine that
        projected this working copy.
        """
        ...


class PageReviewRepository(Protocol):
    """Port for the verified pages of an analysis (#459)."""

    async def list_for_analysis(self, analysis_id: str) -> list[PageReview]:
        """The verified pages of an analysis, by page number."""
        ...

    async def save(self, review: PageReview) -> None:
        """Mark a page verified, replacing an earlier mark on that page."""
        ...

    async def delete(self, analysis_id: str, page_number: int) -> None: ...

    async def set_modified_since(self, analysis_id: str, modified: dict[int, bool]) -> None:
        """Record, for each page number given, whether it changed since it
        was verified."""
        ...

    async def count_verified(self, analysis_ids: list[str]) -> dict[str, int]:
        """Pages verified and unchanged since, for each analysis that has any."""
        ...


class AnalysisResultListener(Protocol):
    """Told when a saved edit changes the result of an analysis (#459)."""

    async def on_result_saved(self, analysis_id: str, pages_json: str) -> None: ...


class CurrentAnalysisResultReader(Protocol):
    """Read the analysis result downstream features use, edits included.

    Implemented by the analysis editor service; chunking and export depend on
    this read side only.
    """

    async def load_current_edited(self, document_id: str) -> EditorSnapshot:
        """The document's current analysis with its saved edits.

        `CurrentAnalysisReader.load_current_original` reads the same analysis
        without them."""
        ...

    async def load_editor(
        self, document_id: str, analysis_id: str | None = None
    ) -> EditorSnapshot: ...

    async def read_applied_sequence(self, analysis_id: str) -> int:
        """The saved-edit sequence `load_editor` would report for this
        analysis, 0 without edits, read without projecting the document."""
        ...


class AnalysisDocumentEngine(Protocol):
    """Apply editor commands to a canonical document and project the result (#394).

    The engine owns the document model (Docling): services only exchange the
    serialized base document, commands and `ProjectedAnalysis`. Both methods
    are CPU-bound and synchronous; callers run them in a worker thread.
    """

    def project(
        self,
        document_json: str,
        *,
        base_analysis_id: str,
        commands: list[EditCommand],
    ) -> ProjectedAnalysis:
        """Replay `commands` on the base document and project the edited result."""
        ...

    def project_serialized(
        self,
        document_json: str,
        *,
        base_analysis_id: str,
        editor_model_json: str,
        content_markdown: str | None = None,
        content_html: str | None = None,
        pages_json: str | None = None,
    ) -> ProjectedAnalysis:
        """Project an already edited working copy without replaying commands.

        When the stored editor model carries its outline and the stored
        Markdown, HTML and pages are given, the projection is read back from
        them as is, without parsing the document; otherwise (a working copy
        stored before the outline was) the document is projected again.
        """
        ...

    def apply_on_cached(
        self,
        cache_document_json: str,
        *,
        base_analysis_id: str,
        editor_model_json: str,
        commands: list[EditCommand],
    ) -> ProjectedAnalysis:
        """Apply `commands` on a working copy and project the result.

        The working copy must be the projection of every command before
        `commands`: its editor model maps each logical id to the element's
        current reference. Raises when the working copy cannot be read or a
        command cannot be applied; the caller then replays the whole stream.
        """
        ...


@runtime_checkable
class EmbeddingService(Protocol):
    """Port for text-to-vector embedding.

    Implementations may call a local model, a remote microservice, etc.
    """

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embedding vectors for a batch of texts."""
        ...


@runtime_checkable
class VectorStore(Protocol):
    """Port for vector storage and retrieval.

    Implementations (OpenSearch, pgvector, Qdrant, etc.) must satisfy this
    contract. The port uses domain types from vector_schema — no infrastructure
    details leak into the domain.
    """

    async def ensure_index(self, index_name: str, mapping: dict) -> None:
        """Create the index if it does not exist. No-op if it already exists."""
        ...

    async def index_chunks(self, index_name: str, chunks: list[IndexedChunk]) -> int:
        """Bulk-index a list of chunks. Returns the number of successfully indexed chunks."""
        ...

    async def search_similar(
        self,
        index_name: str,
        embedding: list[float],
        *,
        k: int = 10,
        doc_id: str | None = None,
    ) -> list[SearchResult]:
        """Find the k nearest chunks by embedding similarity.

        Args:
            index_name: Target index.
            embedding: Query vector.
            k: Number of results to return.
            doc_id: If provided, restrict search to chunks from this document.
        """
        ...

    async def search_fulltext(
        self,
        index_name: str,
        query_text: str,
        *,
        k: int = 10,
        doc_id: str | None = None,
    ) -> list[SearchResult]:
        """Full-text search on the chunk content, optionally within one document."""
        ...

    async def delete_document(self, index_name: str, doc_id: str) -> int:
        """Delete all chunks for a document from the index. Returns count deleted."""
        ...

    async def ping(self) -> bool:
        """Cheap reachability probe — True if the backing store responds.
        Used by health checks; should not throw."""
        ...


class VectorStorePool(Protocol):
    """Per-connection cache of vector store clients, one per `(url, username, password)` (#279)."""

    async def get(
        self,
        url: str,
        *,
        username: str | None = None,
        password: str | None = None,
        verify_certs: bool = False,
    ) -> VectorStore: ...


class GraphDriverPool(Protocol):
    """Per-connection cache of graph store drivers, one per `(uri, user, password)` (#279).

    The driver stays opaque to services: it is handed straight to an injected
    `GraphWriter` factory.
    """

    async def get(
        self,
        uri: str,
        user: str,
        password: str,
        *,
        database: str = "neo4j",
    ) -> Any: ...


class AppSettingsRepository(Protocol):
    """Port for the namespaced runtime-config override store (#317).

    Values are opaque TEXT — the consuming service owns (de)serialization.
    One namespace per runtime-configurable domain: `ask`, `mcp`.
    """

    async def get_namespace(self, namespace: str) -> dict[str, str]: ...

    async def set_many(self, namespace: str, values: dict[str, str]) -> None: ...

    async def delete_namespace(self, namespace: str) -> int:
        """Drop every override in `namespace`. Returns the number of rows removed."""
        ...

    async def replace_namespace(self, namespace: str, values: dict[str, str]) -> None:
        """Make `values` the whole override set of `namespace`, in one
        transaction: keys absent from `values` lose their row (#364)."""
        ...


@runtime_checkable
class LLMHostProbe(Protocol):
    """Port for probing an LLM host: reachability + installed models (#317).

    Implementations must never raise — transport/protocol failures map to
    `LLMHostProbeResult(reachable=False, error=...)` so the API layer can
    return a plain 200 carrying the outcome.
    """

    async def probe(self, host: str) -> LLMHostProbeResult: ...


class ModelPuller(Protocol):
    """Port for downloading a model into a local runtime (#470): Ollama, or
    Tetra, which speaks its API.

    `pull` yields the runtime's progress as it comes and never raises: a
    runtime that does not answer, or refuses the model, ends the stream with
    a `PullProgress` whose `error` says why. Closing the stream early stops
    the download.
    """

    def pull(self, host: str, model: str) -> AsyncIterator[PullProgress]: ...


class LLMKeyProbe(Protocol):
    """Port for checking a key and a model with a hosted provider (#464).

    Like `LLMHostProbe`, it never raises: a refused key or an unknown model
    is `LLMHostProbeResult(reachable=False, error=...)`. The error names what
    to check, never the key.
    """

    async def probe(
        self, api_key: str | None, model_id: str, *, base_url: str | None = None
    ) -> LLMHostProbeResult:
        """`api_key` is None only for a provider that may need none (#468);
        `base_url` is the address of one whose address the admin types."""
        ...


class SecretBox(Protocol):
    """Port for keeping a secret unreadable at rest: what is sealed is what
    goes to the database."""

    def seal(self, plaintext: str) -> str: ...

    def open(self, sealed: str) -> str:
        """The secret of `sealed`. Raises when it was not sealed by this box."""
        ...


@runtime_checkable
class DocumentTreeReader(Protocol):
    """Port for walking a `DoclingDocument` JSON tree (#audit-01).

    Exposes the Docling-shape navigation primitives (item iteration,
    inline-group filter, collapse index for nested structures) so callers
    in `services/` can stay format-agnostic and never reach into
    `infra/docling_tree.py` directly. The adapter encapsulates every
    Docling-specific assumption (label taxonomy, parent.$ref/cref shape,
    InlineGroup collapsing, etc.).
    """

    def iter_items(self, doc_data: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
        """Yield `(source_list_key, item)` for every item in
        texts/tables/pictures/groups."""
        ...

    def is_inline_group(self, item: dict[str, Any]) -> bool:
        """True iff `item` is a Docling InlineGroup (paragraph of mixed
        style runs collapsed into a single Paragraph projection)."""
        ...

    def build_collapse_index(
        self, doc_data: dict[str, Any]
    ) -> tuple[set[str], dict[str, dict[str, Any]]]:
        """Return `(skip_refs, inline_meta)` — refs to omit from any
        projection and per-InlineGroup aggregated metadata (text + provs).
        """
        ...

    def list_dfs_order(
        self, doc_data: dict[str, Any], skip_refs: set[str] | None = None
    ) -> list[str]:
        """Return `self_ref`s in reading order (DFS pre-order from body),
        omitting `skip_refs`."""
        ...

    def iter_provs(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        """Flatten an item's provenance into rows carrying `page_no`,
        `bbox_l/t/r/b`, `coord_origin` and the char span."""
        ...

    def iter_pages(self, doc_data: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """Yield `{page_no, width, height}` for every page of the parse."""
        ...


@runtime_checkable
class PageRasterizer(Protocol):
    """Port for turning a stored document into page images.

    Rasterising is infrastructure — poppler, PIL, a file on disk — while the
    dpi ladder and the byte budget that drive it are policy. The split runs
    here: the adapter renders and crops what it is told to, the service
    decides what to ask for.
    """

    def render_page(self, storage_path: str, *, page: int, dpi: int, fmt: str = "PNG") -> bytes:
        """Return `page` of the document at `storage_path` as `fmt` bytes:
        `"PNG"`, or `"WEBP"` encoded losslessly. Raises `FileNotFoundError`
        when the file is missing, `ValueError` when the page does not exist."""
        ...

    def crop(
        self,
        png: bytes,
        box: tuple[int, int, int, int],
        *,
        fmt: str = "PNG",
    ) -> RasterCrop:
        """Crop a PNG to `box` (left, top, right, bottom in pixels), clamped
        to the image, and re-encode it as `fmt` (`"PNG"` or `"WEBP"`)."""
        ...


@runtime_checkable
class PdfInspector(Protocol):
    """Port for reading a stored PDF's page geometry, without rendering it."""

    def read_page_sizes(self, storage_path: str) -> list[PageDetail]:
        """Size of each page, in points, without elements. Raises
        `FileNotFoundError` when the file is missing."""
        ...

    def count_pages(self, storage_path: str) -> int:
        """Number of pages. Raises when the file is not a readable PDF."""
        ...

    def count_uploaded_pages(self, storage_path: str) -> int | None:
        """Number of pages of a PDF just uploaded, or None when it cannot be
        read (damaged, locked, no PDF tool). Never raises."""
        ...


@runtime_checkable
class PageTextReader(Protocol):
    """Port for reading a stored PDF's text layer, character by character.

    Where each character sits is infrastructure — pdfium, a file on disk —
    while finding a quote among them is domain logic (`domain.quote_marks`).
    """

    def read_glyphs(self, storage_path: str, *, page: int) -> list[Glyph]:
        """Every character of `page`, in the text layer's order, each with its
        box as fractions of the page from the top-left corner. Empty for a
        page it cannot place characters on (a rotated page, a scan)."""
        ...


@runtime_checkable
class GraphReader(Protocol):
    """Port for reading a document's graph projection from the graph store.

    Returns a wire-ready `GraphPayload` — the adapter owns both the query
    and the shape conversion so the service layer never sees driver types.
    Returns `None` when the document is unknown to the graph store.
    """

    async def fetch(self, doc_id: str, *, max_pages: int = 200) -> GraphPayload | None: ...


@runtime_checkable
class GraphWriter(Protocol):
    """Port for writing a document and its chunks into a graph store.

    Two distinct write paths exist by design: `write_document_tree` runs
    after analysis (full DoclingDocument tree), `write_chunks` runs after
    ingestion (chunks linked to the tree). Adapters that don't support
    both paths still must implement them (raise `NotImplementedError`
    rather than silently no-op so the caller can decide whether to fail).

    `ping()` mirrors the `VectorStore` port for the test-connection use
    case — `StoreService.test_connection` calls it through the resolver-
    produced `IngestionTargets.graph_writer` so the service layer never
    needs to touch the underlying driver.
    """

    async def write_document_tree(
        self,
        *,
        doc_id: str,
        filename: str,
        document_json: str,
    ) -> None: ...

    async def write_chunks(
        self,
        *,
        doc_id: str,
        chunks_json: str,
    ) -> None: ...

    async def ping(self) -> bool:
        """Cheap reachability probe — True if the graph store responds.
        Should not throw on connection failure; let the adapter map errors
        into False so the caller can return a clean (ok=False, reason)."""
        ...


@runtime_checkable
class SectionRanker(Protocol):
    """Port for ranking the sections of a document against a question (#462).

    One call scores every passage. Blocking: the caller runs it off the event
    loop. A ranker that cannot answer (its model does not load) raises; the
    caller turns that into an error the reader sees.
    """

    def rank(self, question: str, passages: list[str]) -> Ranking:
        """One score per passage, in the order given, higher is better."""
        ...


@runtime_checkable
class ChatModel(Protocol):
    """Port for the model that words an answer (#462).

    It produces text, never actions: Ask's control flow is fixed code.
    """

    @property
    def model_id(self) -> str:
        """The model's name, as recorded with each answer."""
        ...

    @property
    def remote_provider(self) -> str | None:
        """Who the model is run by, when it runs outside this machine
        ("Anthropic", "OpenAI"): what it is given to answer from is then
        sent to them, and the interface says so (#464). None for a model on
        this machine."""
        ...

    def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        """The reply, piece by piece as the model writes it.

        A generator, so that a caller that has read enough closes it
        (`aclose`) and the model stops writing. `context_tokens` is the
        window the conversation may need, for an adapter that sizes one; the
        same value for every call, or a host reloads its model between them.
        Raises `domain.ask.ChatModelError` when the model cannot answer.
        """
        ...


class AskThreadRepository(Protocol):
    """Port for the conversation kept with an analysis (#462): one thread
    each, deleted with the analysis, the last `MAX_THREAD_TURNS` turns kept."""

    async def open_thread(self, analysis_id: str) -> str:
        """The id of the thread of an analysis, created when there is none.

        A turn takes it before it starts and stores under it: a thread
        cleared meanwhile is another thread, and the turn is not kept."""
        ...

    async def list_recent(self, analysis_id: str, limit: int) -> list[AskHistoryEntry]:
        """The last `limit` messages, oldest first, without what the answers
        showed: what a new turn needs of the earlier ones."""
        ...

    async def list_messages(self, analysis_id: str) -> list[AskMessage]:
        """The messages of the thread, oldest first; empty without a thread."""
        ...

    async def append(self, thread_id: str, messages: list[AskMessage]) -> bool:
        """Add messages at the end of the thread and drop its oldest turns
        past the cap. False, and nothing stored, when the thread is gone."""
        ...

    async def clear(self, analysis_id: str) -> None:
        """Forget the thread. Does nothing when there is none."""
        ...


@runtime_checkable
class TokenVerifier(Protocol):
    """Port for resolving an incoming bearer token (or absence thereof) into a `Principal`.

    Implementations handle `AUTH_MODE` semantics (`disabled`, `fake-oidc`, `oidc`),
    JWKS signature verification, and configurable JWT claim extraction,
    raising `AuthenticationError` (401) or `MissingOrganizationError` (403) on failure.
    """

    async def verify_token(self, token: str | None) -> Principal: ...


@runtime_checkable
class RequestAuthenticator(Protocol):
    """Port for authenticating an incoming request's credentials into a `Principal`.

    Generalizes authentication beyond OIDC bearer tokens so adapters for trusted
    reverse-proxy headers (e.g. `oauth2-proxy`), API keys, or multi-issuer OIDC
    fit behind one boundary without changing `api/deps.py`.
    """

    async def authenticate(self, credentials: RequestCredentials) -> Principal: ...


@runtime_checkable
class Authorizer(Protocol):
    """Port for resolving a caller's `AccessScope` and enforcing `(Action, Resource)` checks.

    Decouples policy evaluation (`LocalAuthorizer` in disabled mode vs
    `RbacAuthorizer` in OIDC modes, or future external policy engines) from
    FastAPI dependencies and services.
    """

    def resolve_scope(
        self,
        principal: Principal,
        *,
        admin_token_valid: bool = False,
    ) -> AccessScope: ...

    def authorize(
        self,
        scope: AccessScope,
        action: Action,
        resource: Resource,
        *,
        resource_context: ResourceContext | None = None,
    ) -> None: ...


@runtime_checkable
class ApiKeyRepository(Protocol):
    """Port for organization-scoped API key persistence.

    `find_by_hash` is intentionally unscoped because `ApiKeyAuthenticator` runs
    inside `AccessPolicyMiddleware` before `AccessScope` is bound. All other
    methods read the tenant from `domain.access_context.require_current_scope()`.
    """

    async def insert(self, api_key: ScopedApiKey) -> None: ...

    async def find_by_hash(self, key_hash: str) -> ScopedApiKey | None: ...

    async def find_by_id(self, key_id: str) -> ScopedApiKey | None: ...

    async def list_for_current_org(
        self,
        *,
        include_revoked: bool = True,
    ) -> list[ScopedApiKey]: ...

    async def revoke(self, key_id: str, *, revoked_at: datetime) -> bool: ...

    async def revoke_by_workspace(self, workspace_id: str, *, revoked_at: datetime) -> int: ...


@runtime_checkable
class OrgMemberRepository(Protocol):
    """Port for the provider-agnostic per-organization member auto-directory."""

    async def record_seen(self, principal: Principal) -> None: ...

    async def find_by_user_id(self, user_id: str) -> OrgMember | None: ...

    async def search(self, query: str | None = None) -> list[OrgMember]: ...


@runtime_checkable
class WorkspaceRepository(Protocol):
    """Port for team workspaces and workspace membership persistence."""

    async def insert(self, workspace: Workspace) -> None: ...

    async def find_all(self) -> list[Workspace]: ...

    async def find_by_id(self, workspace_id: str) -> Workspace | None: ...

    async def find_by_slug(self, slug: str) -> Workspace | None: ...

    async def exists_in_current_org(self, workspace_id: str) -> bool: ...

    async def update(
        self,
        workspace_id: str,
        *,
        name: str | None = None,
        slug: str | None = None,
        description: str | None = None,
        update_description: bool = False,
        visibility: str | None = None,
    ) -> Workspace | None: ...

    async def update_owner(self, workspace_id: str, owner_user_id: str) -> Workspace | None: ...

    async def detach_sample_documents(self, workspace_id: str) -> int: ...

    async def delete(self, workspace_id: str) -> bool: ...

    async def list_members(self, workspace_id: str) -> list[WorkspaceMember]: ...

    async def find_member_role_for_current_user(self, workspace_id: str) -> str | None: ...

    async def find_member_roles_for_current_user(
        self, workspace_ids: Sequence[str]
    ) -> dict[str, str]: ...

    async def upsert_member(self, member: WorkspaceMember) -> WorkspaceMember: ...

    async def delete_member(self, workspace_id: str, member_id: str) -> bool: ...


@runtime_checkable
class AccessRequestRepository(Protocol):
    """Port for `access_requests` rows, always scoped to the active organization."""

    async def find_requestable_document(self, document_id: str) -> RequestableDocument | None:
        """Return an active (not trashed) document of the active org, readable or not."""
        ...

    async def create(self, request: AccessRequest) -> AccessRequest:
        """Insert a pending request; raise `DuplicatePendingRequestError` on a second one."""
        ...

    async def get(self, request_id: str) -> AccessRequest | None: ...

    async def find_pending(
        self, document_id: str, requester_user_id: str
    ) -> AccessRequest | None: ...

    async def latest_for_requester(
        self, document_id: str, requester_user_id: str
    ) -> AccessRequest | None: ...

    async def count_created_since(self, requester_user_id: str, since: datetime) -> int: ...

    async def list_for_requester(self, requester_user_id: str) -> list[AccessRequest]: ...

    async def list_pending_for_approver(
        self, approver_user_id: str, *, all_documents: bool
    ) -> list[AccessRequest]:
        """Pending requests on documents owned by `approver_user_id` (or every one when
        `all_documents`, for org admins)."""
        ...

    async def decide(
        self,
        request_id: str,
        *,
        status: str,
        decided_by_user_id: str,
        decided_at: datetime,
        granted_role: str | None,
        granted_expires_at: datetime | None = None,
    ) -> bool:
        """Move a pending request to `status`; `False` when it was no longer pending."""
        ...


class DocumentShareRepository(Protocol):
    """Port for direct per-document share grants."""

    async def list_for_document(self, document_id: str) -> list[DocumentShare]: ...

    async def upsert(self, share: DocumentShare, *, set_expiry: bool = True) -> DocumentShare:
        """Insert or update a grant; `set_expiry=False` keeps an existing grant's expiry."""
        ...

    async def delete(self, document_id: str, share_id: str) -> bool: ...


@runtime_checkable
class ShareLinkRepository(Protocol):
    """Port for view-only document share links (`share_links`).

    Every method is tenant-scoped to the current `AccessScope.org_id`.
    """

    async def create(self, link: ShareLink) -> ShareLink: ...

    async def list_for_document(self, document_id: str) -> list[ShareLink]: ...

    async def revoke(self, document_id: str, link_id: str, now: datetime) -> ShareLink | None:
        """Mark a link revoked and drop the viewer grants it gave; `None` if unknown."""
        ...

    async def find_redeemable(self, token_hash: str, now: datetime) -> tuple[ShareLink, str] | None:
        """Return `(link, document_owner_user_id)` for an active link on a live document.

        Unknown, expired and revoked links, links of another org, and links whose
        document is deleted all return `None`; the caller cannot tell them apart.
        """
        ...

    async def grant_viewer(
        self, link: ShareLink, user_id: str, email: str | None, now: datetime
    ) -> bool:
        """Give `user_id` a viewer `document_shares` grant tied to `link`.

        Idempotent. A still-active direct grant is left untouched. Returns
        whether a grant was written.
        """
        ...


@runtime_checkable
class GroupRepository(Protocol):
    """Port for org-level groups and their user memberships (scoped to the current org)."""

    async def list_groups(self) -> list[Group]: ...

    async def find_by_id(self, group_id: str) -> Group | None: ...

    async def find_by_name(self, name: str) -> Group | None: ...

    async def insert(self, group: Group) -> Group: ...

    async def rename(self, group_id: str, name: str) -> Group | None: ...

    async def delete(self, group_id: str) -> bool: ...

    async def list_members(self, group_id: str) -> list[GroupMember]: ...

    async def add_member(self, group_id: str, user_id: str) -> GroupMember: ...

    async def remove_member(self, group_id: str, user_id: str) -> bool: ...


class ResourceTargetKind(StrEnum):
    """Kind of resource targeted by an HTTP request."""

    DOCUMENT = "document"
    ANALYSIS = "analysis"
    WORKSPACE = "workspace"


@dataclass(frozen=True)
class ResourceTarget:
    """Resource identifier extracted at the transport boundary."""

    kind: ResourceTargetKind
    resource_id: str
    include_deleted: bool = False
    trash_only: bool = False


@dataclass(frozen=True)
class ResolvedResourceAccess:
    """Outcome of resolving object-level visibility and effective permissions."""

    exists_or_visible: bool
    effective_scope: AccessScope


@dataclass(frozen=True)
class DocumentAccessFlags:
    """Per-document UI/API capability flags computed for a caller."""

    can_edit: bool
    can_delete: bool
    can_manage_access: bool


@runtime_checkable
class ResourceAccessResolver(Protocol):
    """Boundary port computing effective per-resource capabilities for `AccessPolicyMiddleware`."""

    async def resolve(
        self, scope: AccessScope, target: ResourceTarget
    ) -> ResolvedResourceAccess: ...

    async def resolve_documents_flags(
        self, scope: AccessScope, docs: Sequence[Document]
    ) -> dict[str, DocumentAccessFlags]: ...
