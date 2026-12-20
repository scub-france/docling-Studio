"""Application service for targeted per-document shares (`document_shares`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.authorization import AuthorizationError
from domain.models import Document, DocumentShare
from domain.value_objects import DocumentShareRole
from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.ports import DocumentRepository, DocumentShareRepository

_VALID_ROLES = frozenset({r.value for r in DocumentShareRole})


class DocumentShareValidationError(ServiceError):
    """Invalid document share input or sample-document sharing refusal."""

    http_status = 400


class DocumentShareNotFoundError(ServiceError):
    """Document or share grant does not exist or is not visible."""

    http_status = 404


class DocumentShareService:
    """Use-case service for managing targeted per-document shares."""

    def __init__(
        self,
        document_repo: DocumentRepository,
        share_repo: DocumentShareRepository,
    ) -> None:
        self._document_repo = document_repo
        self._share_repo = share_repo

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
        role: str,
    ) -> DocumentShare:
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
        if clean_uid is None and clean_email is None:
            raise DocumentShareValidationError("Either userId or email is required")
        return await self._share_repo.upsert(
            DocumentShare(
                document_id=doc_id,
                org_id=scope.org_id,
                grantee_user_id=clean_uid,
                grantee_email=clean_email,
                role=role,
                granted_by_user_id=scope.user_id,
            )
        )

    async def delete_share(self, doc_id: str, share_id: str) -> None:
        await self._require_manage_access(doc_id)
        deleted = await self._share_repo.delete(doc_id, share_id)
        if not deleted:
            raise DocumentShareNotFoundError("Document share not found")
