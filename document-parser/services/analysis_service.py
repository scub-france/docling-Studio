"""Analysis service — async document parsing orchestration.

Uses injected ports (converter, chunker, repositories) so the service is
decoupled from infrastructure implementations.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import math
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, cast

from domain.chunk_serialization import dump_chunk_results
from domain.confidence import serialize_confidence
from domain.exceptions import InvalidLifecycleTransitionError
from domain.models import AnalysisJob, AnalysisOutput, AnalysisStatus
from domain.ports import PageBatchMerger
from domain.services import classify_error
from domain.value_objects import (
    AnalysisSetup,
    ChunkingOptions,
    ChunkResult,
    ConversionOptions,
    ConversionResult,
    DocumentLifecycleState,
    EngineKind,
)
from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.authorization import AccessScope
    from domain.ports import (
        AnalysisRepository,
        AnalysisSetupRepository,
        DoclingDocumentImporter,
        DocumentChunker,
        DocumentConverter,
        DocumentFileStore,
        DocumentRepository,
        GraphWriter,
        PdfInspector,
    )

logger = logging.getLogger(__name__)


# Maximum number of concurrent analysis jobs to prevent resource exhaustion.
_DEFAULT_MAX_CONCURRENT = 3


class AnalysisDocumentNotFoundError(ServiceError):
    """The document an analysis is created for, or imported into, does not exist."""

    http_status = 404


class InvalidDoclingDocumentError(ServiceError):
    """The imported payload is not a valid Docling document."""

    http_status = 400


class AnalysisRefusedError(ServiceError):
    """An analysis cannot take what is asked of it: it is missing or not
    completed, its chunks or document data are absent or unreadable, or the
    chunk index is out of range."""

    http_status = 400


class AnalysisNotFoundError(ServiceError):
    """The analysis asked for does not exist."""

    http_status = 404


class AnalysisSetupNotFoundError(ServiceError):
    """The analysis recorded no setup (made before #451), or it is gone."""

    http_status = 404


class AnalysisNotReproducibleError(ServiceError):
    """The analysis was imported, not converted: no conversion to re-run."""

    http_status = 409


@dataclass(frozen=True)
class AnalysisRun:
    """An analysis to run: the job, the file, its options, and its initiating tenant scope."""

    analysis_id: str
    file_path: str
    filename: str
    pipeline_options: dict | None = None
    chunking_options: dict | None = None
    scope: AccessScope = field(kw_only=True)


@dataclass(frozen=True)
class PageBatching:
    """How a document's pages are split into conversion batches."""

    total_pages: int
    batch_size: int


@dataclass(frozen=True)
class AnalysisConfig:
    """Configuration values needed by AnalysisService, extracted from settings."""

    default_table_mode: str = "accurate"
    batch_page_size: int = 0
    neo4j_required: bool = False  # if True, ingestion fails when Neo4j write fails
    conversion_timeout: int = 600  # seconds, for one conversion or one batch
    max_concurrent: int = _DEFAULT_MAX_CONCURRENT  # analyses converting at once
    # What a run records in its setup (#451): the conversion engine and its
    # version, and the version of what deserializes an imported document.
    engine_kind: EngineKind = EngineKind.LOCAL
    engine_version: str = "unknown"
    import_engine_version: str = "unknown"


def _plan_batches(batching: PageBatching) -> list[tuple[int, int]]:
    """The 1-based page range of each batch, in order."""
    num_batches = math.ceil(batching.total_pages / batching.batch_size)
    starts = [index * batching.batch_size + 1 for index in range(num_batches)]
    return [(start, min(start + batching.batch_size - 1, batching.total_pages)) for start in starts]


class AnalysisService:
    """Orchestrates document analysis using injected ports."""

    def __init__(
        self,
        converter: DocumentConverter,
        analysis_repo: AnalysisRepository,
        document_repo: DocumentRepository,
        *,
        chunker: DocumentChunker | None = None,
        config: AnalysisConfig = AnalysisConfig(),
        graph_writer: GraphWriter | None = None,
        docling_importer: DoclingDocumentImporter | None = None,
        pdf_inspector: PdfInspector | None = None,
        setup_repo: AnalysisSetupRepository | None = None,
        file_store: DocumentFileStore | None = None,
    ):
        self._converter = converter
        self._chunker = chunker
        self._analysis_repo = analysis_repo
        self._document_repo = document_repo
        self._semaphore = asyncio.Semaphore(config.max_concurrent)
        self._running_tasks: dict[str, asyncio.Task] = {}
        self._background_tasks: set[asyncio.Task] = set()
        self._config = config
        # None when no graph store is wired in.
        self._graph_writer = graph_writer
        self._docling_importer = docling_importer
        self._pdf_inspector = pdf_inspector
        # Reads the recorded setups back (#451); writes go with the job.
        self._setup_repo = setup_repo
        # Hashes the input file of a run; None: no `source_sha256` recorded.
        self._file_store = file_store
        # Duck-typed recorder for document versions (#267). Wired at boot
        # to `VersionService.record_on_analysis` so each
        # successful analysis appends a frozen pair to History.
        self._version_recorder = None

    def set_version_recorder(self, version_service) -> None:
        """Inject the document-version recorder (#267, post-construction
        wiring). Contract: a coroutine
        `(document_id: str, analysis_id: str, *, scope: AccessScope) -> DocumentVersion`.
        """
        self._version_recorder = version_service

    async def create(
        self,
        document_id: str,
        *,
        scope: AccessScope,
        pipeline_options: dict | None = None,
        chunking_options: dict | None = None,
    ) -> AnalysisJob:
        """Create a new analysis job and launch background processing."""
        doc = await self._document_repo.find_by_id(document_id, scope=scope)
        if not doc:
            raise AnalysisDocumentNotFoundError(f"Document not found: {document_id}")

        job = AnalysisJob(
            document_id=document_id,
            org_id=scope.org_id,
            created_by_user_id=scope.user_id,
        )
        job.document_filename = doc.filename
        # The setup is known from the start (#451); the run records it again
        # with the hash of the file it reads. Options that do not build fail
        # the run, as they always have, rather than the request.
        try:
            setup = self._conversion_setup(self._build_conversion_options(pipeline_options))
        except (TypeError, ValueError):
            setup = None
        if setup is not None:
            job.record_setup(setup, None)
        await self._analysis_repo.insert(job, scope=scope)

        task = asyncio.create_task(
            self._run_analysis(
                AnalysisRun(
                    job.id,
                    doc.storage_path,
                    doc.filename,
                    pipeline_options,
                    chunking_options,
                    scope=scope,
                )
            )
        )
        self._running_tasks[job.id] = task
        task.add_done_callback(
            functools.partial(self._on_task_done, analysis_id=job.id, scope=scope)
        )

        return job

    async def import_docling_document(
        self, document_id: str, document: dict, *, scope: AccessScope
    ) -> AnalysisJob:
        """Persist a supplied Docling document as a completed analysis.

        Importing skips conversion but otherwise follows the normal completion
        path, keeping exports, history, lifecycle, and graph data consistent.
        """
        doc = await self._document_repo.find_by_id(document_id, scope=scope)
        if not doc:
            raise AnalysisDocumentNotFoundError(f"Document not found: {document_id}")

        if not self._docling_importer:
            raise RuntimeError("Docling document importer is not configured")
        # Validation and the three exports are CPU-bound and grow with the
        # document: run them in a worker thread so one import does not stall
        # every other request on the event loop.
        try:
            result = await asyncio.to_thread(self._docling_importer.deserialize, document)
        except ValueError as exc:
            raise InvalidDoclingDocumentError(str(exc)) from exc

        job = AnalysisJob(
            document_id=document_id,
            org_id=scope.org_id,
            created_by_user_id=scope.user_id,
        )
        job.document_filename = doc.filename
        job.record_setup(
            self._import_setup(),
            await self._hash_source(doc.storage_path, org_id=scope.org_id),
        )
        await self._analysis_repo.insert(job, scope=scope)
        job.mark_running()
        await self._analysis_repo.update_status(job, scope=scope)
        await self._finalize_analysis(job.id, result, chunking_options=None, scope=scope)

        completed_job = await self._analysis_repo.find_by_id(job.id, scope=scope)
        if not completed_job:
            raise AnalysisRefusedError(f"Analysis not found: {job.id}")
        return completed_job

    async def find_all(self, *, scope: AccessScope) -> list[AnalysisJob]:
        """Return all analysis jobs, newest first."""
        return await self._analysis_repo.find_all(scope=scope)

    async def find_all_summaries(self, *, scope: AccessScope) -> list[AnalysisJob]:
        """Return all analysis jobs without their content, newest first (#354)."""
        return await self._analysis_repo.find_all_summaries(scope=scope)

    async def find_summaries_by_document(
        self, document_id: str, *, scope: AccessScope
    ) -> list[AnalysisJob]:
        """Every analysis of one document without its content, newest first."""
        return await self._analysis_repo.find_summaries_by_document(document_id, scope=scope)

    async def find_by_document(self, document_id: str, *, scope: AccessScope) -> list[AnalysisJob]:
        """Return analysis jobs for a given document, newest first."""
        return await self._analysis_repo.find_by_document(document_id, scope=scope)

    async def find_by_id(self, analysis_id: str, *, scope: AccessScope) -> AnalysisJob | None:
        """Find an analysis job by ID, or return None."""
        return await self._analysis_repo.find_by_id(analysis_id, scope=scope)

    async def find_setup(self, setup_hash: str | None) -> AnalysisSetup | None:
        """The recorded setup of that hash, None when there is none (#451)."""
        if setup_hash is None or self._setup_repo is None:
            return None
        return await self._setup_repo.find_by_hash(setup_hash)

    async def reproduce(self, analysis_id: str, *, scope: AccessScope) -> AnalysisJob:
        """Start a new analysis of the same document with the same setup (#451).

        The stored conversion options are passed as they are, `table_mode`
        included, so the new run converts exactly as the first one did; the
        engine and batching are the ones running now, and the new run
        records them in its own setup.

        Raises:
            AnalysisNotFoundError: no such analysis.
            AnalysisSetupNotFoundError: it recorded no setup.
            AnalysisNotReproducibleError: it was imported, not converted.
        """
        job = await self._analysis_repo.find_summary_by_id(analysis_id, scope=scope)
        if job is None:
            raise AnalysisNotFoundError(f"Analysis not found: {analysis_id}")
        setup = await self.find_setup(job.setup_hash)
        if setup is None:
            raise AnalysisSetupNotFoundError(f"Analysis {analysis_id} has no recorded setup")
        if setup.engine_kind == EngineKind.JSON_IMPORT:
            raise AnalysisNotReproducibleError(
                f"Analysis {analysis_id} was imported: there is no conversion to re-run"
            )
        return await self.create(
            job.document_id,
            scope=scope,
            pipeline_options=asdict(setup.conversion_options),
        )

    async def delete(self, analysis_id: str, *, scope: AccessScope) -> bool:
        """Delete an analysis job within `scope`, cancelling any running task if owned."""
        deleted = await self._analysis_repo.delete(analysis_id, scope=scope)
        if deleted:
            task = self._running_tasks.pop(analysis_id, None)
            if task and not task.done():
                task.cancel()
                logger.info("Cancelled running task for job %s", analysis_id)
        return deleted

    async def _load_completed_job(self, analysis_id: str, *, scope: AccessScope) -> AnalysisJob:
        """The analysis, refused unless it exists and has completed."""
        job = await self._analysis_repo.find_by_id(analysis_id, scope=scope)
        if not job:
            raise AnalysisRefusedError(f"Analysis not found: {analysis_id}")
        if job.status != AnalysisStatus.COMPLETED:
            raise AnalysisRefusedError(f"Analysis is not completed: {analysis_id}")
        return job

    async def _load_chunks(
        self, analysis_id: str, chunk_index: int, *, scope: AccessScope
    ) -> list[dict]:
        """A completed analysis's chunks, refused unless `chunk_index` is one."""
        job = await self._load_completed_job(analysis_id, scope=scope)
        if not job.chunks_json:
            raise AnalysisRefusedError(f"No chunks available: {analysis_id}")
        try:
            chunks = json.loads(job.chunks_json)
        except ValueError as exc:
            raise AnalysisRefusedError(str(exc)) from exc
        if chunk_index < 0 or chunk_index >= len(chunks):
            raise AnalysisRefusedError(f"Chunk index out of range: {chunk_index}")
        return chunks

    async def rechunk(
        self, analysis_id: str, chunking_options: dict, *, scope: AccessScope
    ) -> list[ChunkResult]:
        """Re-chunk an existing completed analysis with new options."""
        job = await self._load_completed_job(analysis_id, scope=scope)
        if not job.document_json:
            raise AnalysisRefusedError(f"No document data available for re-chunking: {analysis_id}")
        if not self._chunker:
            raise AnalysisRefusedError("Chunking is not available")

        options = ChunkingOptions(**chunking_options)
        try:
            chunks = await self._chunker.chunk(job.document_json, options)
        except ValueError as exc:
            # A stored document the chunker cannot read (empty, malformed).
            raise AnalysisRefusedError(str(exc)) from exc

        chunks_json = dump_chunk_results(chunks)
        await self._analysis_repo.update_chunks(analysis_id, chunks_json, scope=scope)

        # Re-chunk drives the document into Chunked (idempotent if already
        # Chunked; #204 will mark per-store links Stale separately).
        await self._transition_document(
            job.document_id, DocumentLifecycleState.CHUNKED, scope=scope
        )

        return chunks

    async def update_chunk_text(
        self, analysis_id: str, chunk_index: int, text: str, *, scope: AccessScope
    ) -> list[dict]:
        """Update the text of a single chunk by index. Returns the full updated chunks list."""
        chunks = await self._load_chunks(analysis_id, chunk_index, scope=scope)

        chunks[chunk_index]["text"] = text
        chunks[chunk_index]["modified"] = True

        chunks_json = json.dumps(chunks)
        await self._analysis_repo.update_chunks(analysis_id, chunks_json, scope=scope)

        return chunks

    async def delete_chunk(
        self, analysis_id: str, chunk_index: int, *, scope: AccessScope
    ) -> list[dict]:
        """Soft-delete a chunk by index. Returns the full updated chunks list."""
        chunks = await self._load_chunks(analysis_id, chunk_index, scope=scope)

        chunks[chunk_index]["deleted"] = True

        chunks_json = json.dumps(chunks)
        await self._analysis_repo.update_chunks(analysis_id, chunks_json, scope=scope)

        return chunks

    async def _run_batched_conversion(
        self,
        analysis_id: str,
        file_path: str,
        options: ConversionOptions,
        batching: PageBatching,
        *,
        scope: AccessScope,
    ) -> ConversionResult | None:
        """Convert a document in batches using page_range, with a converter
        that merges them back (`_run_conversion` checks it is one).

        Returns None if the job was deleted mid-batch (caller should abort).
        Raises on batch failure (fail-fast: entire job fails).
        """
        merger = cast("PageBatchMerger", self._converter)
        page_ranges = _plan_batches(batching)
        num_batches = len(page_ranges)
        await self._analysis_repo.update_progress(analysis_id, 0, batching.total_pages, scope=scope)
        logger.info(
            "Batched conversion: %d pages in %d batches of %d for job %s",
            batching.total_pages,
            num_batches,
            batching.batch_size,
            analysis_id,
        )
        results: list[ConversionResult] = []
        for number, page_range in enumerate(page_ranges, start=1):
            batch_label = f"{number}/{num_batches}"
            if not await self._analysis_repo.find_by_id(analysis_id, scope=scope):
                logger.info("Job %s deleted during batch %s, aborting", analysis_id, batch_label)
                return None

            results.append(await self._convert_batch(file_path, options, page_range, batch_label))
            start, end = page_range
            await self._analysis_repo.update_progress(
                analysis_id, end, batching.total_pages, scope=scope
            )
            logger.info(
                "Batch %s done (pages %d-%d) for job %s", batch_label, start, end, analysis_id
            )

        return await merger.merge_batches(results)

    async def _convert_batch(
        self,
        file_path: str,
        options: ConversionOptions,
        page_range: tuple[int, int],
        batch_label: str,
    ) -> ConversionResult:
        """Convert one page range; a failure fails the whole job (fail-fast)."""
        start, end = page_range
        try:
            return await asyncio.wait_for(
                self._converter.convert(file_path, options, page_range=(start, end)),
                timeout=self._config.conversion_timeout,
            )
        except Exception as exc:
            raise RuntimeError(f"Batch {batch_label} (pages {start}-{end}) failed: {exc}") from exc

    def _on_task_done(self, task: asyncio.Task, *, analysis_id: str, scope: AccessScope) -> None:
        """Cleanup running tasks and handle failures."""
        self._running_tasks.pop(analysis_id, None)
        if task.cancelled():
            logger.warning("Analysis task was cancelled: %s", analysis_id)
            self._schedule_mark_failed(analysis_id, "Task was cancelled", scope=scope)
            return
        exc = task.exception()
        if exc:
            logger.error(
                "Unhandled exception in analysis task %s: %s", analysis_id, exc, exc_info=True
            )
            self._schedule_mark_failed(analysis_id, classify_error(exc), scope=scope)

    def _schedule_mark_failed(self, analysis_id: str, error: str, *, scope: AccessScope) -> None:
        """Schedule _mark_failed as a tracked background task."""
        t = asyncio.ensure_future(self._mark_failed(analysis_id, error, scope=scope))
        self._background_tasks.add(t)
        t.add_done_callback(self._background_tasks.discard)

    async def _mark_failed(self, analysis_id: str, error: str, *, scope: AccessScope) -> None:
        """Safely mark a job as failed within `scope`, handling DB errors gracefully."""
        try:
            job = await self._analysis_repo.find_by_id(analysis_id, scope=scope)
            if job:
                job.mark_failed(error)
                await self._analysis_repo.update_status(job, scope=scope)
                await self._transition_document(
                    job.document_id, DocumentLifecycleState.FAILED, scope=scope
                )
        except OSError:
            logger.exception("Database I/O error marking job %s as failed", analysis_id)
        except Exception:
            logger.exception("Unexpected error marking job %s as failed", analysis_id)

    async def _transition_document(
        self,
        document_id: str,
        target: DocumentLifecycleState,
        *,
        scope: AccessScope,
    ) -> None:
        """Drive a Document lifecycle transition (#202).

        Idempotent on the target — if the document is already in the
        requested state, no write happens. Invalid transitions are
        logged at WARNING and swallowed so a lifecycle hiccup does not
        crash an otherwise-successful pipeline run.
        """
        doc = await self._document_repo.find_by_id(document_id, scope=scope)
        if doc is None:
            return
        if doc.lifecycle_state == target:
            return
        try:
            event = doc.transition_to(target)
        except InvalidLifecycleTransitionError:
            logger.warning(
                "Skipped invalid lifecycle transition for doc %s: %s -> %s",
                document_id,
                doc.lifecycle_state.value,
                target.value,
            )
            return
        await self._document_repo.update_lifecycle(
            document_id, event.current, event.at, scope=scope
        )
        logger.info(
            "lifecycle_changed doc_id=%s from=%s to=%s",
            document_id,
            event.previous.value,
            event.current.value,
        )

    async def _run_analysis(self, run: AnalysisRun) -> None:
        """Background task: run conversion and optionally chunk.

        Acquires the concurrency semaphore to limit parallel conversions
        and prevent CPU/memory exhaustion on modest hardware.
        """
        async with self._semaphore:
            await self._run_analysis_inner(run)

    def _build_conversion_options(self, pipeline_options: dict | None) -> ConversionOptions:
        """Build ConversionOptions, applying default table_mode if not specified."""
        opts_dict = pipeline_options or {}
        if "table_mode" not in opts_dict:
            opts_dict = {**opts_dict, "table_mode": self._config.default_table_mode}
        return ConversionOptions(**opts_dict)

    def _conversion_setup(self, options: ConversionOptions) -> AnalysisSetup:
        """The setup a conversion with `options` runs with (#451): batching
        counts only when the converter batches (local mode)."""
        batch_page_size = (
            self._config.batch_page_size if isinstance(self._converter, PageBatchMerger) else 0
        )
        return AnalysisSetup(
            conversion_options=options,
            batch_page_size=max(batch_page_size, 0),
            engine_kind=EngineKind(self._config.engine_kind),
            engine_version=self._config.engine_version,
        )

    def _import_setup(self) -> AnalysisSetup:
        """The setup of an imported Docling document: nothing was converted."""
        return AnalysisSetup(
            conversion_options=ConversionOptions(),
            batch_page_size=0,
            engine_kind=EngineKind.JSON_IMPORT,
            engine_version=self._config.import_engine_version,
        )

    async def _hash_source(self, storage_path: str, *, org_id: str = "default") -> str | None:
        """The SHA-256 of the input file, hashed off the event loop; None
        without a file store or when the file cannot be read."""
        if self._file_store is None:
            return None
        try:
            return await asyncio.to_thread(
                self._file_store.compute_sha256, storage_path, org_id=org_id
            )
        except OSError:
            logger.warning("Cannot hash the source file %s", storage_path)
            return None

    async def _count_pages(self, file_path: str) -> int:
        """Page count for batching, 0 when the file is not a readable PDF.

        Through the inspector: it holds the pdfium lock shared with Docling's
        own threads, and runs off the event loop. Without one (some tests),
        batching is disabled.
        """
        if self._pdf_inspector is None:
            return 0
        try:
            return await asyncio.to_thread(self._pdf_inspector.count_pages, file_path)
        except Exception:
            logger.debug("Cannot open %s as PDF, batching disabled", file_path)
            return 0

    async def _run_conversion(
        self,
        analysis_id: str,
        file_path: str,
        options: ConversionOptions,
        *,
        scope: AccessScope,
    ) -> ConversionResult | None:
        """Run batched or single conversion. Returns None if the job was deleted mid-batch.

        Batching is only used by a converter that is a `PageBatchMerger` (local
        mode): it limits memory usage when Docling runs in-process, and reports
        progress after each batch. The converter merges the batches back into
        one document (#344). In remote mode the Serve instance manages its own
        resources.
        """
        total_pages = await self._count_pages(file_path)
        batch_size = self._config.batch_page_size
        merger = self._converter
        if batch_size > 0 and total_pages > batch_size and isinstance(merger, PageBatchMerger):
            return await self._run_batched_conversion(
                analysis_id, file_path, options, PageBatching(total_pages, batch_size), scope=scope
            )
        return await asyncio.wait_for(
            self._converter.convert(file_path, options),
            timeout=self._config.conversion_timeout,
        )

    async def _finalize_analysis(
        self,
        analysis_id: str,
        result: ConversionResult,
        chunking_options: dict | None,
        *,
        scope: AccessScope,
    ) -> None:
        """Serialize results, optionally chunk, mark job completed, update page count."""
        pages_json = json.dumps([asdict(p) for p in result.pages])
        confidence_json = (
            json.dumps(serialize_confidence(result.confidence)) if result.confidence else None
        )
        chunks_json = await self._chunk_result(analysis_id, result, chunking_options)

        # Re-read the job so we don't lose progress_current/progress_total
        # written to the DB during batched conversion.
        job = await self._analysis_repo.find_by_id(analysis_id, scope=scope)
        if not job:
            return
        job.mark_completed(
            AnalysisOutput(
                markdown=result.content_markdown,
                html=result.content_html,
                pages_json=pages_json,
                document_json=result.document_json,
                chunks_json=chunks_json,
                confidence_json=confidence_json,
            )
        )

        # Record a frozen (analysis, chunks_snapshot) pair in the
        # workspace History timeline (#267). Done BEFORE the status flip
        # to COMPLETED so the frontend polling never observes a
        # completed analysis without its version row in the DB.
        await self._record_analysis_version(job.document_id, analysis_id, scope=scope)

        await self._analysis_repo.complete_and_select(job, scope=scope)
        await self._update_document_after_analysis(job, result, chunks_json, scope=scope)
        logger.info("Analysis completed: %s (%d pages)", analysis_id, result.page_count)

    async def _update_document_after_analysis(
        self,
        job: AnalysisJob,
        result: ConversionResult,
        chunks_json: str | None,
        *,
        scope: AccessScope,
    ) -> None:
        """Bring the document in line with its completed analysis: page count,
        lifecycle state and graph tree."""
        if result.page_count:
            await self._document_repo.update_page_count(
                job.document_id, result.page_count, scope=scope
            )

        # Running an analysis does not create canonical chunks (#266): they
        # are produced explicitly by `POST /api/documents/{id}/rechunk`.

        # Drive the document lifecycle (#202): chunks present → Chunked,
        # otherwise → Parsed.
        target_state = (
            DocumentLifecycleState.CHUNKED
            if chunks_json is not None
            else DocumentLifecycleState.PARSED
        )
        await self._transition_document(job.document_id, target_state, scope=scope)

        await self._write_tree_to_graph(job, result.document_json, scope=scope)

    async def _chunk_result(
        self,
        analysis_id: str,
        result: ConversionResult,
        chunking_options: dict | None,
    ) -> str | None:
        """The result's chunks as `chunks_json`, None when chunking was not asked for
        or cannot run."""
        if not (chunking_options and self._chunker and result.document_json):
            return None
        chunk_opts = ChunkingOptions(**chunking_options)
        chunks = await self._chunker.chunk(result.document_json, chunk_opts)
        chunks_json = dump_chunk_results(chunks)
        logger.info("Chunking produced %d chunks for job %s", len(chunks), analysis_id)
        return chunks_json

    async def _record_analysis_version(
        self, document_id: str, analysis_id: str, *, scope: AccessScope
    ) -> None:
        """Snapshot the LIVE chunks with the new analysis in History (#267).

        Snapshots the chunks at this moment so user edits since the previous
        version are preserved alongside the new analysis pointer.
        """
        if self._version_recorder is None:
            return
        try:
            await self._version_recorder.record_on_analysis(document_id, analysis_id, scope=scope)
        except Exception:
            # Versioning is a best-effort side hook — never fail the
            # analysis itself if the snapshot write hits a snag.
            logger.exception(
                "Version snapshot failed for doc %s after analysis %s",
                document_id,
                analysis_id,
            )

    async def _write_tree_to_graph(
        self, job: AnalysisJob, document_json: str | None, *, scope: AccessScope
    ) -> None:
        """Mirror the DoclingDocument tree into the graph store if configured.

        Silent no-op when no `GraphWriter` is wired in. Logs but does not
        fail the analysis when the write fails, unless `config.neo4j_required`
        is set (the flag keeps its historical name for env-var compatibility).
        """
        if self._graph_writer is None or not document_json:
            return
        if job.org_id != scope.org_id:
            logger.warning(
                "Skipped GraphWriter write for doc %s due to org mismatch (%s != %s)",
                job.document_id,
                job.org_id,
                scope.org_id,
            )
            return
        try:
            await self._graph_writer.write_document_tree(
                doc_id=job.document_id,
                filename=job.document_filename or job.document_id,
                document_json=document_json,
                org_id=scope.org_id,
            )
        except Exception:
            logger.exception(
                "GraphWriter TreeWrite failed for doc %s (org=%s)", job.document_id, scope.org_id
            )
            if self._config.neo4j_required:
                raise

    async def _run_analysis_inner(self, run: AnalysisRun) -> None:
        """Inner analysis logic — called under the concurrency semaphore."""
        analysis_id = run.analysis_id
        scope = run.scope
        try:
            job = await self._analysis_repo.find_by_id(analysis_id, scope=scope)
            if not job:
                logger.error("Analysis job %s not found", analysis_id)
                return

            job.mark_running()
            options = self._build_conversion_options(run.pipeline_options)
            job.record_setup(
                self._conversion_setup(options),
                await self._hash_source(run.file_path, org_id=scope.org_id),
            )
            await self._analysis_repo.update_status(job, scope=scope)
            logger.info("Analysis started: %s (file: %s)", analysis_id, run.filename)

            result = await self._run_conversion(analysis_id, run.file_path, options, scope=scope)
            if result is None:
                return  # job was deleted mid-batch

            await self._finalize_analysis(analysis_id, result, run.chunking_options, scope=scope)

        except TimeoutError:
            logger.error(
                "Analysis timed out after %ds: %s", self._config.conversion_timeout, analysis_id
            )
            await self._mark_failed(
                analysis_id,
                f"Conversion timed out after {self._config.conversion_timeout}s",
                scope=scope,
            )

        except Exception as e:
            logger.exception("Analysis failed: %s", analysis_id)
            await self._mark_failed(analysis_id, classify_error(e), scope=scope)
