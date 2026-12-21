"""View-only document share links.

- `/api/documents/{doc_id}/share-links`: owners and org admins create, list and
  revoke links (same rule as managing `document_shares`).
- `POST /api/share-links/redeem`: a signed-in user exchanges a token for viewer
  access to the document. Anonymous access is not supported.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter

from api import deps  # noqa: TC001
from api.schemas import (
    ShareLinkCreateRequest,
    ShareLinkRedeemRequest,
    ShareLinkRedeemResponse,
    ShareLinkResponse,
)

if TYPE_CHECKING:
    from datetime import datetime

    from domain.models import ShareLink

router = APIRouter(prefix="/api", tags=["share-links"])


def _to_response(link: ShareLink, now: datetime, token: str | None = None) -> ShareLinkResponse:
    return ShareLinkResponse(
        id=link.id,
        document_id=link.document_id,
        role="viewer",
        created_by_user_id=link.created_by_user_id,
        created_at=link.created_at.isoformat(),
        expires_at=link.expires_at.isoformat() if link.expires_at else None,
        revoked_at=link.revoked_at.isoformat() if link.revoked_at else None,
        expired=link.is_expired(now),
        revoked=link.is_revoked,
        active=link.is_active(now),
        token=token,
    )


@router.get("/documents/{doc_id}/share-links", response_model=list[ShareLinkResponse])
async def list_share_links(
    doc_id: str,
    service: deps.ShareLinkServiceDep,
) -> list[ShareLinkResponse]:
    """List a document's share links (tokens are never returned here)."""
    links = await service.list_links(doc_id)
    now = service.now()
    return [_to_response(link, now) for link in links]


@router.post("/documents/{doc_id}/share-links", response_model=ShareLinkResponse, status_code=201)
async def create_share_link(
    doc_id: str,
    body: ShareLinkCreateRequest,
    service: deps.ShareLinkServiceDep,
) -> ShareLinkResponse:
    """Create a view-only link. The response carries the token, shown only this once."""
    created = await service.create_link(doc_id, expires_at=body.expires_at)
    return _to_response(created.link, service.now(), token=created.token)


@router.delete("/documents/{doc_id}/share-links/{link_id}", status_code=204, response_model=None)
async def revoke_share_link(
    doc_id: str,
    link_id: str,
    service: deps.ShareLinkServiceDep,
) -> None:
    """Revoke a link; the viewer grants it gave end with it."""
    await service.revoke_link(doc_id, link_id)


@router.post("/share-links/redeem", response_model=ShareLinkRedeemResponse)
async def redeem_share_link(
    body: ShareLinkRedeemRequest,
    service: deps.ShareLinkServiceDep,
) -> ShareLinkRedeemResponse:
    """Grant the signed-in caller viewer access through a link token.

    Unknown, expired and revoked tokens all answer the same 404.
    """
    document_id = await service.redeem(body.token)
    return ShareLinkRedeemResponse(document_id=document_id)
