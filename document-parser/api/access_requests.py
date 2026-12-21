""" "Request access" API router (`/api/access-requests/*`).

The document id travels in the body or as `{requested_doc_id}`, never as
`{doc_id}`: the access middleware resolves `{doc_id}` routes against what the
caller can read and answers 404 before the handler runs, which is exactly what
a caller without access needs to get past. Cross-org isolation is enforced by
the service and repository instead (same 404 for another org's ids).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import Field

from api import deps
from api.schemas import _CamelModel
from services.access_request_service import MESSAGE_MAX_CHARS, AccessRequestService

if TYPE_CHECKING:
    from domain.access_requests import AccessRequest

router = APIRouter(prefix="/api/access-requests", tags=["access-requests"])


def get_access_request_service(state: deps.AppStateDep) -> AccessRequestService:
    return deps.require(state.access_request_service, detail="Access request service not available")


AccessRequestServiceDep = Annotated[AccessRequestService, Depends(get_access_request_service)]


class AccessRequestCreateRequest(_CamelModel):
    """Body of `POST /api/access-requests`."""

    document_id: str = Field(min_length=1, max_length=200)
    message: str | None = Field(default=None, max_length=MESSAGE_MAX_CHARS)


class AccessRequestApproveRequest(_CamelModel):
    """Body of `POST /api/access-requests/{request_id}/approve`."""

    role: Literal["viewer", "editor"] = "viewer"
    # ISO 8601, strictly in the future (same rule as share expiry); omitted/null never expires.
    expires_at: datetime | None = None


class AccessRequestResponse(_CamelModel):
    """An access request as its requester or an approver sees it."""

    id: str
    document_id: str
    # Withheld from the requester until approved: asking does not reveal the title.
    document_filename: str | None = None
    requester_user_id: str
    requester_email: str | None = None
    requester_display_name: str | None = None
    message: str | None = None
    status: Literal["pending", "approved", "denied"]
    granted_role: Literal["viewer", "editor"] | None = None
    granted_expires_at: str | None = None
    decided_at: str | None = None
    created_at: str


class DocumentAccessStatusResponse(_CamelModel):
    """`access = "none"` is the in-org "no access" answer; another org gets 404."""

    document_id: str
    access: Literal["granted", "none"]
    can_request: bool
    request: AccessRequestResponse | None = None


def _to_response(req: AccessRequest, *, for_requester: bool = False) -> AccessRequestResponse:
    show_title = not for_requester or req.status == "approved"
    return AccessRequestResponse(
        id=req.id,
        document_id=req.document_id,
        document_filename=req.document_filename if show_title else None,
        requester_user_id=req.requester_user_id,
        requester_email=None if for_requester else req.requester_email,
        requester_display_name=None if for_requester else req.requester_display_name,
        message=req.message,
        status=req.status,  # type: ignore[arg-type]
        granted_role=req.granted_role,  # type: ignore[arg-type]
        granted_expires_at=req.granted_expires_at.isoformat() if req.granted_expires_at else None,
        decided_at=req.decided_at.isoformat() if req.decided_at else None,
        created_at=req.created_at.isoformat(),
    )


@router.get(
    "/documents/{requested_doc_id}/status",
    response_model=DocumentAccessStatusResponse,
)
async def get_document_access_status(
    requested_doc_id: str,
    service: AccessRequestServiceDep,
) -> DocumentAccessStatusResponse:
    """Tell an in-org caller whether they can read a document, and their latest request."""
    status = await service.document_status(requested_doc_id)
    return DocumentAccessStatusResponse(
        document_id=status.document_id,
        access=status.access,  # type: ignore[arg-type]
        can_request=status.can_request,
        request=_to_response(status.request, for_requester=True) if status.request else None,
    )


@router.post("", response_model=AccessRequestResponse, status_code=201)
async def create_access_request(
    body: AccessRequestCreateRequest,
    service: AccessRequestServiceDep,
) -> AccessRequestResponse:
    """Ask the owner of a document you cannot read for access (one pending per document)."""
    created = await service.create_request(body.document_id, body.message)
    return _to_response(created, for_requester=True)


@router.get("/mine", response_model=list[AccessRequestResponse])
async def list_my_access_requests(
    service: AccessRequestServiceDep,
) -> list[AccessRequestResponse]:
    """The caller's own access requests in the active organization, newest first."""
    return [_to_response(r, for_requester=True) for r in await service.list_mine()]


@router.get("/inbox", response_model=list[AccessRequestResponse])
async def list_access_request_inbox(
    service: AccessRequestServiceDep,
) -> list[AccessRequestResponse]:
    """Pending requests on documents the caller owns (every document for org admins)."""
    return [_to_response(r) for r in await service.list_inbox()]


@router.post("/{request_id}/approve", response_model=AccessRequestResponse)
async def approve_access_request(
    request_id: str,
    body: AccessRequestApproveRequest,
    service: AccessRequestServiceDep,
) -> AccessRequestResponse:
    """Approve a pending request: grants a normal document share with `role`."""
    return _to_response(await service.approve(request_id, body.role, body.expires_at))


@router.post("/{request_id}/deny", response_model=AccessRequestResponse)
async def deny_access_request(
    request_id: str,
    service: AccessRequestServiceDep,
) -> AccessRequestResponse:
    """Deny a pending request; no share is created."""
    return _to_response(await service.deny(request_id))
