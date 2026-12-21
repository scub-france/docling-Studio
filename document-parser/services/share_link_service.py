"""Application service for view-only document share links (`share_links`).

A link carries a random token (256 bits, `secrets.token_urlsafe`); only its
SHA-256 is stored and the plaintext is returned once, at creation. Redeeming a
link needs a signed-in user: it writes a viewer `document_shares` grant tied to
the link, so the existing access policy decides what the user may do, the link's
expiry carries over to the grant (#534's active-share filter), and revoking the
link deletes the grants it gave.
"""

from __future__ import annotations

import hashlib
import secrets
from collections import deque
from dataclasses import dataclass
from datetime import UTC, timedelta
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.authorization import AuthorizationError
from domain.models import ShareLink, get_utc_now
from services.errors import ServiceError

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from domain.models import Document
    from domain.ports import DocumentRepository, ShareLinkRepository

TOKEN_PREFIX = "dsl_"
# 32 random bytes = 256 bits, well above the 128-bit floor.
_TOKEN_BYTES = 32
# Failed redemptions allowed per user inside the window before answering 429.
MAX_FAILED_REDEMPTIONS = 10
FAILED_REDEMPTION_WINDOW = timedelta(minutes=15)


def generate_token() -> str:
    """Return a fresh plaintext share-link token."""
    return TOKEN_PREFIX + secrets.token_urlsafe(_TOKEN_BYTES)


def hash_token(token: str) -> str:
    """SHA-256 hex digest of `token` — the only form that is stored."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ShareLinkValidationError(ServiceError):
    """Invalid share-link input (sample document, past expiry)."""

    http_status = 422


class ShareLinkNotFoundError(ServiceError):
    """Unknown, expired or revoked link, or an invisible document.

    Redemption raises it with one fixed message for every case so a token
    cannot be probed.
    """

    http_status = 404


class ShareLinkRateLimitError(ServiceError):
    """Too many failed redemptions by one user."""

    http_status = 429


@dataclass(frozen=True)
class CreatedShareLink:
    """A new link and its plaintext token, which is never available again."""

    link: ShareLink
    token: str


class ShareLinkService:
    """Use-case service for creating, listing, revoking and redeeming share links."""

    def __init__(
        self,
        document_repo: DocumentRepository,
        link_repo: ShareLinkRepository,
        clock: Callable[[], datetime] = get_utc_now,
    ) -> None:
        self._document_repo = document_repo
        self._link_repo = link_repo
        self._clock = clock
        self._failures: dict[str, deque[datetime]] = {}

    def now(self) -> datetime:
        """Current UTC time as seen by this service (injectable for tests)."""
        return self._clock()

    async def _require_manage_access(self, doc_id: str) -> Document:
        # Same rule as managing `document_shares`.
        scope = require_current_scope()
        doc = await self._document_repo.find_by_id(doc_id)
        if doc is None:
            raise ShareLinkNotFoundError("Document not found")
        if not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner, workspace administrator, or organization administrator "
                "can manage document access."
            )
        return doc

    async def create_link(
        self, doc_id: str, *, expires_at: datetime | None = None
    ) -> CreatedShareLink:
        scope = require_current_scope()
        doc = await self._require_manage_access(doc_id)
        if doc.is_sample:
            raise ShareLinkValidationError("The shared sample document cannot have share links.")
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= self._clock():
                raise ShareLinkValidationError("expiresAt must be in the future")
        token = generate_token()
        link = await self._link_repo.create(
            ShareLink(
                document_id=doc_id,
                org_id=scope.org_id,
                token_hash=hash_token(token),
                created_by_user_id=scope.user_id,
                expires_at=expires_at,
                created_at=self._clock(),
            )
        )
        return CreatedShareLink(link=link, token=token)

    async def list_links(self, doc_id: str) -> list[ShareLink]:
        await self._require_manage_access(doc_id)
        return await self._link_repo.list_for_document(doc_id)

    async def revoke_link(self, doc_id: str, link_id: str) -> ShareLink:
        await self._require_manage_access(doc_id)
        link = await self._link_repo.revoke(doc_id, link_id, self._clock())
        if link is None:
            raise ShareLinkNotFoundError("Share link not found")
        return link

    async def redeem(self, token: str) -> str:
        """Grant the signed-in caller viewer access through `token`; return the document ID.

        Idempotent. Unknown, expired and revoked tokens all raise the same
        `ShareLinkNotFoundError`.
        """
        scope = require_current_scope()
        if scope.api_key_id is not None or scope.auth_mode == "disabled" or not scope.user_id:
            raise AuthorizationError("Share links can only be redeemed by a signed-in user.")
        now = self._clock()
        self._check_rate_limit(scope.user_id, now)
        found = await self._link_repo.find_redeemable(hash_token(token.strip()), now)
        if found is None:
            self._record_failure(scope.user_id, now)
            raise ShareLinkNotFoundError("Share link not found")
        link, owner_user_id = found
        if owner_user_id != scope.user_id:
            email = scope.email.strip().lower() if scope.email and scope.email.strip() else None
            await self._link_repo.grant_viewer(link, scope.user_id, email, now)
        return link.document_id

    def _recent_failures(self, user_id: str, now: datetime) -> deque[datetime]:
        failures = self._failures.setdefault(user_id, deque())
        cutoff = now - FAILED_REDEMPTION_WINDOW
        while failures and failures[0] <= cutoff:
            failures.popleft()
        return failures

    def _check_rate_limit(self, user_id: str, now: datetime) -> None:
        if len(self._recent_failures(user_id, now)) >= MAX_FAILED_REDEMPTIONS:
            raise ShareLinkRateLimitError("Too many share link attempts. Try again later.")

    def _record_failure(self, user_id: str, now: datetime) -> None:
        self._recent_failures(user_id, now).append(now)
