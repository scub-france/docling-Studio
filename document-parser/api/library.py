"""Library API (#460) — the analyses of each document, summed up for the
documents list, and the choice of the active one."""

from __future__ import annotations

from fastapi import APIRouter

from api import deps  # noqa: TC001
from api.errors import to_http_error
from api.schemas import (
    AnalysisSummaryResponse,
    CurrentAnalysisResponse,
    DocumentAnalysisOverviewResponse,
    SelectCurrentAnalysisRequest,
)
from services.errors import ServiceError

# Mounted before the documents router: `/analysis-overview` would otherwise be
# taken for a document id.
router = APIRouter(prefix="/api/documents", tags=["library"])


@router.get("/analysis-overview", response_model=list[DocumentAnalysisOverviewResponse])
async def list_analysis_overview(
    service: deps.LibraryServiceDep,
) -> list[DocumentAnalysisOverviewResponse]:
    """For each document of the documents list: its active analysis, how many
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
        for entry in await service.read_overview()
    ]


@router.put("/{doc_id}/current-analysis", response_model=CurrentAnalysisResponse)
async def select_current_analysis(
    doc_id: str, body: SelectCurrentAnalysisRequest, service: deps.LibraryServiceDep
) -> CurrentAnalysisResponse:
    """Make a completed analysis of the document its active one: the analysis
    the document opens on, and that exports, the editor and Ask read."""
    try:
        analysis_id = await service.select_current(doc_id, body.analysis_id)
    except ServiceError as exc:
        raise to_http_error(exc) from exc
    return CurrentAnalysisResponse(document_id=doc_id, current_analysis_id=analysis_id)
