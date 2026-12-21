"""SQLite adapter for view-only document share links (`share_links`)."""

from __future__ import annotations

import hmac
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.models import ShareLink, generate_id
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso, require_iso, to_utc_iso

if TYPE_CHECKING:
    from datetime import datetime


def _row_to_link(row) -> ShareLink:
    return ShareLink(
        id=row["id"],
        document_id=row["document_id"],
        org_id=row["org_id"],
        token_hash=row["token_hash"],
        created_by_user_id=row["created_by_user_id"],
        role=row["role"],
        expires_at=parse_iso(row["expires_at"]),
        revoked_at=parse_iso(row["revoked_at"]),
        created_at=require_iso(row["created_at"]),
    )


class SqliteShareLinkRepository:
    """SQLite implementation of `ShareLinkRepository`."""

    async def create(self, link: ShareLink) -> ShareLink:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO share_links
                       (id, document_id, org_id, token_hash, created_by_user_id, role,
                        expires_at, revoked_at, created_at)
                   VALUES (?, ?, ?, ?, ?, 'viewer', ?, NULL, ?)""",
                (
                    link.id,
                    link.document_id,
                    org_id,
                    link.token_hash,
                    link.created_by_user_id,
                    to_utc_iso(link.expires_at) if link.expires_at else None,
                    to_utc_iso(link.created_at),
                ),
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM share_links WHERE id = ?", (link.id,))
            row = await cur.fetchone()
            assert row is not None
            return _row_to_link(row)

    async def list_for_document(self, document_id: str) -> list[ShareLink]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                "SELECT * FROM share_links WHERE document_id = ? AND org_id = ? "
                "ORDER BY created_at DESC, id DESC",
                (document_id, org_id),
            )
            return [_row_to_link(r) for r in await cur.fetchall()]

    async def revoke(self, document_id: str, link_id: str, now: datetime) -> ShareLink | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            await db.execute(
                "UPDATE share_links SET revoked_at = COALESCE(revoked_at, ?) "
                "WHERE id = ? AND document_id = ? AND org_id = ?",
                (to_utc_iso(now), link_id, document_id, org_id),
            )
            # Grants obtained through the link end with it; direct grants (no
            # `share_link_id`) are untouched.
            await db.execute(
                "DELETE FROM document_shares "
                "WHERE share_link_id = ? AND document_id = ? AND org_id = ?",
                (link_id, document_id, org_id),
            )
            await db.commit()
            cur = await db.execute(
                "SELECT * FROM share_links WHERE id = ? AND document_id = ? AND org_id = ?",
                (link_id, document_id, org_id),
            )
            row = await cur.fetchone()
            return _row_to_link(row) if row else None

    async def find_redeemable(self, token_hash: str, now: datetime) -> tuple[ShareLink, str] | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cur = await db.execute(
                """SELECT sl.*, d.created_by_user_id AS doc_owner
                   FROM share_links sl
                   JOIN documents d ON d.id = sl.document_id AND d.org_id = sl.org_id
                   WHERE sl.token_hash = ? AND sl.org_id = ?
                     AND sl.revoked_at IS NULL
                     AND (sl.expires_at IS NULL OR sl.expires_at > ?)
                     AND d.deleted_at IS NULL""",
                (token_hash, org_id, to_utc_iso(now)),
            )
            row = await cur.fetchone()
        # The index lookup already matched; compare again in constant time so the
        # final decision never depends on a short-circuiting string compare.
        if row is None or not hmac.compare_digest(row["token_hash"], token_hash):
            return None
        return _row_to_link(row), row["doc_owner"] or ""

    async def grant_viewer(
        self, link: ShareLink, user_id: str, email: str | None, now: datetime
    ) -> bool:
        org_id = require_current_scope().org_id
        now_iso = to_utc_iso(now)
        expires_iso = to_utc_iso(link.expires_at) if link.expires_at else None
        async with get_connection() as db:
            cur = await db.execute(
                """SELECT id, grantee_user_id, share_link_id, expires_at
                   FROM document_shares
                   WHERE document_id = ? AND org_id = ?
                     AND (grantee_user_id = ? OR (? IS NOT NULL AND grantee_email = ?))""",
                (link.document_id, org_id, user_id, email, email),
            )
            rows = list(await cur.fetchall())

            def active(r) -> bool:
                return r["expires_at"] is None or r["expires_at"] > now_iso

            # A live direct grant (possibly editor) outranks the link: keep it.
            if any(r["share_link_id"] is None and active(r) for r in rows):
                return False
            own = next((r for r in rows if r["grantee_user_id"] == user_id), None)
            if own is not None and own["share_link_id"] == link.id:
                return False  # already redeemed: idempotent
            if own is not None:
                await db.execute(
                    """UPDATE document_shares
                       SET role = 'viewer', granted_by_user_id = ?, expires_at = ?,
                           share_link_id = ?
                       WHERE id = ? AND org_id = ?""",
                    (link.created_by_user_id, expires_iso, link.id, own["id"], org_id),
                )
            else:
                await db.execute(
                    """INSERT INTO document_shares
                           (id, document_id, org_id, grantee_user_id, grantee_email, role,
                            granted_by_user_id, created_at, expires_at, share_link_id)
                       VALUES (?, ?, ?, ?, NULL, 'viewer', ?, ?, ?, ?)""",
                    (
                        generate_id(),
                        link.document_id,
                        org_id,
                        user_id,
                        link.created_by_user_id,
                        now.isoformat(),
                        expires_iso,
                        link.id,
                    ),
                )
            await db.commit()
            return True
