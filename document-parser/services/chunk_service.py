"""Chunk service — canonical chunk lifecycle for a document (#256).

Sits between the API layer and the chunk repository. Owns the invariants
of the canonical chunkset:

- ordering by `sequence` (dense ascending, gaps allowed after split)
- soft-delete (removed chunks remain available for history inspection)

Re-uses `DocumentChunker` for rechunk (same port that
`AnalysisService.rechunk` uses), so chunking strategy logic is not
duplicated. Pushes to stores and the document tree have their own services
(`ChunkPushService`, `DocumentTreeService`).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from domain import chunk_editing
from domain.analysis_editing import AnalysisEditUnavailableError, EditorSnapshot, hash_result
from domain.authorization import AccessScope
from domain.chunk_editing import ChunkEditingError, ChunkMergeGapError
from domain.exceptions import AnalysisNotSelectableError
from domain.models import Chunk, ChunkReplacement, DocumentChunkSource, get_utc_now
from domain.value_objects import ChunkingOptions, ChunkResult
from services.chunk_errors import (
    ChunkConflictError,
    ChunkNotFoundError,
    ChunkServiceError,
    ChunkValidationError,
    require_document,
)

if TYPE_CHECKING:
    from domain.ports import (
        ChunkRepository,
        CurrentAnalysisResultReader,
        DocumentChunker,
        DocumentRepository,
    )

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class ChunkService:
    """Orchestrates canonical chunk operations for a document."""

    def __init__(
        self,
        chunk_repo: ChunkRepository,
        document_repo: DocumentRepository,
        current_result_service: CurrentAnalysisResultReader,
        chunker: DocumentChunker | None = None,
    ) -> None:
        self._chunks = chunk_repo
        self._documents = document_repo
        self._chunker = chunker
        self._current_result_service = current_result_service
        # Document-version recorder (#267), wired at boot to `VersionService`
        # so each `+ Generate chunks` call appends a frozen pair to History.
        self._version_recorder = None

    def set_version_recorder(self, version_service) -> None:
        """Inject the document-version recorder (#267): an object with a coroutine
        `record_on_rechunk(document_id, analysis_id, result_hash)`."""
        self._version_recorder = version_service

    # -- read

    async def list_chunks(self, document_id: str) -> list[Chunk]:
        await self._require_doc(document_id)
        return await self._chunks.find_for_document(document_id)

    # -- mutations

    async def add_chunk(self, document_id: str, *, text: str, after_id: str | None = None) -> Chunk:
        await self._require_doc(document_id)
        existing = await self._chunks.find_for_document(document_id)
        sequence = self._compute_sequence_after(existing, after_id)
        await self._shift_sequences(document_id, from_sequence=sequence)

        new_chunk = Chunk(
            document_id=document_id,
            sequence=sequence,
            text=text,
            created_at=get_utc_now(),
            updated_at=get_utc_now(),
        )
        await self._chunks.insert(new_chunk)
        logger.info(
            "chunk.add docId=%s chunkId=%s sequence=%d", document_id, new_chunk.id, sequence
        )
        return new_chunk

    async def update_chunk(
        self,
        document_id: str,
        chunk_id: str,
        *,
        text: str | None = None,
        headings: list[str] | None = None,
    ) -> Chunk:
        chunk = await self._require_chunk(document_id, chunk_id)
        if text is not None:
            chunk.text = text
        if headings is not None:
            chunk.headings = list(headings)
        chunk.updated_at = get_utc_now()
        await self._chunks.update(chunk)
        logger.info("chunk.update docId=%s chunkId=%s", document_id, chunk.id)
        return chunk

    async def delete_chunk(self, document_id: str, chunk_id: str) -> None:
        chunk = await self._require_chunk(document_id, chunk_id)
        deleted = await self._chunks.soft_delete(chunk_id, at=get_utc_now())
        if not deleted:
            raise ChunkNotFoundError(f"Chunk not found: {chunk_id}")
        logger.info("chunk.delete docId=%s chunkId=%s", document_id, chunk.id)

    async def split_chunk(self, document_id: str, chunk_id: str, cursor_offset: int) -> list[Chunk]:
        source = await self._require_chunk(document_id, chunk_id)
        try:
            head, tail = chunk_editing.split(
                source, at_offset=cursor_offset, document_id=document_id
            )
        except ChunkEditingError as exc:
            raise ChunkValidationError(str(exc)) from exc

        # Push subsequent sequences by 1 to make room for `tail`.
        await self._shift_sequences(document_id, from_sequence=source.sequence + 1)
        await self._chunks.soft_delete(source.id, at=get_utc_now())
        await self._chunks.insert_many([head, tail])

        logger.info(
            "chunk.split docId=%s sourceId=%s newIds=[%s,%s]",
            document_id,
            source.id,
            head.id,
            tail.id,
        )
        return [head, tail]

    async def merge_chunks(self, document_id: str, ids: list[str]) -> Chunk:
        try:
            chunk_editing.check_merge_count(ids)
        except ChunkEditingError as exc:
            raise ChunkValidationError(str(exc)) from exc
        existing = await self._chunks.find_for_document(document_id)
        by_id = {c.id: c for c in existing}
        targets = [by_id.get(i) for i in ids]
        if any(t is None for t in targets):
            missing = [i for i, t in zip(ids, targets, strict=True) if t is None]
            raise ChunkNotFoundError(f"Chunks not found: {missing}")

        try:
            ordered, merged = chunk_editing.merge(targets, document_id=document_id)
        except ChunkMergeGapError as exc:
            raise ChunkConflictError(str(exc)) from exc
        except ChunkEditingError as exc:
            raise ChunkValidationError(str(exc)) from exc

        await self._chunks.soft_delete_many([c.id for c in ordered], at=get_utc_now())
        await self._chunks.insert(merged)

        logger.info(
            "chunk.merge docId=%s sourceIds=%s newId=%s",
            document_id,
            [c.id for c in ordered],
            merged.id,
        )
        return merged

    async def rechunk_document(self, document_id: str, options: dict | None = None) -> list[Chunk]:
        """Re-run the chunker on the current analysis result and replace the chunkset.

        The current analysis is read with its saved edits. The new chunks and
        the record of their source are written in one transaction (02-2.4.3);
        an existing selection is kept (`ChunkRepository.replace_keeping_selection`). The History
        version that follows is a separate, best-effort write: when it fails
        the chunks stand without a matching History entry, as before.
        """
        await self._require_doc(document_id)
        if not self._chunker:
            raise ChunkServiceError("Chunker not configured", http_status=503)

        current = await self._load_chunkable_result(document_id)
        job = current.job
        chunk_opts = ChunkingOptions(**options) if options else ChunkingOptions()
        new_results = await self._chunker.chunk(job.document_json, chunk_opts)
        new_chunks = _build_chunks(document_id, new_results)

        chunk_source = DocumentChunkSource(
            document_id, current.base_analysis_id, hash_result(job.document_json)
        )
        old_count = await self._replace_chunks(new_chunks, chunk_source)
        logger.info(
            "chunk.rechunk docId=%s oldCount=%d newCount=%d",
            document_id,
            old_count,
            len(new_chunks),
        )
        await self._record_rechunk_version(chunk_source)
        return new_chunks

    async def _load_chunkable_result(self, document_id: str) -> EditorSnapshot:
        """The current edited analysis result, refused (409) when it has no document."""
        try:
            current = await self._current_result_service.load_current_edited(
                document_id, scope=AccessScope.system_default()
            )
        except AnalysisEditUnavailableError as exc:
            raise ChunkServiceError(str(exc), http_status=409) from exc
        if not current.job.document_json:
            raise ChunkServiceError(
                "No completed analysis with document_json available for rechunk",
                http_status=409,
            )
        return current

    async def _replace_chunks(self, chunks: list[Chunk], chunk_source: DocumentChunkSource) -> int:
        """Swap the live chunkset and record its source in one write; returns the old count."""
        replacement = ChunkReplacement(
            chunk_source.document_id, chunks, get_utc_now(), chunk_source, chunk_source.analysis_id
        )
        try:
            return await self._chunks.replace_keeping_selection(replacement)
        except AnalysisNotSelectableError as exc:
            raise ChunkConflictError(
                "The analysis being chunked is no longer available; reload and try again"
            ) from exc

    async def _record_rechunk_version(self, chunk_source: DocumentChunkSource) -> None:
        # Record a frozen (analysis, chunks_snapshot) pair in the
        # workspace History timeline (#267). Snapshots the chunks we
        # just wrote, paired with the analysis they came from.
        if self._version_recorder is None:
            return
        try:
            await self._version_recorder.record_on_rechunk(
                chunk_source.document_id,
                chunk_source.analysis_id,
                chunk_source.result_hash,
                scope=AccessScope.system_default(),
            )
        except Exception:
            # Best-effort hook — never fail the rechunk if the
            # version snapshot write hits a snag.
            logger.exception(
                "Version snapshot failed for doc %s after rechunk",
                chunk_source.document_id,
            )

    # -- guards

    async def _require_doc(self, document_id: str) -> None:
        await require_document(self._documents, document_id)

    async def _require_chunk(self, document_id: str, chunk_id: str) -> Chunk:
        chunk = await self._chunks.find_by_id(chunk_id)
        if not chunk or chunk.document_id != document_id or chunk.deleted_at is not None:
            raise ChunkNotFoundError(f"Chunk not found: {chunk_id}")
        return chunk

    # -- sequence helpers

    @staticmethod
    def _compute_sequence_after(existing: list[Chunk], after_id: str | None) -> int:
        if after_id is None:
            return (max((c.sequence for c in existing), default=-1)) + 1
        anchor = next((c for c in existing if c.id == after_id), None)
        if anchor is None:
            raise ChunkNotFoundError(f"Anchor chunk not found: {after_id}")
        return anchor.sequence + 1

    async def _shift_sequences(self, document_id: str, *, from_sequence: int) -> None:
        """Push live chunks at >= from_sequence one slot up to make room, in one UPDATE."""
        await self._chunks.shift_sequences(
            document_id, from_sequence=from_sequence, at=get_utc_now()
        )


def _build_chunks(document_id: str, results: list[ChunkResult]) -> list[Chunk]:
    """Number the chunker's results into fresh chunks for the document."""
    return [
        Chunk(
            document_id=document_id,
            sequence=seq,
            text=r.text,
            headings=list(r.headings),
            source_page=r.source_page,
            bboxes=list(r.bboxes),
            doc_items=list(r.doc_items),
            token_count=r.token_count or None,
        )
        for seq, r in enumerate(results)
    ]
