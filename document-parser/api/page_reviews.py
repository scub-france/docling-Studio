"""Verified pages API (#459) — mark the pages of an analysis as checked."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Path

from api import deps
from api.schemas import PageReviewResponse, PageReviewStateResponse
from domain.authorization import AccessScope, Action, Resource

if TYPE_CHECKING:
    from domain.page_review import PageReviewState

router = APIRouter(prefix="/api/analyses", tags=["page-reviews"])

PageNumber = Annotated[int, Path(ge=1, description="Page number, from 1")]


def _to_response(state: PageReviewState) -> PageReviewStateResponse:
    return PageReviewStateResponse(
        analysis_id=state.analysis_id,
        page_count=state.page_count,
        verified_count=state.verified_count,
        pages=[
            PageReviewResponse(
                page_number=review.page_number,
                verified_at=str(review.verified_at),
                modified_since=review.modified_since,
            )
            for review in state.reviews
        ],
    )


@router.get("/{analysis_id}/page-reviews", response_model=PageReviewStateResponse)
async def read_page_reviews(
    analysis_id: str,
    service: deps.PageReviewServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> PageReviewStateResponse:
    """The verified pages of an analysis, and which changed since."""
    return _to_response(await service.read(analysis_id, scope=scope))


@router.put("/{analysis_id}/page-reviews/{page_number}", response_model=PageReviewStateResponse)
async def verify_page(
    analysis_id: str,
    page_number: PageNumber,
    service: deps.PageReviewServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> PageReviewStateResponse:
    """Mark a page verified, as it reads now with its saved edits."""
    return _to_response(await service.verify(analysis_id, page_number, scope=scope))


@router.delete("/{analysis_id}/page-reviews/{page_number}", response_model=PageReviewStateResponse)
async def unverify_page(
    analysis_id: str,
    page_number: PageNumber,
    service: deps.PageReviewServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> PageReviewStateResponse:
    """Take the verified mark off a page. Answers the same when it had none."""
    return _to_response(await service.unverify(analysis_id, page_number, scope=scope))
