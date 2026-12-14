"""Tags API (#485) — list the tags, put one on documents, take it off."""

from __future__ import annotations

from fastapi import APIRouter

from api import deps  # noqa: TC001
from api.tag_schemas import TagDocumentsRequest, TagResponse

# Mounted before the documents router, beside the other fixed paths under
# `/api/documents`.
router = APIRouter(tags=["tags"])


@router.get("/api/tags", response_model=list[TagResponse])
async def list_tags(service: deps.TagServiceDep) -> list[TagResponse]:
    """Every tag a document carries, with how many do. A tag taken off its
    last document is not listed."""
    return [
        TagResponse(key=entry.tag.key, label=entry.tag.label, count=entry.count)
        for entry in await service.list_tags()
    ]


@router.post("/api/documents/tags", status_code=204, response_model=None)
async def tag_documents(body: TagDocumentsRequest, service: deps.TagServiceDep) -> None:
    """Put a tag on several documents. Those that carry it are left as they are."""
    await service.tag_documents(body.document_ids, body.tag)


@router.post("/api/documents/tags/remove", status_code=204, response_model=None)
async def untag_documents(body: TagDocumentsRequest, service: deps.TagServiceDep) -> None:
    """Take a tag off several documents. Those without it are left as they are."""
    await service.untag_documents(body.document_ids, body.tag)
