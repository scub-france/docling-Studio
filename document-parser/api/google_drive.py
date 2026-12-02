"""Google Drive API router — per-user OAuth2, sister pairing, zero-copy open, and Range streaming."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Body, HTTPException, Query, Request, Response

from api import deps  # noqa: TC001
from api.errors import to_http_error
from api.schemas import (
    DriveAuthorizeUrlRequest,
    DriveAuthorizeUrlResponse,
    DriveConnectFakeRequest,
    DriveConnectionStatusResponse,
    DriveFolderListingResponse,
    DriveOAuthExchangeRequest,
    OpenDriveAnalysisRequest,
    OpenDriveAnalysisResponse,
)
from domain.google_drive import DriveError
from services.errors import ServiceError
from services.export_service import build_content_disposition

if TYPE_CHECKING:
    from domain.google_drive import DriveByteSlice

router = APIRouter(prefix="/api/drive", tags=["google-drive"])

_DEFAULT_FAKE_REDIRECT_URI = "http://localhost/api/drive/oauth/callback"


def build_drive_pdf_response(byte_slice: DriveByteSlice, *, is_partial: bool) -> Response:
    """Build an RFC 9110 `200 OK` or `206 Partial Content` PDF response from `byte_slice`."""
    headers: dict[str, str] = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(len(byte_slice.data)),
        "Content-Disposition": build_content_disposition(byte_slice.filename),
    }
    if is_partial:
        headers["Content-Range"] = (
            f"bytes {byte_slice.start}-{byte_slice.end}/{byte_slice.total_size}"
        )
    return Response(
        content=byte_slice.data,
        status_code=206 if is_partial else 200,
        media_type=byte_slice.mime_type or "application/pdf",
        headers=headers,
    )


@router.get("/connection", response_model=DriveConnectionStatusResponse)
async def get_connection(
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
    state: deps.AppStateDep,
) -> DriveConnectionStatusResponse:
    """Return the caller's `(org_id, user_id)` Google Drive connection state."""
    conn = await service.get_connection_status(principal)
    return DriveConnectionStatusResponse.from_connection(conn, mode=state.google_drive_mode)


@router.post("/oauth/authorize-url", response_model=DriveAuthorizeUrlResponse)
async def create_authorize_url(
    body: DriveAuthorizeUrlRequest,
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
) -> DriveAuthorizeUrlResponse:
    """Mint a tenant- and user-bound sealed OAuth `state` and authorization URL."""
    try:
        auth_url, oauth_state = service.create_authorization_url(
            principal,
            redirect_uri=body.redirect_uri,
            code_challenge=body.code_challenge,
        )
    except DriveError as exc:
        raise to_http_error(exc) from exc
    return DriveAuthorizeUrlResponse(authorization_url=auth_url, state=oauth_state)


@router.post("/oauth/exchange", response_model=DriveConnectionStatusResponse)
async def exchange_oauth_code(
    body: DriveOAuthExchangeRequest,
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
    state: deps.AppStateDep,
) -> DriveConnectionStatusResponse:
    """Exchange an OAuth authorization code and persist sealed credentials."""
    redirect_uri = body.redirect_uri
    if (not redirect_uri or not redirect_uri.strip()) and state.google_drive_mode == "fake":
        redirect_uri = _DEFAULT_FAKE_REDIRECT_URI

    try:
        conn = await service.connect_with_code(
            principal,
            code=body.code,
            redirect_uri=redirect_uri or "",
            state=body.state,
            code_verifier=body.code_verifier,
        )
    except DriveError as exc:
        raise to_http_error(exc) from exc
    return DriveConnectionStatusResponse.from_connection(conn, mode=state.google_drive_mode)


@router.post("/connect-fake", response_model=DriveConnectionStatusResponse)
async def connect_fake(
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
    state: deps.AppStateDep,
    body: DriveConnectFakeRequest | None = Body(default=None),
) -> DriveConnectionStatusResponse:
    """One-call developer/test connection helper available only when `GOOGLE_DRIVE_MODE=fake`."""
    if state.google_drive_mode != "fake":
        raise HTTPException(
            status_code=404,
            detail="Fake Google Drive connection is only available in fake mode",
        )

    code: str | None = None
    if body is not None and body.code and body.code.strip():
        code = body.code.strip()
    else:
        email = (body.email.strip() if body and body.email else None) or principal.email
        display_name = (
            body.display_name.strip() if body and body.display_name else None
        ) or principal.display_name
        if email:
            code = f"fake-code:{email}:{display_name}" if display_name else f"fake-code:{email}"

    try:
        conn = (
            await service.connect_fake_default(principal, code=code)
            if code is not None
            else await service.connect_fake_default(principal)
        )
    except DriveError as exc:
        raise to_http_error(exc) from exc
    return DriveConnectionStatusResponse.from_connection(conn, mode=state.google_drive_mode)


@router.delete("/connection", status_code=204, response_model=None)
async def disconnect(
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
) -> None:
    """Disconnect the caller's `(org_id, user_id)` Google Drive account."""
    await service.disconnect(principal)


@router.get("/nodes", response_model=DriveFolderListingResponse)
async def list_nodes(
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
    folder_id: str = Query("root", alias="folderId"),
    page_token: str | None = Query(None, alias="pageToken"),
) -> DriveFolderListingResponse:
    """List child folders and PDFs with `.docling.json` sister pairing in `folderId`."""
    try:
        listing = await service.list_folder(
            principal,
            folder_id=folder_id,
            page_token=page_token,
        )
    except DriveError as exc:
        raise to_http_error(exc) from exc
    return DriveFolderListingResponse.from_listing(listing)


@router.post("/files/{file_id}/open-analysis", response_model=OpenDriveAnalysisResponse)
async def open_analysis(
    file_id: str,
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
    body: OpenDriveAnalysisRequest | None = Body(default=None),
) -> OpenDriveAnalysisResponse:
    """Open a Drive PDF directly into the Analysis View via its `.docling.json` sister."""
    try:
        doc, job, reused = await service.open_sister_analysis(
            principal,
            pdf_file_id=file_id,
            sister_file_id=body.sister_file_id if body is not None else None,
        )
    except (ServiceError, DriveError) as exc:
        raise to_http_error(exc) from exc
    return OpenDriveAnalysisResponse(
        document_id=doc.id,
        analysis_id=job.id,
        filename=doc.filename,
        page_count=doc.page_count,
        reused=reused,
    )


@router.get("/files/{file_id}/content")
async def stream_file_content(
    file_id: str,
    request: Request,
    principal: deps.CurrentPrincipalDep,
    service: deps.GoogleDriveServiceDep,
) -> Response:
    """Stream an RFC 9110 byte slice (`206 Partial Content`) or full stream (`200 OK`) of a PDF."""
    try:
        byte_slice, is_partial = await service.stream_pdf_slice(
            principal,
            pdf_file_id=file_id,
            range_header=request.headers.get("range"),
        )
    except DriveError as exc:
        raise to_http_error(exc) from exc
    return build_drive_pdf_response(byte_slice, is_partial=is_partial)
