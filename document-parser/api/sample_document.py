"""Sample document API (#458) — the ready-made analysis a first visit can open."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from api import deps
from api.schemas import OpenedSampleResponse, SampleDocumentResponse
from domain.authorization import AccessScope, Action, Resource

router = APIRouter(prefix="/api/sample-document", tags=["sample-document"])

# The thumbnail only changes with a release.
_THUMBNAIL_CACHE = "public, max-age=86400"


@router.get("", response_model=SampleDocumentResponse)
async def describe_sample(
    service: deps.SampleDocumentServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> SampleDocumentResponse:
    """What the sample is, and the document it became once opened."""
    offer = await service.describe(scope=scope)
    description = offer.description
    return SampleDocumentResponse(
        filename=description.filename,
        title=description.title,
        page_count=description.page_count,
        table_count=description.table_count,
        picture_count=description.picture_count,
        document_id=offer.document_id,
    )


@router.get(
    "/thumbnail",
    dependencies=[Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
)
async def get_sample_thumbnail(service: deps.SampleDocumentServiceDep) -> Response:
    """A small image of the sample's first page."""
    content = await asyncio.to_thread(service.read_thumbnail)
    return Response(
        content=content,
        media_type="image/webp",
        headers={"Cache-Control": _THUMBNAIL_CACHE},
    )


@router.post("", response_model=OpenedSampleResponse)
async def open_sample(
    service: deps.SampleDocumentServiceDep,
    response: Response,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> OpenedSampleResponse:
    """Create the sample document and its analysis, or return the ones that
    exist. Runs no conversion. 201 when created, 200 when it was already there."""
    opened = await service.open(scope=scope)
    response.status_code = 201 if opened.created else 200
    return OpenedSampleResponse(document_id=opened.document.id, analysis_id=opened.analysis_id)
