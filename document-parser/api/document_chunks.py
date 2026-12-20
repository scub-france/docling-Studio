"""Document chunks API router (#256).

Exposes the canonical doc-centric chunkset (CRUD + tree + rechunk + diff
+ push). Distinct from `/api/analyses/{id}/...` which operates on
ephemeral analysis runs (StudioPage / OCR Debug).

All routes mount under `/api/documents/{doc_id}/...`. The router delegates
to `ChunkService`, `ChunkPushService` and `DocumentTreeService` — no direct
repo / persistence access.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Query

from api import deps
from api.schemas import (
    AddChunkRequest,
    ChunkBboxResponse,
    ChunkDiffResponse,
    ChunkDocItemResponse,
    ChunkPushEntryResponse,
    ChunkPushListResponse,
    DocChunkResponse,
    DocRechunkRequest,
    DocTreeNodeResponse,
    MergeChunksRequest,
    PushChunksRequest,
    PushChunksResponse,
    PushSummaryResponse,
    SplitChunkRequest,
    UpdateChunkRequest,
)
from domain.authorization import Action, Resource

if TYPE_CHECKING:
    from domain.value_objects import ChunkPushEntry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])


def _to_response(chunk) -> DocChunkResponse:
    return DocChunkResponse(
        id=chunk.id,
        doc_id=chunk.document_id,
        sequence=chunk.sequence,
        text=chunk.text,
        headings=list(chunk.headings),
        source_page=chunk.source_page,
        token_count=chunk.token_count,
        bboxes=[ChunkBboxResponse(page=b.page, bbox=list(b.bbox)) for b in chunk.bboxes],
        doc_items=[
            ChunkDocItemResponse(self_ref=di.self_ref, label=di.label) for di in chunk.doc_items
        ],
        created_at=str(chunk.created_at),
        updated_at=str(chunk.updated_at),
    )


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


@router.get(
    "/{doc_id}/chunks",
    response_model=list[DocChunkResponse],
    dependencies=[Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
)
async def list_chunks(doc_id: str, service: deps.ChunkServiceDep) -> list[DocChunkResponse]:
    """List the canonical chunkset for a document, ordered by sequence."""
    chunks = await service.list_chunks(doc_id)
    return [_to_response(c) for c in chunks]


@router.post(
    "/{doc_id}/chunks",
    response_model=DocChunkResponse,
    status_code=201,
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
)
async def add_chunk(
    doc_id: str, body: AddChunkRequest, service: deps.ChunkServiceDep
) -> DocChunkResponse:
    """Insert a new chunk (optionally after `afterId`)."""
    if not body.text:
        raise HTTPException(status_code=400, detail="text is required")
    chunk = await service.add_chunk(doc_id, text=body.text, after_id=body.after_id)
    return _to_response(chunk)


@router.patch(
    "/{doc_id}/chunks/{chunk_id}",
    response_model=DocChunkResponse,
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
)
async def update_chunk(
    doc_id: str,
    chunk_id: str,
    body: UpdateChunkRequest,
    service: deps.ChunkServiceDep,
) -> DocChunkResponse:
    """Update a chunk's text or title (mapped to first heading)."""
    if body.text is None and body.title is None:
        raise HTTPException(status_code=400, detail="text or title is required")
    headings: list[str] | None = None
    if body.title is not None:
        headings = [body.title] if body.title else []
    chunk = await service.update_chunk(doc_id, chunk_id, text=body.text, headings=headings)
    return _to_response(chunk)


@router.delete(
    "/{doc_id}/chunks/{chunk_id}",
    status_code=204,
    response_model=None,
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
)
async def delete_chunk(doc_id: str, chunk_id: str, service: deps.ChunkServiceDep) -> None:
    """Soft-delete a chunk."""
    await service.delete_chunk(doc_id, chunk_id)


@router.post(
    "/{doc_id}/chunks/{chunk_id}/split",
    response_model=list[DocChunkResponse],
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
)
async def split_chunk(
    doc_id: str,
    chunk_id: str,
    body: SplitChunkRequest,
    service: deps.ChunkServiceDep,
) -> list[DocChunkResponse]:
    """Split a chunk in two at `cursorOffset` characters."""
    chunks = await service.split_chunk(doc_id, chunk_id, body.cursor_offset)
    return [_to_response(c) for c in chunks]


