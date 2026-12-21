"""Application service for the durable analysis editor."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.analysis_editing import (
    AnalysisEditConflictError,
    AnalysisEditError,
    AnalysisEditNotFoundError,
    AnalysisEditUnavailableError,
    CommandActivation,
    EditCommand,
    EditedAnalysisCache,
    EditHistoryEntry,
    EditorSnapshot,
    EditStream,
    ExpectedHeadRevision,
    ProjectedAnalysis,
    StoredEditCommand,
    check_expected_head,
    check_expected_sequence,
    get_head_edit_id,
    get_last_sequence,
    hash_command_stream,
    hash_result,
    resolve_active_edit_commands,
)
from domain.models import AnalysisJob, AnalysisStatus

if TYPE_CHECKING:
    from domain.ports import (
        AnalysisDocumentEngine,
        AnalysisEditRepository,
        AnalysisRepository,
        AnalysisResultListener,
        ChunkRepository,
        CurrentAnalysisReader,
        DocumentAnalysisStateRepository,
        DocumentRepository,
        GraphWriter,
    )


# 2: the editor model carries the grid of each table (#461).
ENGINE_VERSION = "analysis-editor-2"
logger = logging.getLogger(__name__)


class AnalysisEditService:
    """Coordinates replay, projection, and transactional materialization."""

    def __init__(
        self,
        *,
        analysis_repo: AnalysisRepository,
        document_repo: DocumentRepository,
        analysis_state_repo: DocumentAnalysisStateRepository,
        current_analysis: CurrentAnalysisReader,
        edit_repo: AnalysisEditRepository,
        engine: AnalysisDocumentEngine,
        graph_writer: GraphWriter | None = None,
        chunk_repo: ChunkRepository | None = None,
    ) -> None:
        self._analyses = analysis_repo
        self._documents = document_repo
        self._states = analysis_state_repo
        self._current = current_analysis
        self._edits = edit_repo
        self._engine = engine
        self._graph_writer = graph_writer
        self._chunks = chunk_repo
        self._unedited_projection: tuple[str, str, ProjectedAnalysis] | None = None
        self._result_listener: AnalysisResultListener | None = None

    def set_result_listener(self, listener: AnalysisResultListener) -> None:
        """Who to tell when a saved edit changes an analysis result."""
        self._result_listener = listener

    async def load_editor(self, document_id: str, analysis_id: str | None = None) -> EditorSnapshot:
        document = await self._require_document(document_id)
        base = await self._load_base_analysis(document, analysis_id)
        stream = await self._edits.find_stream(base.id)
        stored = await self._edits.list_commands(base.id) if stream else []
        sequence = get_last_sequence(stored)
        head_edit_id = get_head_edit_id(stored)
        if not stored:
            base_hash = hash_result(base.document_json)
            cached = self._unedited_projection
            if cached is not None and cached[0] == base.id and cached[1] == base_hash:
                return await self._build_snapshot(
                    document, base, cached[2], sequence, head_edit_id=head_edit_id
                )
        cache = await self._edits.find_cache(base.id) if stream else None
        projection = None
        if _is_cache_current(stream, cache, base.id, stored, sequence):
            projection = await self._project_cache(base, cache)
        if projection is None:
            projection = await self._replay(base, stored)
        if not stored:
            self._unedited_projection = (base.id, base_hash, projection)
        return await self._build_snapshot(
            document, base, projection, sequence, head_edit_id=head_edit_id
        )

    async def read_applied_sequence(self, analysis_id: str) -> int:
        """The sequence `load_editor` reports for this analysis, without
        loading or projecting it: enough to tell whether a reader of the
        edited document already holds this one."""
        return await self._edits.find_last_sequence(analysis_id)

    async def load_current_edited(self, document_id: str) -> EditorSnapshot:
        """The current analysis with its saved edits, as document features read it.

        `CurrentAnalysisReader.load_current_original` reads the same analysis
        without its edits."""
        await self._require_document(document_id)
        analysis_id = await self._current.find_current_analysis_id(document_id)
        if analysis_id is None:
            raise AnalysisEditNotFoundError("This document has no active analysis")
        return await self.load_editor(document_id, analysis_id)

    async def list_history(self, document_id: str, analysis_id: str | None = None) -> list:
        """Return the durable command stream for one base analysis."""
        document = await self._require_document(document_id)
        base = await self._load_base_analysis(document, analysis_id)
        stream = await self._edits.find_stream(base.id)
        return await self._edits.list_commands(base.id) if stream else []

    async def list_history_entries(
        self, document_id: str, analysis_id: str | None = None
    ) -> list[EditHistoryEntry]:
        """The command stream with each entry's state, as the history shows it."""
        records = await self.list_history(document_id, analysis_id)
        _, states = resolve_active_edit_commands(records)
        return [EditHistoryEntry(record, states.get(record.sequence)) for record in records]

    async def preview(
        self,
        document_id: str,
        pending_commands: list[EditCommand],
        analysis_id: str | None = None,
    ) -> EditorSnapshot:
        document = await self._require_document(document_id)
        base = await self._load_base_analysis(document, analysis_id)
        stream = await self._edits.find_stream(base.id)
        stored = await self._edits.list_commands(base.id) if stream else []
        commands, _ = resolve_active_edit_commands(stored, pending_commands)
        cache = await self._find_cache_for(base.id, stream, stored, pending_commands)
        projection = await self._project_edits(
            base, stream, cache, stored, pending_commands, commands, operation="preview"
        )
        sequence = get_last_sequence(stored) + len(pending_commands)
        return await self._build_snapshot(
            document, base, projection, sequence, head_edit_id=get_head_edit_id(stored)
        )

    async def save(
        self,
        document_id: str,
        pending_commands: list[EditCommand],
        expected_sequence: int | None = None,
        analysis_id: str | None = None,
        *,
        expected_head: ExpectedHeadRevision | None = None,
    ) -> EditorSnapshot:
        if not pending_commands:
            snapshot = await self.load_editor(document_id, analysis_id)
            check_expected_head(
                expected_head,
                snapshot.head_edit_id,
                expected_sequence=expected_sequence,
                actual_sequence=snapshot.applied_through_sequence,
            )
            return snapshot
        document = await self._require_document(document_id)
        base = await self._load_base_analysis(document, analysis_id)
        if not base.document_json:
            raise AnalysisEditUnavailableError("This analysis has no canonical Docling document")
        stream = await self._ensure_stream(base)

        stored = await self._edits.list_commands(base.id)
        actual_sequence = get_last_sequence(stored)
        actual_head_edit_id = get_head_edit_id(stored)
        check_expected_head(
            expected_head,
            actual_head_edit_id,
            expected_sequence=expected_sequence,
            actual_sequence=actual_sequence,
        )
        if expected_sequence is not None:
            check_expected_sequence(expected_sequence, actual_sequence)
        all_commands, states = resolve_active_edit_commands(stored, pending_commands)
        working_copy = await self._find_cache_for(base.id, stream, stored, pending_commands)
        projection = await self._project_edits(
            base, stream, working_copy, stored, pending_commands, all_commands, operation="save"
        )
        sequence = actual_sequence + len(pending_commands)
        cache = _build_cache(
            base.id, projection, sequence, hash_command_stream(stored, pending_commands)
        )
        # The graph mirrors the current analysis only.
        activate = await self._current.find_current_analysis_id(document_id) == base.id
        saved_records = await self._edits.save_commands_and_cache(
            stream=replace(stream, engine_version=ENGINE_VERSION),
            commands=pending_commands,
            expected_sequence=actual_sequence,
            cache=cache,
            expected_head=expected_head,
        )
        if activate:
            await self._refresh_graph(document_id, document.filename, projection.document_json)
        await self._notify_result_saved(base.id, projection.pages_json)
        head_edit_id = (
            saved_records[-1].id
            if isinstance(saved_records, list) and saved_records
            else actual_head_edit_id
        )
        snapshot = await self._build_snapshot(
            document, base, projection, sequence, head_edit_id=head_edit_id
        )
        # The history after this save is the stream read before it and the
        # records it appended: the caller needs no second read.
        if isinstance(saved_records, list) and len(saved_records) == len(pending_commands):
            records = [*stored, *saved_records]
            snapshot = replace(
                snapshot,
                history=tuple(
                    EditHistoryEntry(record, states.get(record.sequence)) for record in records
                ),
            )
        return snapshot

    async def set_command_active(
        self,
        document_id: str,
        activation: CommandActivation,
        expected_sequence: int,
        analysis_id: str | None = None,
        *,
        expected_head: ExpectedHeadRevision | None = None,
    ) -> EditorSnapshot:
        target_sequence = activation.target_sequence
        stored = await self.list_history(document_id, analysis_id)
        actual_sequence = get_last_sequence(stored)
        check_expected_head(
            expected_head,
            get_head_edit_id(stored),
            expected_sequence=expected_sequence,
            actual_sequence=actual_sequence,
        )
        check_expected_sequence(expected_sequence, actual_sequence)
        _, states = resolve_active_edit_commands(stored)
        if target_sequence not in states:
            raise AnalysisEditError(f"Saved edit #{target_sequence} does not exist")
        if states[target_sequence] == activation.active:
            raise AnalysisEditError(f"Saved edit #{target_sequence} is already in that state")
        action = "reapply" if activation.active else "revert"
        try:
            return await self.save(
                document_id,
                [activation.to_command()],
                expected_sequence,
                analysis_id,
                expected_head=expected_head,
            )
        except AnalysisEditConflictError:
            raise
        except AnalysisEditError as exc:
            raise AnalysisEditError(
                f"Cannot {action} edit #{target_sequence}; a remaining edit cannot be replayed: {exc}"
            ) from exc

    async def _ensure_stream(self, base) -> EditStream:
        """The base analysis's edit stream, created on its first save.

        Refuses a stream whose recorded base no longer hashes like the base.
        """
        base_hash = hash_result(base.document_json)
        stream = await self._edits.find_stream(base.id)
        if stream is None:
            stream = EditStream(
                analysis_id=base.id,
                base_document_hash=base_hash,
                engine_version=ENGINE_VERSION,
                created_at=datetime.now(UTC),
            )
            await self._edits.create_stream(stream)
            # Another writer may have created this stream first.
            stream = await self._edits.find_stream(base.id)
            if stream is None:
                raise AnalysisEditConflictError("The editor stream could not be created")
        if stream.base_document_hash != base_hash:
            raise AnalysisEditConflictError("The immutable base analysis changed")
        return stream

    async def _refresh_graph(self, document_id: str, filename: str, document_json: str) -> None:
        """Mirror the saved projection into the graph store, when one is wired."""
        if self._graph_writer is None:
            return
        try:
            await self._graph_writer.write_document_tree(
                doc_id=document_id,
                filename=filename,
                document_json=document_json,
            )
        except Exception:
            # SQLite is authoritative; graph storage is a rebuildable
            # projection and must not make a saved user edit disappear.
            logger.exception("Graph refresh failed after analysis edit for %s", document_id)

    async def _notify_result_saved(self, analysis_id: str, pages_json: str) -> None:
        if self._result_listener is None:
            return
        try:
            await self._result_listener.on_result_saved(analysis_id, pages_json)
        except Exception:
            # The saved edit stands; the listener catches up on its next read.
            logger.exception("Result listener failed after analysis edit for %s", analysis_id)

    async def _require_document(self, document_id: str):
        document = await self._documents.find_by_id(document_id)
        if document is None:
            raise AnalysisEditNotFoundError(f"Document not found: {document_id}")
        return document

    async def _load_base_analysis(self, document, analysis_id: str | None = None):
        if analysis_id is not None:
            base = await self._analyses.find_by_id(analysis_id)
            if base is None or base.document_id != document.id:
                raise AnalysisEditNotFoundError(f"Analysis not found: {analysis_id}")
        else:
            analysis_id = await self._current.find_current_analysis_id(document.id)
            if analysis_id is None:
                raise AnalysisEditNotFoundError("This document has no active analysis")
            base = await self._analyses.find_by_id(analysis_id)
        if base is None:
            raise AnalysisEditNotFoundError(f"Analysis not found: {analysis_id}")
        if not base.has_docling_document():
            raise AnalysisEditUnavailableError(
                "This analysis has no canonical Docling document. Re-run the analysis to enable "
                "the editor and document tree."
            )
        return base

    async def _project_cache(self, base, cache: EditedAnalysisCache) -> ProjectedAnalysis | None:
        """Project the stored working copy, or None when it cannot be read (#395).

        The cache is a rebuildable projection of the command stream: a corrupt
        one must not fail the request, the caller replays the stream instead.
        A working copy whose editor model carries its outline is read back as
        stored, without parsing its document; its result hash vouches for it.
        """
        try:
            return await asyncio.to_thread(_read_working_copy, self._engine, base.id, cache)
        except Exception:
            logger.warning(
                "Ignoring corrupt edited cache; replaying the edit stream",
                extra={
                    "editor_operation": "load",
                    "document_id": base.document_id,
                    "base_analysis_id": base.id,
                },
                exc_info=True,
            )
            return None

    async def _find_cache_for(
        self,
        base_id: str,
        stream: EditStream | None,
        stored: list[StoredEditCommand],
        pending: list[EditCommand],
    ) -> EditedAnalysisCache | None:
        """The working copy `pending` may be applied on, read only when it can be.

        A `setCommandActive` changes an earlier command, so the stream is then
        replayed from the base whatever the working copy.
        """
        if stream is None or not stored or not _are_forward_commands(pending):
            return None
        return await self._edits.find_cache(base_id)

    async def _project_edits(
        self,
        base,
        stream: EditStream | None,
        cache: EditedAnalysisCache | None,
        stored: list[StoredEditCommand],
        pending: list[EditCommand],
        commands: list[EditCommand],
        *,
        operation: str,
    ) -> ProjectedAnalysis:
        """Project the stream with `pending` after it: on the working copy when
        it is current, else by replaying `commands` (all the active ones) on
        the base."""
        if (
            cache is not None
            and _are_forward_commands(pending)
            and _is_cache_current(stream, cache, base.id, stored, get_last_sequence(stored))
        ):
            projection = await self._apply_on_cache(base, cache, pending, operation=operation)
            if projection is not None:
                return projection
        return await self._project(base, commands, operation=operation)

    async def _apply_on_cache(
        self,
        base,
        cache: EditedAnalysisCache,
        pending: list[EditCommand],
        *,
        operation: str,
    ) -> ProjectedAnalysis | None:
        """`pending` applied on the working copy, or None to replay the stream.

        Any failure falls back to the replay, which is the reference: a
        command it refuses is refused with its error, and a working copy
        that cannot be read costs one replay, not the request.
        """
        try:
            return await asyncio.to_thread(
                _apply_on_working_copy, self._engine, base.id, cache, pending
            )
        except Exception:
            logger.warning(
                "Edits could not be applied on the edited cache; replaying the edit stream",
                extra={
                    "editor_operation": operation,
                    "document_id": base.document_id,
                    "base_analysis_id": base.id,
                    "command_count": len(pending),
                    "command_types": [command.command_type for command in pending],
                },
            )
            return None

    async def _replay(self, base, stored) -> ProjectedAnalysis:
        commands, _ = resolve_active_edit_commands(stored)
        return await self._project(base, commands, operation="replay")

    async def _project(
        self, base, commands: list[EditCommand], *, operation: str
    ) -> ProjectedAnalysis:
        """Replay and project in a worker thread: the engine is CPU-bound (#394)."""
        try:
            return await asyncio.to_thread(
                self._engine.project,
                base.document_json,
                base_analysis_id=base.id,
                commands=commands,
            )
        except Exception:
            logger.exception(
                "Analysis editor projection failed",
                extra={
                    "editor_operation": operation,
                    "document_id": base.document_id,
                    "base_analysis_id": base.id,
                    "command_count": len(commands),
                    "command_types": [command.command_type for command in commands],
                },
            )
            raise

    async def _build_snapshot(
        self,
        document,
        base,
        projection,
        sequence: int,
        *,
        head_edit_id: str | None = None,
    ) -> EditorSnapshot:
        job = AnalysisJob(
            # One working result per base analysis: the id must not collide
            # between two analyses of the same document (#395).
            id=f"working:{document.id}:{base.id}",
            document_id=document.id,
            status=AnalysisStatus.COMPLETED,
            content_markdown=projection.content_markdown,
            content_html=projection.content_html,
            pages_json=projection.pages_json,
            document_json=projection.document_json,
            # The scores are those of the conversion: edits do not change them,
            # and an edited block simply no longer matches its block score.
            confidence_json=base.confidence_json,
            document_filename=document.filename,
            completed_at=datetime.now(UTC),
            created_at=base.created_at,
        )
        stale = await self._has_stale_chunks(document.id, base.id, projection.document_json)
        return EditorSnapshot(job, projection, sequence, stale, base.id, head_edit_id=head_edit_id)

    async def _has_stale_chunks(self, document_id: str, base_id: str, document_json: str) -> bool:
        """Whether the live chunks may not match this analysis result (the rule
        is `DocumentAnalysisState.are_chunks_stale`)."""
        state = await self._states.find_state(document_id)
        if state is not None and state.chunk_source is not None:
            # Hashing the whole result only pays when there is a hash to compare.
            return state.are_chunks_stale(base_id, hash_result(document_json), has_chunks=True)
        # No recorded source: only whether there are chunks at all matters.
        return self._chunks is not None and await self._chunks.count_for_document(document_id) > 0


