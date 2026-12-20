"""Document-version service (#267).

Records frozen analysis selection and chunk snapshots at the two explicit
version-creating triggers — a `+ New analysis` run completes, or a
`+ Generate chunks` (rechunk) invocation finishes. Manual chunk edits
between snapshots are NOT recorded as versions; they mutate the live
chunkset and only land in History when the next explicit trigger fires.

`restore(document_id, version_id)` writes the version's chunks_snapshot
back into the live `chunks` table and updates the document's analysis state
(current analysis and chunk source), in one transaction.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from domain.chunk_serialization import dump_version_chunks, version_chunk_to_chunk
from domain.exceptions import AnalysisNotSelectableError
from domain.models import (
    Chunk,
    ChunkReplacement,
    DocumentVersion,
    DocumentVersionKind,
    generate_compact_id,
    get_utc_now,
    resolve_selection_after_restore,
)
from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.authorization import AccessScope
    from domain.ports import (
        AnalysisRepository,
        ChunkRepository,
        CurrentAnalysisReader,
        DocumentAnalysisStateRepository,
        DocumentRepository,
        DocumentVersionRepository,
    )

logger = logging.getLogger(__name__)


class VersionServiceError(ServiceError):
    http_status: int = 400


class VersionNotFoundError(VersionServiceError):
    http_status = 404


def _build_version_analysis_gone_error() -> VersionServiceError:
    return VersionServiceError("Version analysis is no longer available", http_status=409)


class VersionService:
    """Records and restores analysis selections with chunk snapshots."""

    def __init__(
        self,
        version_repo: DocumentVersionRepository,
        chunk_repo: ChunkRepository,
        document_repo: DocumentRepository,
        analysis_repo: AnalysisRepository,
        analysis_state_repo: DocumentAnalysisStateRepository,
        current_analysis: CurrentAnalysisReader,
    ):
        self._versions = version_repo
        self._current = current_analysis
        self._chunks = chunk_repo
        self._documents = document_repo
        self._analyses = analysis_repo
        self._states = analysis_state_repo

    async def list_for_document(
        self, document_id: str, *, scope: AccessScope
    ) -> list[DocumentVersion]:
        await self._require_doc(document_id, scope=scope)
        return await self._versions.find_for_document(document_id, scope=scope)

    async def record_on_analysis(
        self,
        document_id: str,
        analysis_id: str,
        *,
        scope: AccessScope,
    ) -> DocumentVersion:
        """Called by `AnalysisService` after a successful analysis run.

        The new version pairs the freshly-completed analysis with a
        snapshot of the LIVE chunks at this moment (preserves any user
        edits since the previous snapshot). When no chunks exist yet
        (first analysis of a doc), the snapshot is the literal empty
        JSON array.
        """
        chunks = await self._chunks.find_for_document(document_id)
        state = await self._states.find_state(document_id, scope=scope)
        source = state.chunk_source if state else None
        version = DocumentVersion(
            id=generate_compact_id(),
            document_id=document_id,
            kind=DocumentVersionKind.ANALYSIS,
            analysis_id=analysis_id,
            chunks_source_analysis_id=source.analysis_id if source else None,
            chunks_source_result_hash=source.result_hash if source else None,
            chunks_snapshot=dump_version_chunks(chunks),
            summary="Analysis run",
            created_at=get_utc_now(),
        )
        await self._versions.insert(version, scope=scope)
        return version

    async def record_on_rechunk(
        self,
        document_id: str,
        analysis_id: str,
        source_result_hash: str,
        *,
        scope: AccessScope,
    ) -> DocumentVersion:
        """Called by `ChunkService.rechunk_document` after the live
        chunkset has been replaced. Snapshots the new chunks; the
        analysis pointer is the one rechunk just consumed."""
        chunks = await self._chunks.find_for_document(document_id)
        version = DocumentVersion(
            id=generate_compact_id(),
            document_id=document_id,
            kind=DocumentVersionKind.CHUNKS,
            analysis_id=analysis_id,
            chunks_source_analysis_id=analysis_id,
            chunks_source_result_hash=source_result_hash,
            chunks_snapshot=dump_version_chunks(chunks),
            summary="Chunks generated",
            created_at=get_utc_now(),
        )
        await self._versions.insert(version, scope=scope)
        return version

    async def restore(
        self, document_id: str, version_id: str, *, scope: AccessScope
    ) -> DocumentVersion:
        """Replace the live chunkset and select its source analysis.

        The chunk replacement and the analysis state (current analysis, chunk
        source) are one transaction (02-2.4.3): a failure leaves both as they
        were, never restored chunks recorded against the previous analysis.
        The checks before it read separately: an analysis deleted between the
        check and the write is refused by the state trigger, the transaction
        rolls back and the caller gets the same 409 as the check gives.
        """
        await self._require_doc(document_id, scope=scope)
        version = await self._load_restorable_version(document_id, version_id, scope=scope)

        # The snapshot's chunks come back under fresh ids.
        raw_chunks = json.loads(version.chunks_snapshot or "[]")
        new_chunks: list[Chunk] = [
            version_chunk_to_chunk(raw, chunk_id=generate_compact_id(), document_id=document_id)
            for raw in raw_chunks
        ]

        current_analysis_id = await self._resolve_restored_selection(
            document_id, version, scope=scope
        )
        try:
            await self._chunks.replace_and_select(
                ChunkReplacement(
                    document_id,
                    new_chunks,
                    at=get_utc_now(),
                    chunk_source=version.chunk_source,
                    current_analysis_id=current_analysis_id,
                )
            )
        except AnalysisNotSelectableError as exc:
            raise _build_version_analysis_gone_error() from exc

        logger.info(
            "Restored doc %s to version %s (%d chunks)",
            document_id,
            version_id,
            len(new_chunks),
        )
        return version

    async def _load_restorable_version(
        self, document_id: str, version_id: str, *, scope: AccessScope
    ) -> DocumentVersion:
        """The document's version, refused when its analysis can no longer be selected."""
        version = await self._versions.find_by_id(version_id, scope=scope)
        if not version or version.document_id != document_id:
            raise VersionNotFoundError(f"Version not found: {version_id}")
        if version.analysis_id is not None:
            analysis = await self._analyses.find_by_id(version.analysis_id, scope=scope)
            if analysis is None or not analysis.can_be_current_of(document_id):
                raise _build_version_analysis_gone_error()
        return version

    async def _resolve_restored_selection(
        self, document_id: str, version: DocumentVersion, *, scope: AccessScope
    ) -> str | None:
        # History restore is an aggregate operation: the backend, rather
        # than the frontend, owns which immutable analysis is current.
        state = await self._states.find_state(document_id, scope=scope)
        # The fallback is only read when the rule can pick it.
        fallback_id = None
        if version.analysis_id is None and state is None:
            fallback_id = await self._current.find_current_analysis_id(document_id, scope=scope)
        return resolve_selection_after_restore(state, version.analysis_id, fallback_id)

    async def _require_doc(self, document_id: str, *, scope: AccessScope) -> None:
        doc = await self._documents.find_by_id(document_id, scope=scope)
        if not doc:
            raise VersionServiceError(f"Document not found: {document_id}", http_status=404)
