"""Document versions API router (#267).

Exposes the History timeline for a document — frozen (analysis_id,
chunks_snapshot) pairs created on `+ New analysis` runs and on
`+ Generate chunks` invocations. A client reads this list and can restore
any version to overwrite the live chunkset.

Routes mount under `/api/documents/{doc_id}/...`. Read-mostly + a single
write endpoint (`restore`) — the version-creation triggers fire from
`AnalysisService` and `ChunkService`, not from the API layer.
"""

from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from api import deps
from api.schemas import DocumentVersionResponse
from domain.authorization import AccessScope, Action, Resource

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])


def _to_response(version) -> DocumentVersionResponse:
    snapshot_size = 0
    if version.chunks_snapshot:
        try:
            snapshot_size = len(json.loads(version.chunks_snapshot))
        except (json.JSONDecodeError, TypeError):
            snapshot_size = 0
    return DocumentVersionResponse(
        id=version.id,
        document_id=version.document_id,
        kind=version.kind.value,
        analysis_id=version.analysis_id,
        chunks_source_analysis_id=version.chunks_source_analysis_id,
        chunks_source_result_hash=version.chunks_source_result_hash,
        chunks_snapshot_size=snapshot_size,
        summary=version.summary,
        created_at=str(version.created_at),
    )


@router.get("/{doc_id}/versions", response_model=list[DocumentVersionResponse])
async def list_versions(
    doc_id: str,
    service: deps.VersionServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> list[DocumentVersionResponse]:
    """List frozen versions for a document, newest-first."""
    versions = await service.list_for_document(doc_id, scope=scope)
    return [_to_response(v) for v in versions]


@router.post(
    "/{doc_id}/versions/{version_id}/restore",
    response_model=DocumentVersionResponse,
)
async def restore_version(
    doc_id: str,
    version_id: str,
    service: deps.VersionServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> DocumentVersionResponse:
    """Restore a frozen chunk snapshot and its current analysis."""
    version = await service.restore(doc_id, version_id, scope=scope)
    return _to_response(version)
