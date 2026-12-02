"""Document API router — upload, list, get, delete, preview."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response

from api import deps
from api.errors import to_http_error
from api.google_drive import build_drive_pdf_response
from api.schemas import DocStoreLinkResponse, DocumentResponse, PageSizeResponse
from domain.google_drive import DriveError
from services.errors import ServiceError
from services.export_service import ExportFormat, build_content_disposition

if TYPE_CHECKING:
    from services.document_service import DocumentStoreLinkView

router = APIRouter(prefix="/api/documents", tags=["documents"])

_READ_CHUNK_SIZE = 64 * 1024  # 64 KB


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
    )


@router.post("/upload", response_model=DocumentResponse, status_code=200)
async def upload(
    request: Request,
    file: UploadFile,
    service: deps.DocumentServiceDep,
    state: deps.AppStateDep,
) -> DocumentResponse:
    """Upload a PDF document."""
    max_mb_override: int | None = None
    max_pages_override: int | None = None
    if state.feature_flag_service is not None:
        principal = await deps.get_current_principal(request, state)
        flag_ctx = deps.get_flag_context(principal, state)
        max_mb_override = max(
            0, state.feature_flag_service.get_int("limits.max_file_size_mb", flag_ctx)
        )
        max_pages_override = max(
            0, state.feature_flag_service.get_int("limits.max_page_count", flag_ctx)
        )
        _max = max_mb_override * 1024 * 1024 if max_mb_override > 0 else 0
        _detail = f"File too large (max {max_mb_override} MB)"
    else:
        _max = service.max_file_size
        _detail = f"File too large (max {service.max_file_size_mb} MB)"

    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    # Reject early if Content-Length exceeds limit (before reading body)
    if _max > 0 and file.size and file.size > _max:
        raise HTTPException(status_code=413, detail=_detail)

    # Read in chunks to avoid holding the full upload in a single allocation
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_READ_CHUNK_SIZE):
        total += len(chunk)
        if _max > 0 and total > _max:
            raise HTTPException(status_code=413, detail=_detail)
        chunks.append(chunk)
    content = b"".join(chunks)

    upload_kwargs: dict[str, int] = {}
    if max_mb_override is not None:
        upload_kwargs["max_file_size_mb"] = max_mb_override
    if max_pages_override is not None:
        upload_kwargs["max_page_count"] = max_pages_override

    try:
        doc = await service.upload(
            filename=file.filename,
            content_type=file.content_type or "application/pdf",
            file_content=content,
            **upload_kwargs,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    return _to_response(doc)


@router.get("", response_model=list[DocumentResponse])
async def list_documents(service: deps.DocumentServiceDep) -> list[DocumentResponse]:
    """List all documents."""
    docs = await service.find_all()
    return [_to_response(d) for d in docs]


@router.get("/{doc_id}", response_model=DocumentResponse)
async def get_document(
    doc_id: str, service: deps.DocumentServiceDep, current: deps.CurrentAnalysisDep
) -> DocumentResponse:
    """Get a single document, joined with its per-store ingestion links and
    the id of its current analysis."""
    found = await service.find_with_store_links(doc_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Document not found")
    doc, links = found
    return _to_response(
        doc,
        store_links=[_to_store_link_response(link) for link in links],
        current_analysis_id=await current.find_current_analysis_id(doc_id),
    )


@router.delete("/{doc_id}", status_code=204, response_model=None)
async def delete_document(doc_id: str, service: deps.DocumentServiceDep) -> None:
    """Delete a document and its file."""
    deleted = await service.delete(doc_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")


@router.get("/{doc_id}/export")
async def export_document(
    doc_id: str,
    request: Request,
    service: deps.ExportServiceDep,
    state: deps.AppStateDep,
    format: ExportFormat = Query(ExportFormat.PDF, description="Format to export"),
    analysis_id: str | None = Query(
        default=None,
        alias="analysisId",
        description="Analysis to export for md/json (defaults to the active selection)",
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
        principal = await deps.get_current_principal(request, state)
        flag_ctx = deps.get_flag_context(principal, state)
        deps.ensure_analysis_editor_enabled(state, flag_ctx)

    if format is ExportFormat.PDF and not edited and state.google_drive_service is not None:
        gdrive_doc = await state.google_drive_service.find_gdrive_document(doc_id)
        if gdrive_doc is not None:
            principal = await deps.get_current_principal(request, state)
            flag_ctx = deps.get_flag_context(principal, state)
            deps.ensure_google_drive_enabled(state, flag_ctx)
            try:
                (
                    byte_slice,
                    is_partial,
                ) = await state.google_drive_service.stream_linked_document_pdf(
                    principal,
                    gdrive_doc,
                    range_header=request.headers.get("range"),
                )
            except (ServiceError, DriveError) as exc:
                raise to_http_error(exc) from exc
            return build_drive_pdf_response(byte_slice, is_partial=is_partial)

    try:
        export = (
            await service.export_edited(doc_id, format, analysis_id)
            if edited
            else await service.export(doc_id, format, analysis_id)
        )
    except ServiceError as exc:
        raise to_http_error(exc) from exc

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
    page: int = Query(1, ge=1),
    dpi: int = Query(150, ge=72, le=300),
    format: Literal["png", "webp"] = Query("png"),
) -> Response:
    """Generate a PNG or WebP preview of a specific PDF page."""
    try:
        image_bytes = await service.get_preview(doc_id, page=page, dpi=dpi, image_format=format)
    except ServiceError as exc:
        raise to_http_error(exc) from exc
    return Response(
        content=image_bytes,
        media_type=f"image/{format}",
        headers={"Cache-Control": "private, max-age=86400, immutable"},
    )


@router.get("/{doc_id}/pages", response_model=list[PageSizeResponse])
async def page_sizes(doc_id: str, service: deps.PreviewServiceDep) -> list[PageSizeResponse]:
    """Size of each page of the PDF, so the preview can lay out its pages
    before any analysis (#352)."""
    try:
        pages = await service.read_page_sizes(doc_id)
    except ServiceError as exc:
        raise to_http_error(exc) from exc
    return [
        PageSizeResponse(page_number=p.page_number, width=p.width, height=p.height) for p in pages
    ]
