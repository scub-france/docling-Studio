"""SQLite adapter for targeted per-document shares (`document_shares`, `document_group_shares`)."""

from __future__ import annotations

from domain.access_context import require_current_scope
from domain.models import DocumentShare
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso, require_iso, to_utc_iso


def _row_to_share(row) -> DocumentShare:
    keys = set(row.keys())
    member_name = row["member_display_name"] if "member_display_name" in keys else None
    member_email = row["member_email"] if "member_email" in keys else None
    return DocumentShare(
        id=row["id"],
        document_id=row["document_id"],
        org_id=row["org_id"],
        grantee_user_id=row["grantee_user_id"],
        grantee_email=row["grantee_email"],
        role=row["role"],
        granted_by_user_id=row["granted_by_user_id"],
        created_at=require_iso(row["created_at"]),
        display_name=member_name,
        email=row["grantee_email"] or member_email,
        expires_at=parse_iso(row["expires_at"]) if "expires_at" in keys else None,
    )


_HYDRATE_SELECT = """
SELECT ds.*,
       (
           SELECT om.display_name
           FROM org_members om
           WHERE om.org_id = ds.org_id
             AND (
                 (ds.grantee_user_id IS NOT NULL AND om.user_id = ds.grantee_user_id)
                 OR (
                     ds.grantee_user_id IS NULL
                     AND ds.grantee_email IS NOT NULL
                     AND om.email IS NOT NULL
                     AND lower(trim(om.email)) = lower(trim(ds.grantee_email))
                 )
             )
           ORDER BY om.last_seen_at DESC, om.user_id DESC
           LIMIT 1
       ) AS member_display_name,
       (
           SELECT om.email
           FROM org_members om
           WHERE om.org_id = ds.org_id
             AND (
                 (ds.grantee_user_id IS NOT NULL AND om.user_id = ds.grantee_user_id)
                 OR (
                     ds.grantee_user_id IS NULL
                     AND ds.grantee_email IS NOT NULL
                     AND om.email IS NOT NULL
                     AND lower(trim(om.email)) = lower(trim(ds.grantee_email))
                 )
             )
           ORDER BY om.last_seen_at DESC, om.user_id DESC
           LIMIT 1
       ) AS member_email
FROM document_shares ds
"""


_GROUP_HYDRATE_SELECT = (
    "SELECT dgs.*, g.name AS group_name FROM document_group_shares dgs "
    "JOIN groups g ON g.id = dgs.group_id AND g.org_id = dgs.org_id"
)


def _row_to_group_share(row) -> DocumentShare:
    return DocumentShare(
        id=row["id"],
        document_id=row["document_id"],
        org_id=row["org_id"],
        role=row["role"],
        granted_by_user_id=row["granted_by_user_id"],
        created_at=require_iso(row["created_at"]),
        display_name=row["group_name"],
        grantee_group_id=row["group_id"],
        group_name=row["group_name"],
        expires_at=parse_iso(row["expires_at"]),
    )


async def _resolve_org_member_user_id(db, org_id: str, email: str) -> str | None:
    cur = await db.execute(
        "SELECT user_id FROM org_members "
        "WHERE org_id = ? AND email IS NOT NULL AND lower(trim(email)) = ? "
        "ORDER BY last_seen_at DESC, user_id DESC LIMIT 1",
        (org_id, email),
    )
    row = await cur.fetchone()
    return row["user_id"] if row else None


