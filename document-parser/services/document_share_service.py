"""Application service for targeted per-document shares (`document_shares`)."""

from __future__ import annotations

from datetime import UTC
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.authorization import AuthorizationError
from domain.models import Document, DocumentShare, get_utc_now
from domain.value_objects import DocumentShareRole
from services.errors import ServiceError

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from domain.ports import DocumentRepository, DocumentShareRepository, GroupRepository

_VALID_ROLES = frozenset({r.value for r in DocumentShareRole})


class DocumentShareValidationError(ServiceError):
    """Invalid document share input or sample-document sharing refusal."""

    http_status = 400


class DocumentShareExpiryError(ServiceError):
    """Share expiry is not strictly in the future."""

    http_status = 422


class DocumentShareNotFoundError(ServiceError):
    """Document or share grant does not exist or is not visible."""

    http_status = 404


class DocumentShareService:
    """Use-case service for managing targeted per-document shares."""

    def __init__(
        self,
        document_repo: DocumentRepository,
        share_repo: DocumentShareRepository,
        clock: Callable[[], datetime] = get_utc_now,
        *,
        group_repo: GroupRepository | None = None,
    ) -> None:
        self._document_repo = document_repo
        self._share_repo = share_repo
        self._clock = clock
        self._group_repo = group_repo

    def now(self) -> datetime:
        """Current UTC time as seen by this service (injectable for tests)."""
        return self._clock()

    async def _require_manage_access(self, doc_id: str) -> Document:
        scope = require_current_scope()
        doc = await self._document_repo.find_by_id(doc_id)
        if doc is None:
            raise DocumentShareNotFoundError("Document not found")
        if not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner, workspace administrator, or organization administrator "
                "can manage document access."
            )
        return doc

    async def list_shares(self, doc_id: str) -> list[DocumentShare]:
        await self._require_manage_access(doc_id)
        return await self._share_repo.list_for_document(doc_id)

    async def upsert_share(
        self,
        doc_id: str,
        *,
        user_id: str | None = None,
        email: str | None = None,
        group_id: str | None = None,
        role: str,
        expires_at: datetime | None = None,
        set_expiry: bool = True,
    ) -> DocumentShare:
        """Create or update a share; `expires_at=None` means the grant never expires.

        With `set_expiry=False` an existing grant keeps its current expiry (a new
        grant never expires); otherwise its expiry becomes `expires_at`.
        """
        scope = require_current_scope()
        doc = await self._require_manage_access(doc_id)
        if doc.is_sample:
            raise DocumentShareValidationError(
                "The shared sample document cannot have targeted shares."
            )
        if role not in _VALID_ROLES:
            raise DocumentShareValidationError(f"Invalid document share role: {role!r}")
        clean_uid = user_id.strip() if user_id and user_id.strip() else None
        clean_email = email.strip().lower() if email and email.strip() else None
        clean_group = group_id.strip() if group_id and group_id.strip() else None
        if clean_group is not None:
            if clean_uid is not None or clean_email is not None:
                raise DocumentShareValidationError(
                    "A share targets either a user (userId/email) or a group (groupId), not both"
                )
            if (
                self._group_repo is not None
                and await self._group_repo.find_by_id(clean_group) is None
            ):
                raise DocumentShareNotFoundError("Group not found")
        elif clean_uid is None and clean_email is None:
            raise DocumentShareValidationError("Either userId, email, or groupId is required")
        if not set_expiry:
            expires_at = None
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= self._clock():
                raise DocumentShareExpiryError("expiresAt must be in the future")
        try:
            return await self._share_repo.upsert(
                DocumentShare(
                    document_id=doc_id,
                    org_id=scope.org_id,
                    grantee_user_id=clean_uid,
                    grantee_email=clean_email,
                    grantee_group_id=clean_group,
                    role=role,
                    granted_by_user_id=scope.user_id,
                    expires_at=expires_at,
                ),
                set_expiry=set_expiry,
            )
        except LookupError as exc:
            raise DocumentShareNotFoundError("Group not found") from exc

    async def delete_share(self, doc_id: str, share_id: str) -> None:
        await self._require_manage_access(doc_id)
        deleted = await self._share_repo.delete(doc_id, share_id)
        if not deleted:
            raise DocumentShareNotFoundError("Document share not found")
