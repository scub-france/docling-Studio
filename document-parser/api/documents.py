"""Document API router — upload, list, get, delete, preview."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from fastapi import APIRouter, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from api import deps
from api.schemas import (
    DocStoreLinkResponse,
    DocumentResponse,
    DocumentUpdateRequest,
    OwnershipTransferRequest,
    PageSizeResponse,
)
from domain.access_context import current_access_scope
from domain.authorization import Action, Resource
from services.export_service import ExportFormat, build_content_disposition

if TYPE_CHECKING:
    from domain.ports import DocumentAccessFlags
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
    access_flags: DocumentAccessFlags | None = None,
) -> DocumentResponse:
    if access_flags is not None:
        can_edit = access_flags.can_edit
        can_delete = access_flags.can_delete
        can_manage_access = access_flags.can_manage_access
    else:
        scope = current_access_scope()
        if scope is None or (scope.auth_mode == "disabled" and scope.api_key_id is None):
            can_edit = True
            can_delete = True
            can_manage_access = not doc.is_sample
        else:
            can_edit = scope.can(Action.WRITE, Resource.DOCUMENT)
            can_delete = scope.can(Action.DELETE, Resource.DOCUMENT) and scope.can_manage_owned(
                doc.created_by_user_id
            )
            can_manage_access = scope.can_manage_owned(doc.created_by_user_id) and not doc.is_sample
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
        visibility=doc.visibility,
        workspace_id=doc.workspace_id,
        created_by_user_id=doc.created_by_user_id,
        can_edit=can_edit,
        can_delete=can_delete,
        can_manage_access=can_manage_access,
        deleted_at=(str(doc.deleted_at) if doc.deleted_at else None),
        deleted_by_user_id=doc.deleted_by_user_id,
    )


@router.post("/upload", response_model=DocumentResponse, status_code=200)
async def upload(
    file: UploadFile,
    service: deps.DocumentServiceDep,
    visibility: Literal["org", "private"] = Query("org"),
    workspace_id: str | None = Query(None, alias="workspaceId"),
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

    if workspace_id is not None:
        doc = await service.upload(
            filename=file.filename,
            content_type=file.content_type or "application/pdf",
            content=file.file,
            visibility=visibility,
            workspace_id=workspace_id,
        )
    else:
        doc = await service.upload(
            filename=file.filename,
            content_type=file.content_type or "application/pdf",
            content=file.file,
            visibility=visibility,
        )
    return _to_response(doc)


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    service: deps.DocumentServiceDep,
    state: deps.AppStateDep,
    workspace_id: str | None = Query(None, alias="workspaceId"),
) -> list[DocumentResponse]:
    """List all documents visible to the caller, optionally filtered by workspace."""
    docs = (
        await service.find_all(workspace_id=workspace_id)
        if workspace_id is not None
        else await service.find_all()
    )
    scope = current_access_scope()
    flags_by_id = (
        await state.resource_access_resolver.resolve_documents_flags(scope, docs)
        if state.resource_access_resolver is not None and scope is not None
        else {}
    )
    return [_to_response(d, access_flags=flags_by_id.get(d.id)) for d in docs]


@router.get("/trash", response_model=list[DocumentResponse])
async def list_trash(
    service: deps.DocumentServiceDep,
    state: deps.AppStateDep,
) -> list[DocumentResponse]:
    """List soft-deleted documents in Trash visible to the caller (owner or org admin)."""
    docs = await service.list_trash()
    scope = current_access_scope()
    flags_by_id = (
        await state.resource_access_resolver.resolve_documents_flags(scope, docs)
        if state.resource_access_resolver is not None and scope is not None
        else {}
    )
    return [_to_response(d, access_flags=flags_by_id.get(d.id)) for d in docs]


@router.get("/{doc_id}", response_model=DocumentResponse)
async def get_document(
    doc_id: str,
    service: deps.DocumentServiceDep,
    current: deps.CurrentAnalysisDep,
    state: deps.AppStateDep,
) -> DocumentResponse:
    """Get a single document, joined with its per-store ingestion links and
    the id of its current analysis."""
    found = await service.find_with_store_links(doc_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Document not found")
    doc, links = found
    scope = current_access_scope()
    flags = (
        (await state.resource_access_resolver.resolve_documents_flags(scope, [doc])).get(doc.id)
        if state.resource_access_resolver is not None and scope is not None
        else None
    )
    return _to_response(
        doc,
        store_links=[_to_store_link_response(link) for link in links],
        current_analysis_id=await current.find_current_analysis_id(doc_id),
        access_flags=flags,
    )


@router.patch("/{doc_id}", response_model=DocumentResponse)
async def update_document(
    doc_id: str,
    body: DocumentUpdateRequest,
    service: deps.DocumentServiceDep,
    state: deps.AppStateDep,
) -> DocumentResponse:
    """Partially update a document's visibility and/or workspace assignment."""
    visibility = body.visibility if "visibility" in body.model_fields_set else None
    update_workspace = "workspace_id" in body.model_fields_set
    updated = await service.update_access(
        doc_id,
        visibility=visibility,
        workspace_id=body.workspace_id,
        update_workspace=update_workspace,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Document not found")
    scope = current_access_scope()
    flags = (
        (await state.resource_access_resolver.resolve_documents_flags(scope, [updated])).get(
            updated.id
        )
        if state.resource_access_resolver is not None and scope is not None
        else None
    )
    return _to_response(updated, access_flags=flags)


@router.post("/{doc_id}/restore", response_model=DocumentResponse)
async def restore_document(
    doc_id: str,
    service: deps.DocumentServiceDep,
    state: deps.AppStateDep,
) -> DocumentResponse:
    """Restore a soft-deleted document from Trash."""
    restored = await service.restore(doc_id)
    if restored is None:
        raise HTTPException(status_code=404, detail="Document not found")
    scope = current_access_scope()
    flags = (
        (await state.resource_access_resolver.resolve_documents_flags(scope, [restored])).get(
            restored.id
        )
        if state.resource_access_resolver is not None and scope is not None
        else None
    )
    return _to_response(restored, access_flags=flags)


@router.patch("/{doc_id}/owner", response_model=DocumentResponse)
async def transfer_document_owner(
    doc_id: str,
    body: OwnershipTransferRequest,
    service: deps.DocumentServiceDep,
    state: deps.AppStateDep,
) -> DocumentResponse:
    """Transfer document ownership to another member of the active organization."""
    updated = await service.transfer_owner(doc_id, body.owner_user_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Document not found")
    scope = current_access_scope()
    flags = (
        (await state.resource_access_resolver.resolve_documents_flags(scope, [updated])).get(
            updated.id
        )
        if state.resource_access_resolver is not None and scope is not None
        else None
    )
    return _to_response(updated, access_flags=flags)


@router.delete("/{doc_id}", status_code=204, response_model=None)
async def delete_document(
    doc_id: str,
    service: deps.DocumentServiceDep,
    permanent: bool = Query(False),
) -> None:
    """Move a document to Trash (default) or permanently delete it when `permanent=true`."""
    deleted = (
        await service.delete(doc_id, include_deleted=True)
        if permanent
        else await service.soft_delete(doc_id)
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")


@router.get("/{doc_id}/export")
async def export_document(
    doc_id: str,
    service: deps.ExportServiceDep,
    state: deps.AppStateDep,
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
        await service.export_edited(doc_id, format, analysis_id)
        if edited
        else await service.export(doc_id, format, analysis_id)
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
    page: int = Query(1, ge=1),
    dpi: int = Query(150, ge=72, le=300),
    format: Literal["png", "webp"] = Query("png"),
) -> Response:
    """Generate a PNG or WebP preview of a specific PDF page."""
    image_bytes = await service.get_preview(doc_id, page=page, dpi=dpi, image_format=format)
    return Response(
        content=image_bytes,
        media_type=f"image/{format}",
        headers={"Cache-Control": "private, max-age=86400, immutable"},
    )


@router.get("/{doc_id}/pages", response_model=list[PageSizeResponse])
async def page_sizes(doc_id: str, service: deps.PreviewServiceDep) -> list[PageSizeResponse]:
    """Size of each page of the PDF, so the preview can lay out its pages
    before any analysis (#352)."""
    pages = await service.read_page_sizes(doc_id)
    return [
        PageSizeResponse(page_number=p.page_number, width=p.width, height=p.height) for p in pages
    ]