def _is_cache_current(
    stream: EditStream | None,
    cache: EditedAnalysisCache | None,
    base_id: str,
    stored: list[StoredEditCommand],
    sequence: int,
) -> bool:
    """Whether `cache` is the projection of the whole stored stream."""
    return (
        stream is not None
        and cache is not None
        # A working copy projected by another engine version is not
        # trusted: the stream is replayed by this one, until a save
        # writes a new working copy.
        and stream.engine_version == ENGINE_VERSION
        and cache.analysis_id == base_id
        and cache.applied_through_sequence == sequence
        and cache.command_stream_hash == hash_command_stream(stored, [])
    )


def _are_forward_commands(commands: list[EditCommand]) -> bool:
    """Whether `commands` only add edits: none reverts or reapplies an earlier one."""
    return all(command.command_type != "setCommandActive" for command in commands)


def _check_result_hash(cache: EditedAnalysisCache) -> None:
    if hash_result(cache.document_json) != cache.result_hash:
        raise AnalysisEditError("The edited cache does not match its result hash")


def _read_working_copy(
    engine: AnalysisDocumentEngine, base_id: str, cache: EditedAnalysisCache
) -> ProjectedAnalysis:
    """The projection `cache` stores (CPU-bound: run in a worker thread)."""
    _check_result_hash(cache)
    return engine.project_serialized(
        cache.document_json,
        base_analysis_id=base_id,
        editor_model_json=cache.editor_model_json,
        content_markdown=cache.content_markdown,
        content_html=cache.content_html,
        pages_json=cache.pages_json,
    )


def _apply_on_working_copy(
    engine: AnalysisDocumentEngine,
    base_id: str,
    cache: EditedAnalysisCache,
    commands: list[EditCommand],
) -> ProjectedAnalysis:
    """`commands` applied on `cache` (CPU-bound: run in a worker thread)."""
    _check_result_hash(cache)
    return engine.apply_on_cached(
        cache.document_json,
        base_analysis_id=base_id,
        editor_model_json=cache.editor_model_json,
        commands=commands,
    )


def _build_cache(
    analysis_id: str, projection: ProjectedAnalysis, sequence: int, stream_hash: str
) -> EditedAnalysisCache:
    """The working copy of `projection`, applied through `sequence` of the stream."""
    return EditedAnalysisCache(
        analysis_id=analysis_id,
        applied_through_sequence=sequence,
        document_json=projection.document_json,
        content_markdown=projection.content_markdown,
        content_html=projection.content_html,
        pages_json=projection.pages_json,
        editor_model_json=projection.editor_model_json,
        command_stream_hash=stream_hash,
        result_hash=hash_result(projection.document_json),
        updated_at=datetime.now(UTC),
    )