class SqliteDocumentShareRepository:
    """SQLite implementation of `DocumentShareRepository`."""

    async def list_for_document(self, document_id: str) -> list[DocumentShare]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            backfill = await db.execute(
                """UPDATE document_shares
                   SET grantee_user_id = (
                       SELECT om.user_id
                       FROM org_members om
                       WHERE om.org_id = document_shares.org_id
                         AND om.email IS NOT NULL
                         AND lower(trim(om.email)) = lower(trim(document_shares.grantee_email))
                       ORDER BY om.last_seen_at DESC, om.user_id DESC
                       LIMIT 1
                   )
                   WHERE document_id = ?
                     AND org_id = ?
                     AND grantee_user_id IS NULL
                     AND grantee_email IS NOT NULL
                     AND EXISTS (
                         SELECT 1 FROM org_members om
                         WHERE om.org_id = document_shares.org_id
                           AND om.email IS NOT NULL
                           AND lower(trim(om.email)) = lower(trim(document_shares.grantee_email))
                     )
                     AND NOT EXISTS (
                         SELECT 1 FROM document_shares ds2
                         WHERE ds2.document_id = document_shares.document_id
                           AND ds2.org_id = document_shares.org_id
                           AND ds2.grantee_user_id = (
                               SELECT om2.user_id
                               FROM org_members om2
                               WHERE om2.org_id = document_shares.org_id
                                 AND om2.email IS NOT NULL
                                 AND lower(trim(om2.email)) = lower(trim(document_shares.grantee_email))
                               ORDER BY om2.last_seen_at DESC, om2.user_id DESC
                               LIMIT 1
                           )
                     )""",
                (document_id, org_id),
            )
            if backfill.rowcount > 0:
                await db.commit()
            cursor = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ds.document_id = ? AND ds.org_id = ? "
                "ORDER BY ds.created_at ASC, ds.id ASC",
                (document_id, org_id),
            )
            shares = [_row_to_share(row) for row in await cursor.fetchall()]
            g_cur = await db.execute(
                f"{_GROUP_HYDRATE_SELECT} WHERE dgs.document_id = ? AND dgs.org_id = ?",
                (document_id, org_id),
            )
            shares.extend(_row_to_group_share(row) for row in await g_cur.fetchall())
        return sorted(shares, key=lambda sh: (sh.created_at, sh.id))

    async def upsert(self, share: DocumentShare, *, set_expiry: bool = True) -> DocumentShare:
        if share.grantee_group_id:
            return await self._upsert_group_share(share, set_expiry=set_expiry)
        scope = require_current_scope()
        grantee_user_id = (
            share.grantee_user_id.strip()
            if share.grantee_user_id and share.grantee_user_id.strip()
            else None
        )
        grantee_email = (
            share.grantee_email.strip().lower()
            if share.grantee_email and share.grantee_email.strip()
            else None
        )
        granted_by = (
            scope.user_id if share.granted_by_user_id == "system" else share.granted_by_user_id
        )
        expires_at = to_utc_iso(share.expires_at) if share.expires_at is not None else None
        async with get_connection() as db:
            if grantee_user_id is None and grantee_email is not None:
                grantee_user_id = await _resolve_org_member_user_id(db, scope.org_id, grantee_email)
            existing_id: str | None = None
            if grantee_user_id is not None:
                cur = await db.execute(
                    "SELECT id FROM document_shares "
                    "WHERE document_id = ? AND org_id = ? AND grantee_user_id = ?",
                    (share.document_id, scope.org_id, grantee_user_id),
                )
                row = await cur.fetchone()
                if row:
                    existing_id = row["id"]
            if existing_id is None and grantee_email is not None:
                cur = await db.execute(
                    "SELECT id FROM document_shares "
                    "WHERE document_id = ? AND org_id = ? AND grantee_email = ?",
                    (share.document_id, scope.org_id, grantee_email),
                )
                row = await cur.fetchone()
                if row:
                    existing_id = row["id"]

            if existing_id is not None:
                await db.execute(
                    """UPDATE document_shares
                       SET role = ?, granted_by_user_id = ?,
                           expires_at = CASE WHEN ? THEN ? ELSE expires_at END,
                           share_link_id = NULL,
                           grantee_user_id = COALESCE(grantee_user_id, ?),
                           grantee_email = COALESCE(grantee_email, ?)
                       WHERE id = ? AND org_id = ?""",
                    (
                        share.role,
                        granted_by,
                        1 if set_expiry else 0,
                        expires_at,
                        grantee_user_id,
                        grantee_email,
                        existing_id,
                        scope.org_id,
                    ),
                )
                target_id = existing_id
            else:
                await db.execute(
                    """INSERT INTO document_shares
                           (id, document_id, org_id, grantee_user_id, grantee_email,
                            role, granted_by_user_id, created_at, expires_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        share.id,
                        share.document_id,
                        scope.org_id,
                        grantee_user_id,
                        grantee_email,
                        share.role,
                        granted_by,
                        share.created_at.isoformat(),
                        expires_at,
                    ),
                )
                target_id = share.id
            await db.commit()

            read_cur = await db.execute(
                f"{_HYDRATE_SELECT} WHERE ds.id = ? AND ds.org_id = ?",
                (target_id, scope.org_id),
            )
            hydrated = await read_cur.fetchone()
            assert hydrated is not None
            return _row_to_share(hydrated)

    async def _upsert_group_share(
        self, share: DocumentShare, *, set_expiry: bool = True
    ) -> DocumentShare:
        scope = require_current_scope()
        granted_by = (
            scope.user_id if share.granted_by_user_id == "system" else share.granted_by_user_id
        )
        expires_at = to_utc_iso(share.expires_at) if share.expires_at is not None else None
        # Same expiry semantics as user shares: `set_expiry=False` keeps an existing
        # grant's expiry, a new grant without one never expires.
        expiry_update = ", expires_at = excluded.expires_at" if set_expiry else ""
        async with get_connection() as db:
            await db.execute(
                "INSERT INTO document_group_shares (id, document_id, org_id, group_id, role, "
                "granted_by_user_id, created_at, expires_at) "
                "SELECT ?, ?, ?, g.id, ?, ?, ?, ? FROM groups g WHERE g.id = ? AND g.org_id = ? "
                "ON CONFLICT (document_id, group_id) DO UPDATE SET role = excluded.role, "
                f"granted_by_user_id = excluded.granted_by_user_id{expiry_update}",
                (
                    share.id,
                    share.document_id,
                    scope.org_id,
                    share.role,
                    granted_by,
                    share.created_at.isoformat(),
                    expires_at,
                    share.grantee_group_id,
                    scope.org_id,
                ),
            )
            await db.commit()
            row = await (
                await db.execute(
                    f"{_GROUP_HYDRATE_SELECT} WHERE dgs.document_id = ? AND dgs.org_id = ? "
                    "AND dgs.group_id = ?",
                    (share.document_id, scope.org_id, share.grantee_group_id),
                )
            ).fetchone()
            if row is None:
                raise LookupError("Group not found")
            return _row_to_group_share(row)

    async def delete(self, document_id: str, share_id: str) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            deleted = 0
            for table in ("document_shares", "document_group_shares"):
                cursor = await db.execute(
                    f"DELETE FROM {table} WHERE id = ? AND document_id = ? AND org_id = ?",
                    (share_id, document_id, org_id),
                )
                deleted += cursor.rowcount
            await db.commit()
            return deleted > 0
