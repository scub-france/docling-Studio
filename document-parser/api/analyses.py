"""Analysis API router — create, list, get, delete analysis jobs."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from api import deps
from api.schemas import (
    AnalysisResponse,
    AnalysisSummaryResponse,
    ChunkBboxResponse,
    ChunkResponse,
    CreateAnalysisRequest,
    ImportAnalysisRequest,
    RechunkRequest,
    UpdateChunkTextRequest,
)
from domain.authorization import AccessScope, Action, Resource

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/analyses", tags=["analyses"])


@router.post("", response_model=AnalysisResponse)
async def create_analysis(
    body: CreateAnalysisRequest,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> AnalysisResponse:
    """Create a new analysis job for a document."""
    if not body.documentId or not body.documentId.strip():
        raise HTTPException(status_code=400, detail="documentId is required")

    pipeline_opts = None
    if body.pipelineOptions:
        pipeline_opts = body.pipelineOptions.model_dump()

    chunking_opts = None
    if body.chunkingOptions:
        chunking_opts = body.chunkingOptions.model_dump()

    job = await service.create(
        body.documentId,
        scope=scope,
        pipeline_options=pipeline_opts,
        chunking_options=chunking_opts,
    )
    return AnalysisResponse.from_job(job)


@router.post("/import", response_model=AnalysisResponse)
async def import_analysis(
    body: ImportAnalysisRequest,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> AnalysisResponse:
    """Import a completed analysis from a serialized DoclingDocument."""
    if not body.documentId or not body.documentId.strip():
        raise HTTPException(status_code=400, detail="documentId is required")

    job = await service.import_docling_document(body.documentId, body.document, scope=scope)
    return AnalysisResponse.from_job(job)


@router.get("", response_model=list[AnalysisResponse])
async def list_analyses(
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
    document_id: str | None = Query(default=None, alias="documentId"),
) -> list[AnalysisResponse]:
    """List analysis jobs, optionally filtered by documentId."""
    if document_id:
        jobs = await service.find_by_document(document_id, scope=scope)
    else:
        jobs = await service.find_all(scope=scope)
    return [AnalysisResponse.from_job(j) for j in jobs]


# Declared before `/{analysis_id}`, which would otherwise take "summaries" for an id.
@router.get("/summaries", response_model=list[AnalysisSummaryResponse])
async def list_analysis_summaries(
    service: deps.AnalysisServiceDep,
    reviews: deps.PageReviewServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
    document_id: str | None = Query(default=None, alias="documentId"),
) -> list[AnalysisSummaryResponse]:
    """List analysis jobs without their content, to follow their statuses (#354).

    The full list carries every analysis's markdown, HTML, pages and chunks,
    far too heavy to poll while a batch runs. Unfiltered, it holds the 200
    most recent analyses; filtered by `documentId`, every analysis of that
    document, uncapped.
    """
    jobs = (
        await service.find_summaries_by_document(document_id, scope=scope)
        if document_id
        else await service.find_all_summaries(scope=scope)
    )
    verified = await reviews.count_verified([job.id for job in jobs], scope=scope)
    return [
        AnalysisSummaryResponse(
            id=job.id,
            document_id=job.document_id,
            document_filename=job.document_filename,
            status=job.status.value,
            error_message=job.error_message,
            progress_current=job.progress_current,
            progress_total=job.progress_total,
            started_at=str(job.started_at) if job.started_at else None,
            completed_at=str(job.completed_at) if job.completed_at else None,
            created_at=str(job.created_at),
            verified_page_count=verified.get(job.id, 0),
        )
        for job in jobs
    ]


@router.get("/{analysis_id}", response_model=AnalysisResponse)
async def get_analysis(
    analysis_id: str,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> AnalysisResponse:
    """Get a single analysis job."""
    job = await service.find_by_id(analysis_id, scope=scope)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis not found")
    setup = await service.find_setup(job.setup_hash) if job.setup_hash else None
    return AnalysisResponse.from_job(job, setup)


@router.post("/{analysis_id}/reproduce", response_model=AnalysisResponse)
async def reproduce_analysis(
    analysis_id: str,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> AnalysisResponse:
    """Start a new analysis of the same document with the same setup (#451).

    404 when the analysis does not exist or recorded no setup; 409 when it
    was imported rather than converted.
    """
    job = await service.reproduce(analysis_id, scope=scope)
    setup = (
        job.setup
        if job.setup is not None
        else (await service.find_setup(job.setup_hash) if job.setup_hash else None)
    )
    return AnalysisResponse.from_job(job, setup)


@router.post("/{analysis_id}/rechunk", response_model=list[ChunkResponse])
async def rechunk_analysis(
    analysis_id: str,
    body: RechunkRequest,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> list[ChunkResponse]:
    """Re-chunk a completed analysis with new chunking options."""
    chunks = await service.rechunk(analysis_id, body.chunkingOptions.model_dump(), scope=scope)
    return [
        ChunkResponse(
            text=c.text,
            headings=c.headings,
            source_page=c.source_page,
            token_count=c.token_count,
            bboxes=[ChunkBboxResponse(page=b.page, bbox=b.bbox) for b in c.bboxes],
        )
        for c in chunks
    ]


@router.patch("/{analysis_id}/chunks/{chunk_index}", response_model=list[ChunkResponse])
async def update_chunk_text(
    analysis_id: str,
    chunk_index: int,
    body: UpdateChunkTextRequest,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> list[ChunkResponse]:
    """Update the text of a single chunk by index."""
    chunks = await service.update_chunk_text(analysis_id, chunk_index, body.text, scope=scope)
    return [_stored_chunk_to_response(c) for c in chunks]


@router.delete("/{analysis_id}/chunks/{chunk_index}", response_model=list[ChunkResponse])
async def delete_chunk(
    analysis_id: str,
    chunk_index: int,
    service: deps.AnalysisServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> list[ChunkResponse]:
    """Soft-delete a chunk by index (marks it as deleted)."""
    chunks = await service.delete_chunk(analysis_id, chunk_index, scope=scope)
    return [_stored_chunk_to_response(c) for c in chunks]


@router.delete(
    "/{analysis_id}",
    status_code=204,
    response_model=None,
)
async def delete_analysis(
    analysis_id: str,
    service: deps.AnalysisServiceDep,
    scope: Annotated[
        AccessScope, Depends(deps.RequirePermission(Action.DELETE, Resource.DOCUMENT))
    ],
) -> None:
    """Delete an analysis job."""
    deleted = await service.delete(analysis_id, scope=scope)
    if not deleted:
        raise HTTPException(status_code=404, detail="Analysis not found")


def _stored_chunk_to_response(chunk: dict) -> ChunkResponse:
    """A chunk as `chunks_json` stores it (camelCase keys), as the API returns it."""
    return ChunkResponse(
        text=chunk["text"],
        headings=chunk.get("headings", []),
        source_page=chunk.get("sourcePage"),
        token_count=chunk.get("tokenCount", 0),
        bboxes=[ChunkBboxResponse(page=b["page"], bbox=b["bbox"]) for b in chunk.get("bboxes", [])],
        modified=chunk.get("modified", False),
        deleted=chunk.get("deleted", False),
    )
