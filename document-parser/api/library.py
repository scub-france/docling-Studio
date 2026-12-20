"""Library API (#460) — the analyses of each document, summed up for the
documents list, and the choice of the current one."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from api import deps
from api.schemas import (
    AnalysisSummaryResponse,
    CurrentAnalysisResponse,
    DocumentAnalysisOverviewResponse,
    SelectCurrentAnalysisRequest,
)
from domain.authorization import AccessScope, Action, Resource

# Mounted before the documents router: `/analysis-overview` would otherwise be
# taken for a document id.
router = APIRouter(prefix="/api/documents", tags=["library"])


@router.get("/analysis-overview", response_model=list[DocumentAnalysisOverviewResponse])
async def list_analysis_overview(
    service: deps.LibraryServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> list[DocumentAnalysisOverviewResponse]:
    """For each document of the documents list: its current analysis, how many
    it has, the state of the most recent one and how many pages are verified.

    No analysis content: light enough to poll while analyses run.
    """
    return [
        DocumentAnalysisOverviewResponse(
            document_id=entry.document_id,
            current_analysis_id=entry.current_analysis_id,
            analysis_count=entry.analysis_count,
            latest_analysis=(
                AnalysisSummaryResponse(
                    id=entry.latest.id,
                    document_id=entry.latest.document_id,
                    document_filename=entry.latest.document_filename,
                    status=entry.latest.status.value,
                    error_message=entry.latest.error_message,
                    progress_current=entry.latest.progress_current,
                    progress_total=entry.latest.progress_total,
                    started_at=str(entry.latest.started_at) if entry.latest.started_at else None,
                    completed_at=(
                        str(entry.latest.completed_at) if entry.latest.completed_at else None
                    ),
                    created_at=str(entry.latest.created_at),
                )
                if entry.latest
                else None
            ),
            verified_page_count=entry.verified_page_count,
        )
        for entry in await service.read_overview(scope=scope)
    ]


@router.put("/{doc_id}/current-analysis", response_model=CurrentAnalysisResponse)
async def select_current_analysis(
    doc_id: str,
    body: SelectCurrentAnalysisRequest,
    service: deps.LibraryServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> CurrentAnalysisResponse:
    """Make a completed analysis of the document its current one: the analysis
    the document opens on, and that exports, the editor and Ask read."""
    analysis_id = await service.select_current(doc_id, body.analysis_id, scope=scope)
    return CurrentAnalysisResponse(document_id=doc_id, current_analysis_id=analysis_id)
