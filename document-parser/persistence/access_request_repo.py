"""SQLite adapter for `access_requests` (request access to a document you cannot read).

Every query is pinned to the active scope's `org_id`, so a request id or a
document id from another organization behaves exactly like an unknown id.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.access_requests import (
    AccessRequest,
    AccessRequestStatus,
    DuplicatePendingRequestError,
    RequestableDocument,
)
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso, require_iso

if TYPE_CHECKING:
    from datetime import datetime

_HYDRATE_SELECT = """
SELECT ar.*,
       d.filename AS document_filename,
       (
           SELECT om.email FROM org_members om
           WHERE om.org_id = ar.org_id AND om.user_id = ar.requester_user_id
           LIMIT 1
       ) AS requester_email,
       (
           SELECT om.display_name FROM org_members om
           WHERE om.org_id = ar.org_id AND om.user_id = ar.requester_user_id
           LIMIT 1
       ) AS requester_display_name
FROM access_requests ar
JOIN documents d ON d.id = ar.document_id AND d.org_id = ar.org_id
"""


def _row_to_request(row) -> AccessRequest:
    return AccessRequest(
        id=row["id"],
        document_id=row["document_id"],
        org_id=row["org_id"],
        requester_user_id=row["requester_user_id"],
        message=row["message"],
        status=row["status"],
        decided_by_user_id=row["decided_by_user_id"],
        decided_at=parse_iso(row["decided_at"]),
        created_at=require_iso(row["created_at"]),
        document_filename=row["document_filename"],
        requester_email=row["requester_email"],
        requester_display_name=row["requester_display_name"],
        granted_role=row["granted_role"],
        granted_expires_at=parse_iso(row["granted_expires_at"]),
    )


class SqliteAccessRequestRepository:
    """SQLite implementation of `domain.access_requests.AccessRequestRepository`."""

    async def find_requestable_document(self, document_id: str) -> RequestableDocument | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "SELECT id, org_id, filename, created_by_user_id, is_sample FROM documents "
                "WHERE id = ? AND org_id = ? AND deleted_at IS NULL",
                (document_id, org_id),
            )
            row = await cur.fetchone()
        if row is None:
            return None
        return RequestableDocument(
            id=row["id"],
            org_id=row["org_id"],
            filename=row["filename"],
            created_by_user_id=row["created_by_user_id"],
            is_sample=bool(row["is_sample"]),
        )

    async def create(self, request: AccessRequest) -> AccessRequest:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            try:
                await db.execute(
                    """INSERT INTO access_requests
                           (id, document_id, org_id, requester_user_id, message, status,
                            created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        request.id,
                        request.document_id,
                        org_id,
                        request.requester_user_id,
                        request.message,
                        AccessRequestStatus.PENDING.value,
                        request.created_at.isoformat(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicatePendingRequestError(str(exc)) from exc
            await db.commit()
        created = await self.get(request.id)
        assert created is not None
        return created

    async def get(self, request_id: str) -> AccessRequest | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ar.id = ? AND ar.org_id = ?",
                (request_id, org_id),
            )
            row = await cur.fetchone()
        return _row_to_request(row) if row else None

    async def find_pending(self, document_id: str, requester_user_id: str) -> AccessRequest | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ar.document_id = ? AND ar.org_id = ? "
                "AND ar.requester_user_id = ? AND ar.status = 'pending'",
                (document_id, org_id, requester_user_id),
            )
            row = await cur.fetchone()
        return _row_to_request(row) if row else None

    async def latest_for_requester(
        self, document_id: str, requester_user_id: str
    ) -> AccessRequest | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ar.document_id = ? AND ar.org_id = ? "
                "AND ar.requester_user_id = ? ORDER BY ar.created_at DESC, ar.id DESC LIMIT 1",
                (document_id, org_id, requester_user_id),
            )
            row = await cur.fetchone()
        return _row_to_request(row) if row else None

    async def count_created_since(self, requester_user_id: str, since: datetime) -> int:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "SELECT COUNT(*) AS n FROM access_requests "
                "WHERE org_id = ? AND requester_user_id = ? AND created_at >= ?",
                (org_id, requester_user_id, since.isoformat()),
            )
            row = await cur.fetchone()
        return int(row["n"]) if row else 0

    async def list_for_requester(self, requester_user_id: str) -> list[AccessRequest]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ar.org_id = ? AND ar.requester_user_id = ? "
                "AND d.deleted_at IS NULL ORDER BY ar.created_at DESC, ar.id DESC LIMIT 200",
                (org_id, requester_user_id),
            )
            rows = await cur.fetchall()
        return [_row_to_request(r) for r in rows]

    async def list_pending_for_approver(
        self, approver_user_id: str, *, all_documents: bool
    ) -> list[AccessRequest]:
        org_id = require_current_scope().org_id
        owner_clause = "" if all_documents else "AND d.created_by_user_id = ? "
        params: tuple[object, ...] = (org_id,) if all_documents else (org_id, approver_user_id)
        async with get_connection() as db:
            cur = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ar.org_id = ? AND ar.status = 'pending' "
                f"AND d.deleted_at IS NULL {owner_clause}"
                "ORDER BY ar.created_at ASC, ar.id ASC LIMIT 500",
                params,
            )
            rows = await cur.fetchall()
        return [_row_to_request(r) for r in rows]

    async def decide(
        self,
        request_id: str,
        *,
        status: str,
        decided_by_user_id: str,
        decided_at: datetime,
        granted_role: str | None,
        granted_expires_at: datetime | None = None,
    ) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "UPDATE access_requests "
                "SET status = ?, decided_by_user_id = ?, decided_at = ?, granted_role = ?, "
                "granted_expires_at = ? "
                "WHERE id = ? AND org_id = ? AND status = 'pending'",
                (
                    status,
                    decided_by_user_id,
                    decided_at.isoformat(),
                    granted_role,
                    granted_expires_at.isoformat() if granted_expires_at else None,
                    request_id,
                    org_id,
                ),
            )
            await db.commit()
            return cur.rowcount > 0
