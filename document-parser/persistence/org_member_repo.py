"""SQLite adapter for the provider-agnostic `org_members` auto-directory."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.models import OrgMember
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

if TYPE_CHECKING:
    from domain.identity import Principal

_THROTTLE_SECONDS = 60.0


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _clean_email(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip()
    return cleaned or None


def _row_to_org_member(row) -> OrgMember:
    raw_roles = row["roles_json"]
    try:
        parsed_roles = json.loads(raw_roles) if raw_roles else []
    except ValueError:
        parsed_roles = []
    roles = tuple(str(r) for r in parsed_roles if isinstance(r, str))
    return OrgMember(
        org_id=row["org_id"],
        user_id=row["user_id"],
        email=row["email"],
        display_name=row["display_name"],
        roles=roles,
        last_seen_at=require_iso(row["last_seen_at"]),
    )


_DEDUP_ORG_MEMBERS_CTE = """
WITH ranked AS (
    SELECT org_id,
           user_id,
           email,
           display_name,
           roles_json,
           last_seen_at,
           ROW_NUMBER() OVER (
               PARTITION BY CASE
                   WHEN email IS NOT NULL AND trim(email) != ''
                   THEN lower(trim(email))
                   ELSE 'uid:' || user_id
               END
               ORDER BY last_seen_at DESC, user_id DESC
           ) AS rn
    FROM org_members
    WHERE org_id = ?
)
"""


class SqliteOrgMemberRepository:
    """SQLite implementation of `OrgMemberRepository` with a 60s write-throttle cache."""

    def __init__(self, *, throttle_seconds: float = _THROTTLE_SECONDS) -> None:
        self._throttle_seconds = throttle_seconds
        self._seen_cache: dict[
            tuple[str, str], tuple[str | None, str | None, tuple[str, ...], float]
        ] = {}

    async def record_seen(self, principal: Principal) -> None:
        """Upsert an authenticated human caller into `org_members` (throttled per 60s).

        Deduplicates stale same-email entries in the same org (e.g. when an IdP user
        is deleted and recreated with a new `user_id`) and backfills `grantee_user_id`
        on pending email-based document shares and workspace memberships.
        """
        if (
            principal.api_key_id is not None
            or not principal.org_id
            or not principal.user_id
            or principal.user_id == "system"
        ):
            return

        email = _clean_email(principal.email)
        display_name = _clean_text(principal.display_name)
        roles = tuple(sorted(principal.roles))
        cache_key = (principal.org_id, principal.user_id)
        now_mono = time.monotonic()

        cached = self._seen_cache.get(cache_key)
        if cached is not None:
            cached_email, cached_name, cached_roles, cached_ts = cached
            if (
                cached_email == email
                and cached_name == display_name
                and cached_roles == roles
                and (now_mono - cached_ts) < self._throttle_seconds
            ):
                return

        now_iso = datetime.now(UTC).isoformat()
        async with get_connection() as db:
            if email is not None:
                await db.execute(
                    """DELETE FROM org_members
                       WHERE org_id = ?
                         AND email IS NOT NULL
                         AND lower(trim(email)) = ?
                         AND user_id != ?""",
                    (principal.org_id, email, principal.user_id),
                )
            await db.execute(
                """INSERT INTO org_members
                       (org_id, user_id, email, display_name, roles_json, last_seen_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (org_id, user_id) DO UPDATE SET
                       email = excluded.email,
                       display_name = excluded.display_name,
                       roles_json = excluded.roles_json,
                       last_seen_at = excluded.last_seen_at""",
                (
                    principal.org_id,
                    principal.user_id,
                    email,
                    display_name,
                    json.dumps(list(roles)),
                    now_iso,
                ),
            )
            if email is not None:
                await db.execute(
                    """UPDATE document_shares
                       SET grantee_user_id = ?
                       WHERE org_id = ?
                         AND grantee_user_id IS NULL
                         AND grantee_email IS NOT NULL
                         AND lower(trim(grantee_email)) = ?
                         AND NOT EXISTS (
                             SELECT 1 FROM document_shares ds2
                             WHERE ds2.document_id = document_shares.document_id
                               AND ds2.org_id = document_shares.org_id
                               AND ds2.grantee_user_id = ?
                         )""",
                    (principal.user_id, principal.org_id, email, principal.user_id),
                )
                await db.execute(
                    """UPDATE workspace_members
                       SET grantee_user_id = ?
                       WHERE org_id = ?
                         AND grantee_user_id IS NULL
                         AND grantee_email IS NOT NULL
                         AND lower(trim(grantee_email)) = ?
                         AND NOT EXISTS (
                             SELECT 1 FROM workspace_members wm2
                             WHERE wm2.workspace_id = workspace_members.workspace_id
                               AND wm2.org_id = workspace_members.org_id
                               AND wm2.grantee_user_id = ?
                         )""",
                    (principal.user_id, principal.org_id, email, principal.user_id),
                )
            await db.commit()
        if email is not None:
            stale_keys = [
                k
                for k, (c_email, _, _, _) in self._seen_cache.items()
                if k[0] == principal.org_id and k[1] != principal.user_id and c_email == email
            ]
            for stale_key in stale_keys:
                self._seen_cache.pop(stale_key, None)
        self._seen_cache[cache_key] = (email, display_name, roles, now_mono)

    async def find_by_user_id(self, user_id: str) -> OrgMember | None:
        """Return the active-org directory entry for `user_id`, or `None` if absent/stale."""
        org_id = require_current_scope().org_id
        clean_uid = user_id.strip()
        if not clean_uid:
            return None
        async with get_connection() as db:
            cursor = await db.execute(
                f"{_DEDUP_ORG_MEMBERS_CTE}"
                "SELECT org_id, user_id, email, display_name, roles_json, last_seen_at "
                "FROM ranked WHERE rn = 1 AND user_id = ?",
                (org_id, clean_uid),
            )
            row = await cursor.fetchone()
            return _row_to_org_member(row) if row else None

    async def search(self, query: str | None = None) -> list[OrgMember]:
        """List deduplicated directory members in the active org, optionally filtered by substring."""
        org_id = require_current_scope().org_id
        params: list[object] = [org_id]
        where = "WHERE rn = 1 "
        if query and query.strip():
            needle = f"%{_escape_like(query.strip().lower())}%"
            where += (
                r"AND (lower(coalesce(display_name, '')) LIKE ? ESCAPE '\' "
                r"OR lower(coalesce(email, '')) LIKE ? ESCAPE '\' "
                r"OR lower(user_id) LIKE ? ESCAPE '\') "
            )
            params.extend((needle, needle, needle))
        async with get_connection() as db:
            cursor = await db.execute(
                f"{_DEDUP_ORG_MEMBERS_CTE}"
                f"SELECT org_id, user_id, email, display_name, roles_json, last_seen_at "
                f"FROM ranked {where}"
                "ORDER BY lower(coalesce(display_name, email, user_id)) ASC, user_id ASC LIMIT 100",
                tuple(params),
            )
            rows = await cursor.fetchall()
            return [_row_to_org_member(row) for row in rows]
