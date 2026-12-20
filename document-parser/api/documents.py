"""Document API router — upload, list, get, delete, preview."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from api import deps
from api.schemas import DocStoreLinkResponse, DocumentResponse, PageSizeResponse
from domain.authorization import AccessScope, Action, Resource
from services.export_service import ExportFormat, build_content_disposition

if TYPE_CHECKING:
    from services.document_service import DocumentStoreLinkView

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _to_store_link_response(link: DocumentStoreLinkView) -> DocStoreLinkResponse:
    return DocStoreLinkResponse(
        store=link.store,
        state=link.state.value,
        pushed_at=str(link.last_push_at) if link.last_push_at else None,
    )


def _to_response(
    doc,
    *,
    store_links: list[DocStoreLinkResponse] | None = None,
    current_analysis_id: str | None = None,
) -> DocumentResponse:
    return DocumentResponse(
        id=doc.id,
        filename=doc.filename,
        content_type=doc.content_type,
        file_size=doc.file_size,
        page_count=doc.page_count,
        created_at=str(doc.created_at),
        lifecycle_state=doc.lifecycle_state.value,
        lifecycle_state_at=(str(doc.lifecycle_state_at) if doc.lifecycle_state_at else None),
        store_links=store_links,
        current_analysis_id=current_analysis_id,
        is_sample=doc.is_sample,
    )


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=200,
)
async def upload(
    file: UploadFile,
    service: deps.DocumentServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.WRITE, Resource.DOCUMENT))],
) -> DocumentResponse:
    """Upload a PDF document."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    # The form parser has already spooled the body to a temporary file and
    # counted its bytes: refuse on that size before touching the content.
    max_size = service.max_file_size
    if max_size > 0 and file.size and file.size > max_size:
        raise HTTPException(
            status_code=413, detail=f"File too large (max {service.max_file_size_mb} MB)"
        )

    doc = await service.upload(
        filename=file.filename,
        content_type=file.content_type or "application/pdf",
        content=file.file,
        scope=scope,
    )
    return _to_response(doc)


@router.get(
    "",
    response_model=list[DocumentResponse],
)
async def list_documents(
    service: deps.DocumentServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> list[DocumentResponse]:
    """List all documents."""
    docs = await service.find_all(scope=scope)
    return [_to_response(d) for d in docs]


@router.get(
    "/{doc_id}",
    response_model=DocumentResponse,
)
async def get_document(
    doc_id: str,
    service: deps.DocumentServiceDep,
    current: deps.CurrentAnalysisDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> DocumentResponse:
    """Get a single document, joined with its per-store ingestion links and
    the id of its current analysis."""
    found = await service.find_with_store_links(doc_id, scope=scope)
    if found is None:
        raise HTTPException(status_code=404, detail="Document not found")
    doc, links = found
    return _to_response(
        doc,
        store_links=[_to_store_link_response(link) for link in links],
        current_analysis_id=await current.find_current_analysis_id(doc_id, scope=scope),
    )


@router.delete(
    "/{doc_id}",
    status_code=204,
    response_model=None,
)
async def delete_document(
    doc_id: str,
    service: deps.DocumentServiceDep,
    scope: Annotated[
        AccessScope, Depends(deps.RequirePermission(Action.DELETE, Resource.DOCUMENT))
    ],
) -> None:
    """Delete a document and its file."""
    deleted = await service.delete(doc_id, scope=scope)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")


@router.get("/{doc_id}/export")
async def export_document(
    doc_id: str,
    service: deps.ExportServiceDep,
    state: deps.AppStateDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
    format: ExportFormat = Query(ExportFormat.PDF, description="Format to export"),
    analysis_id: str | None = Query(
        default=None,
        alias="analysisId",
        description="Analysis to export for md/json/doclang (defaults to the current analysis)",
    ),
    edited: bool = Query(False, description="Export the saved analysis editor result"),
) -> Response:
    """Export the document in the specified format."""
    # Hiding the editor is HTTP exposure, not export work: the flag is the
    # `AppState` one every editor route reads through `deps`, so it stays
    # here rather than becoming a flag argument of `ExportService`. Gated in
    # the body, not by a dependency: a dependency would answer 404 before
    # FastAPI rejects an invalid `format` with its 422.
    if edited:
        deps.ensure_analysis_editor_enabled(state)
    export = (
        await service.export_edited(doc_id, format, analysis_id, scope=scope)
        if edited
        else await service.export(doc_id, format, analysis_id, scope=scope)
    )

    if export.file_path is not None:
        return FileResponse(
            export.file_path,
            media_type=export.media_type,
            filename=export.filename,
        )

    return Response(
        content=export.content or "",
        media_type=export.media_type,
        headers={"Content-Disposition": build_content_disposition(export.filename)},
    )


@router.get("/{doc_id}/preview")
async def preview(
    doc_id: str,
    service: deps.PreviewServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
    page: int = Query(1, ge=1),
    dpi: int = Query(150, ge=72, le=300),
    format: Literal["png", "webp"] = Query("png"),
) -> Response:
    """Generate a PNG or WebP preview of a specific PDF page."""
    image_bytes = await service.get_preview(
        doc_id, page=page, dpi=dpi, image_format=format, scope=scope
    )
    return Response(
        content=image_bytes,
        media_type=f"image/{format}",
        headers={"Cache-Control": "private, max-age=86400, immutable"},
    )


@router.get(
    "/{doc_id}/pages",
    response_model=list[PageSizeResponse],
)
async def page_sizes(
    doc_id: str,
    service: deps.PreviewServiceDep,
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Action.READ, Resource.DOCUMENT))],
) -> list[PageSizeResponse]:
    """Size of each page of the PDF, so the preview can lay out its pages
    before any analysis (#352)."""
    pages = await service.read_page_sizes(doc_id, scope=scope)
    return [
        PageSizeResponse(page_number=p.page_number, width=p.width, height=p.height) for p in pages
    ]
