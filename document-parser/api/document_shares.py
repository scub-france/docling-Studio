"""Targeted per-document sharing API router (`/api/documents/{doc_id}/shares`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter

from api import deps  # noqa: TC001
from api.schemas import DocumentShareResponse, DocumentShareUpsertRequest

if TYPE_CHECKING:
    from datetime import datetime

    from domain.models import DocumentShare

router = APIRouter(prefix="/api/documents", tags=["document-shares"])


def _to_share_response(share: DocumentShare, now: datetime) -> DocumentShareResponse:
    return DocumentShareResponse(
        id=share.id,
        document_id=share.document_id,
        user_id=share.grantee_user_id,
        email=share.email,
        display_name=share.display_name,
        role=share.role,  # type: ignore[arg-type]
        granted_by_user_id=share.granted_by_user_id,
        created_at=share.created_at.isoformat(),
        expires_at=share.expires_at.isoformat() if share.expires_at else None,
        expired=share.is_expired(now),
        grantee_type=share.grantee_type,  # type: ignore[arg-type]
        group_id=share.grantee_group_id,
        group_name=share.group_name,
    )


@router.get("/{doc_id}/shares", response_model=list[DocumentShareResponse])
async def list_document_shares(
    doc_id: str,
    service: deps.DocumentShareServiceDep,
) -> list[DocumentShareResponse]:
    """List explicit share grants for a document."""
    shares = await service.list_shares(doc_id)
    now = service.now()
    return [_to_share_response(s, now) for s in shares]


@router.post("/{doc_id}/shares", response_model=DocumentShareResponse, status_code=201)
async def upsert_document_share(
    doc_id: str,
    body: DocumentShareUpsertRequest,
    service: deps.DocumentShareServiceDep,
) -> DocumentShareResponse:
    """Grant or update a per-document share by user ID, case-insensitive email, or group."""
    share = await service.upsert_share(
        doc_id,
        user_id=body.user_id,
        email=body.email,
        group_id=body.group_id,
        role=body.role,
        expires_at=body.expires_at,
        set_expiry="expires_at" in body.model_fields_set,
    )
    return _to_share_response(share, service.now())


@router.delete("/{doc_id}/shares/{share_id}", status_code=204, response_model=None)
async def delete_document_share(
    doc_id: str,
    share_id: str,
    service: deps.DocumentShareServiceDep,
) -> None:
    """Revoke a per-document share grant."""
    await service.delete_share(doc_id, share_id)