@router.post(
    "/{doc_id}/chunks/merge",
    response_model=DocChunkResponse,
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
)
async def merge_chunks(
    doc_id: str, body: MergeChunksRequest, service: deps.ChunkServiceDep
) -> DocChunkResponse:
    """Merge contiguous chunks into one. Order in `ids` is irrelevant — the
    service sorts by sequence."""
    merged = await service.merge_chunks(doc_id, body.ids)
    return _to_response(merged)


# ---------------------------------------------------------------------------
# Rechunk + tree + diff + push
# ---------------------------------------------------------------------------


@router.post(
    "/{doc_id}/rechunk",
    response_model=list[DocChunkResponse],
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
)
async def rechunk_document(
    doc_id: str,
    body: DocRechunkRequest | None,
    service: deps.ChunkServiceDep,
) -> list[DocChunkResponse]:
    """Re-run the chunker on the document's current analysis, with its saved
    edits, and replace the canonical chunks."""
    options = body.chunking_options.model_dump() if body and body.chunking_options else None
    chunks = await service.rechunk_document(doc_id, options)
    return [_to_response(c) for c in chunks]


@router.get(
    "/{doc_id}/tree",
    response_model=list[DocTreeNodeResponse],
    dependencies=[Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
)
async def get_tree(
    doc_id: str,
    service: deps.DocumentTreeServiceDep,
    analysis_id: deps.AnalysisIdQuery = None,
) -> list[DocTreeNodeResponse]:
    """Outline of the document built from the requested analysis, or else from
    its current analysis with its saved edits.

    Returns `[]` if the document has no current analysis with a Docling document.
    """
    tree = await service.get_tree(doc_id, analysis_id)
    return [DocTreeNodeResponse(**node) for node in tree]


@router.get(
    "/{doc_id}/diff",
    response_model=list[ChunkDiffResponse],
    dependencies=[Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
)
async def diff_against_store(
    doc_id: str,
    service: deps.ChunkPushServiceDep,
    store: str = Query(..., min_length=1),
) -> list[ChunkDiffResponse]:
    """Diff the canonical chunkset against the last push to `store`."""
    diffs = await service.diff_against_store(doc_id, store)
    return [
        ChunkDiffResponse(chunk_id=d.chunk_id, status=d.status, text_diff=d.text_diff)
        for d in diffs
    ]


@router.post(
    "/{doc_id}/chunks/push",
    response_model=PushChunksResponse,
    dependencies=[Depends(deps.RequirePermission(Action.WRITE, Resource.STORE))],
)
async def push_chunks(
    doc_id: str,
    body: PushChunksRequest,
    service: deps.ChunkPushServiceDep,
) -> PushChunksResponse:
    """Push the canonical chunkset to a store and record a `ChunkPush`."""
    result = await service.push_to_store(doc_id, body.store)
    return PushChunksResponse(
        push_id=result.push_id,
        summary=PushSummaryResponse(embeds=result.embeds, tokens=result.tokens),
    )


@router.get(
    "/{doc_id}/chunks/pushes",
    response_model=ChunkPushListResponse,
    dependencies=[Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
)
async def list_chunk_pushes(
    doc_id: str,
    service: deps.ChunkPushServiceDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ChunkPushListResponse:
    """Newest-first push history for the document (#283).

    Drives the Ingest tab's history list. Pagination is conservative
    (`limit<=200`) — the UI lists 20-50 entries per page; larger pulls
    are unusual and cap the response size anyway.
    """
    page = await service.list_pushes(doc_id, limit=limit, offset=offset)
    return ChunkPushListResponse(
        items=[_push_entry_to_response(entry) for entry in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


def _push_entry_to_response(entry: ChunkPushEntry) -> ChunkPushEntryResponse:
    return ChunkPushEntryResponse(
        id=entry.id,
        document_id=entry.document_id,
        store_id=entry.store_id,
        store_slug=entry.store_slug,
        store_name=entry.store_name,
        store_kind=entry.store_kind,
        chunkset_hash=entry.chunkset_hash,
        chunk_count=entry.chunk_count,
        pushed_at=entry.pushed_at.isoformat() if entry.pushed_at else None,
    )
