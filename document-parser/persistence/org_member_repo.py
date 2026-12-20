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


class SqliteOrgMemberRepository:
    """SQLite implementation of `OrgMemberRepository` with a 60s write-throttle cache."""

    def __init__(self, *, throttle_seconds: float = _THROTTLE_SECONDS) -> None:
        self._throttle_seconds = throttle_seconds
        self._seen_cache: dict[
            tuple[str, str], tuple[str | None, str | None, tuple[str, ...], float]
        ] = {}

    async def record_seen(self, principal: Principal) -> None:
        """Upsert an authenticated human caller into `org_members` (throttled per 60s)."""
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
            await db.commit()
        self._seen_cache[cache_key] = (email, display_name, roles, now_mono)

    async def search(self, query: str | None = None) -> list[OrgMember]:
        """List directory members in the active org, optionally filtered by substring."""
        org_id = require_current_scope().org_id
        params: list[object] = [org_id]
        where = "WHERE org_id = ? "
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
                f"SELECT * FROM org_members {where}"
                "ORDER BY lower(coalesce(display_name, email, user_id)) ASC, user_id ASC LIMIT 100",
                tuple(params),
            )
            rows = await cursor.fetchall()
            return [_row_to_org_member(row) for row in rows]
