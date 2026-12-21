"""Access requests: a member asks the owner of a document they cannot read for access.

Pure domain module: the `AccessRequest` entity and its status vocabulary (the
`AccessRequestRepository` port lives in `domain.ports`). Approval never grants
access by itself: the service turns an approved request into an ordinary
`DocumentShare`, so the access policy that reads `document_shares` applies
unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from domain.models import generate_id, get_utc_now

if TYPE_CHECKING:
    from datetime import datetime


class AccessRequestStatus(StrEnum):
    """Lifecycle of an access request: pending until the owner or an admin decides."""

    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"


@dataclass
class AccessRequest:
    """A request by `requester_user_id` to read `document_id` inside `org_id`."""

    id: str = field(default_factory=generate_id)
    document_id: str = ""
    org_id: str = "default"
    requester_user_id: str = ""
    message: str | None = None
    status: str = AccessRequestStatus.PENDING.value
    decided_by_user_id: str | None = None
    decided_at: datetime | None = None
    created_at: datetime = field(default_factory=get_utc_now)
    # Read-side hydration (never written): what the inbox and the requester show.
    document_filename: str | None = None
    requester_email: str | None = None
    requester_display_name: str | None = None
    granted_role: str | None = None
    granted_expires_at: datetime | None = None


@dataclass(frozen=True)
class RequestableDocument:
    """The minimal facts about a same-org document needed to decide on a request."""

    id: str
    org_id: str
    filename: str
    created_by_user_id: str
    is_sample: bool


class DuplicatePendingRequestError(Exception):
    """A pending request already exists for this (document, requester) pair."""
