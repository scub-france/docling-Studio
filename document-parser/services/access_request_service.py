"""Use cases for "Request access": ask for, list, approve, and deny access requests.

Leak rules:
- A document of another organization, an unknown id, or a trashed document
  answers the same 404 as `GET /api/documents/{id}` does today.
- Inside the active organization, a document the caller cannot read answers
  `access = "none"`: the caller knows it exists and may ask for access.
- A request id is only visible to its requester and to the people allowed to
  decide it (document owner, organization administrator); everyone else gets 404.

Approval writes an ordinary document share through `DocumentShareService`, so
the access policy (`document_shares` in `access_sql`) applies unchanged.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import TYPE_CHECKING

from domain.access_context import bind_access_scope, require_current_scope
from domain.access_requests import (
    AccessRequest,
    AccessRequestStatus,
    DuplicatePendingRequestError,
)
from domain.authorization import AccessScope, Action, AuthorizationError, Resource
from domain.models import get_utc_now
from domain.value_objects import DocumentShareRole
from services.errors import ServiceError

if TYPE_CHECKING:
    from datetime import datetime

    from domain.access_requests import RequestableDocument
    from domain.ports import AccessRequestRepository, DocumentRepository
    from services.document_share_service import DocumentShareService

logger = logging.getLogger(__name__)
# Collaboration audit trail: one structured record per request, approval, denial.
audit_logger = logging.getLogger("docling_studio.audit")

MESSAGE_MAX_CHARS = 1000
DEFAULT_RATE_LIMIT = 10
DEFAULT_RATE_WINDOW = timedelta(hours=1)
_VALID_ROLES = frozenset({r.value for r in DocumentShareRole})


class AccessRequestNotFoundError(ServiceError):
    """Document or request does not exist, or is not visible to the caller."""

    http_status = 404


class AccessRequestConflictError(ServiceError):
    """Already readable, already pending, or already decided."""

    http_status = 409


class AccessRequestRateLimitedError(ServiceError):
    """The caller created too many access requests in the rate window."""

    http_status = 429


class AccessRequestValidationError(ServiceError):
    """Invalid role or message."""

    http_status = 400


@dataclass(frozen=True)
class DocumentAccessStatus:
    """What the no-access screen needs: can the caller read it, may they ask, did they ask."""

    document_id: str
    access: str  # "granted" | "none"
    can_request: bool
    request: AccessRequest | None


def _is_org_admin(scope: AccessScope) -> bool:
    return (
        scope.auth_mode == "disabled"
        or scope.can(Action.MANAGE, Resource.ORG)
        or scope.can(Action.MANAGE, Resource.PLATFORM)
    )


def _require_human(scope: AccessScope) -> None:
    if scope.api_key_id is not None:
        raise AuthorizationError("API keys cannot request or decide document access.")


def _audit(event: str, request: AccessRequest, scope: AccessScope, **extra: object) -> None:
    audit_logger.info(
        "%s request=%s document=%s org=%s requester=%s actor=%s %s",
        event,
        request.id,
        request.document_id,
        request.org_id,
        request.requester_user_id,
        scope.user_id,
        " ".join(f"{k}={v}" for k, v in extra.items()),
        extra={
            "audit_event": event,
            "access_request_id": request.id,
            "document_id": request.document_id,
            "org_id": request.org_id,
            "requester_user_id": request.requester_user_id,
            "actor_user_id": scope.user_id,
            **{f"audit_{k}": v for k, v in extra.items()},
        },
    )


class AccessRequestService:
    """Application service over `access_requests` and the existing share service."""

    def __init__(
        self,
        *,
        request_repo: AccessRequestRepository,
        document_repo: DocumentRepository,
        share_service: DocumentShareService,
        rate_limit: int = DEFAULT_RATE_LIMIT,
        rate_window: timedelta = DEFAULT_RATE_WINDOW,
    ) -> None:
        self._requests = request_repo
        self._documents = document_repo
        self._shares = share_service
        self._rate_limit = rate_limit
        self._rate_window = rate_window

    # -- requester side ---------------------------------------------------

    async def _requestable(self, document_id: str) -> RequestableDocument:
        doc = await self._requests.find_requestable_document(document_id)
        if doc is None:
            # Same answer as the document routes: no cross-org existence leak.
            raise AccessRequestNotFoundError("Document not found")
        return doc

    async def _can_read(self, scope: AccessScope, document_id: str) -> bool:
        # A workspace pin narrows what the caller browses, not what they may read.
        with bind_access_scope(replace(scope, workspace_id=None)):
            return await self._documents.find_by_id(document_id) is not None

    async def document_status(self, document_id: str) -> DocumentAccessStatus:
        scope = require_current_scope()
        _require_human(scope)
        await self._requestable(document_id)
        if await self._can_read(scope, document_id):
            return DocumentAccessStatus(document_id, "granted", False, None)
        latest = await self._requests.latest_for_requester(document_id, scope.user_id)
        can_request = latest is None or latest.status != AccessRequestStatus.PENDING.value
        return DocumentAccessStatus(document_id, "none", can_request, latest)

    async def create_request(self, document_id: str, message: str | None) -> AccessRequest:
        scope = require_current_scope()
        _require_human(scope)
        clean_message = message.strip() if message and message.strip() else None
        if clean_message is not None and len(clean_message) > MESSAGE_MAX_CHARS:
            raise AccessRequestValidationError(
                f"Message is limited to {MESSAGE_MAX_CHARS} characters"
            )
        await self._requestable(document_id)
        if await self._can_read(scope, document_id):
            raise AccessRequestConflictError("You already have access to this document")
        if await self._requests.find_pending(document_id, scope.user_id) is not None:
            raise AccessRequestConflictError("An access request is already pending")
        since = get_utc_now() - self._rate_window
        if await self._requests.count_created_since(scope.user_id, since) >= self._rate_limit:
            raise AccessRequestRateLimitedError(
                "Too many access requests; try again later",
            )
        try:
            created = await self._requests.create(
                AccessRequest(
                    document_id=document_id,
                    org_id=scope.org_id,
                    requester_user_id=scope.user_id,
                    message=clean_message,
                )
            )
        except DuplicatePendingRequestError as exc:
            raise AccessRequestConflictError("An access request is already pending") from exc
        _audit("access_request.created", created, scope)
        return created

    async def list_mine(self) -> list[AccessRequest]:
        scope = require_current_scope()
        _require_human(scope)
        return await self._requests.list_for_requester(scope.user_id)

    # -- approver side ----------------------------------------------------

    async def list_inbox(self) -> list[AccessRequest]:
        scope = require_current_scope()
        _require_human(scope)
        return await self._requests.list_pending_for_approver(
            scope.user_id, all_documents=_is_org_admin(scope)
        )

    async def _decidable(self, request_id: str) -> AccessRequest:
        scope = require_current_scope()
        _require_human(scope)
        request = await self._requests.get(request_id)
        if request is None:
            raise AccessRequestNotFoundError("Access request not found")
        doc = await self._requests.find_requestable_document(request.document_id)
        allowed = doc is not None and (
            _is_org_admin(scope) or doc.created_by_user_id == scope.user_id
        )
        if not allowed:
            # The requester (or any other member) cannot probe someone else's decision.
            raise AccessRequestNotFoundError("Access request not found")
        if request.status != AccessRequestStatus.PENDING.value:
            raise AccessRequestConflictError(f"Access request is already {request.status}")
        return request

    async def approve(
        self, request_id: str, role: str, expires_at: datetime | None = None
    ) -> AccessRequest:
        """Grant `role` through the share service; `expires_at` follows share expiry rules
        (must be in the future; `None` never expires)."""
        if role not in _VALID_ROLES:
            raise AccessRequestValidationError(f"Invalid document share role: {role!r}")
        scope = require_current_scope()
        request = await self._decidable(request_id)
        # The normal share path: same validation, same policy, same table.
        # `set_expiry=True`: an old, expired grant for the requester gets this expiry too.
        share = await self._shares.upsert_share(
            request.document_id,
            user_id=request.requester_user_id,
            role=role,
            expires_at=expires_at,
            set_expiry=True,
        )
        decided = await self._requests.decide(
            request_id,
            status=AccessRequestStatus.APPROVED.value,
            decided_by_user_id=scope.user_id,
            decided_at=get_utc_now(),
            granted_role=role,
            granted_expires_at=share.expires_at,
        )
        if not decided:
            raise AccessRequestConflictError("Access request was decided concurrently")
        updated = await self._requests.get(request_id)
        assert updated is not None
        _audit(
            "access_request.approved",
            updated,
            scope,
            role=role,
            expires_at=share.expires_at.isoformat() if share.expires_at else None,
        )
        return updated

    async def deny(self, request_id: str) -> AccessRequest:
        scope = require_current_scope()
        await self._decidable(request_id)
        decided = await self._requests.decide(
            request_id,
            status=AccessRequestStatus.DENIED.value,
            decided_by_user_id=scope.user_id,
            decided_at=get_utc_now(),
            granted_role=None,
        )
        if not decided:
            raise AccessRequestConflictError("Access request was decided concurrently")
        updated = await self._requests.get(request_id)
        assert updated is not None
        _audit("access_request.denied", updated, scope)
        return updated
