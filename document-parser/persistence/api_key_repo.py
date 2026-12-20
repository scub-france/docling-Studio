"""SQLite adapter for organization-scoped M2M API keys."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from domain.access_context import require_current_scope
from domain.authorization import Permission, parse_permission_key
from domain.identity import ScopedApiKey
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso, require_iso


def _encode_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    utc = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return utc.isoformat()


def _encode_permissions(permissions: frozenset[Permission]) -> str:
    return json.dumps(sorted(p.key for p in permissions))


def _decode_permissions(raw: str) -> frozenset[Permission]:
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("Stored allowed_permissions must be a JSON array")
    resolved: set[Permission] = set()
    for item in parsed:
        if isinstance(item, str):
            resolved.add(parse_permission_key(item))
    return frozenset(resolved)


def _to_api_key(row) -> ScopedApiKey:
    return ScopedApiKey(
        id=row["id"],
        prefix=row["prefix"],
        key_prefix=row["key_prefix"],
        key_hash=row["key_hash"],
        org_id=row["org_id"],
        created_by_user_id=row["created_by_user_id"],
        allowed_permissions=_decode_permissions(row["allowed_permissions"]),
        name=row["name"],
        expires_at=parse_iso(row["expires_at"]),
        revoked_at=parse_iso(row["revoked_at"]),
        created_at=require_iso(row["created_at"]),
        workspace_id=row["workspace_id"],
    )


class SqliteApiKeyRepository:
    """SQLite implementation of the `ApiKeyRepository` port."""

    async def insert(self, api_key: ScopedApiKey) -> None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO api_keys
                       (id, prefix, key_prefix, key_hash, org_id, created_by_user_id,
                        allowed_permissions, name, workspace_id, expires_at, revoked_at, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    api_key.id,
                    api_key.prefix,
                    api_key.key_prefix,
                    api_key.key_hash,
                    org_id,
                    api_key.created_by_user_id,
                    _encode_permissions(api_key.allowed_permissions),
                    api_key.name,
                    api_key.workspace_id,
                    _encode_dt(api_key.expires_at),
                    _encode_dt(api_key.revoked_at),
                    _encode_dt(api_key.created_at),
                ),
            )
            await db.commit()

    async def find_by_hash(self, key_hash: str) -> ScopedApiKey | None:
        # Intentionally unscoped: runs inside `AccessPolicyMiddleware` before
        # `AccessScope` is bound so `ApiKeyAuthenticator` can resolve the key's
        # `Principal` and `org_id`.
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM api_keys WHERE key_hash = ?",
                (key_hash,),
            )
            row = await cursor.fetchone()
            return _to_api_key(row) if row is not None else None

    async def find_by_id(self, key_id: str) -> ScopedApiKey | None:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM api_keys WHERE id = ? AND org_id = ?",
                (key_id, org_id),
            )
            row = await cursor.fetchone()
            return _to_api_key(row) if row is not None else None

    async def list_for_current_org(
        self,
        *,
        include_revoked: bool = True,
    ) -> list[ScopedApiKey]:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            if include_revoked:
                cursor = await db.execute(
                    "SELECT * FROM api_keys WHERE org_id = ? ORDER BY created_at DESC, id ASC",
                    (org_id,),
                )
            else:
                cursor = await db.execute(
                    """SELECT * FROM api_keys
                       WHERE org_id = ? AND revoked_at IS NULL
                       ORDER BY created_at DESC, id ASC""",
                    (org_id,),
                )
            return [_to_api_key(row) for row in await cursor.fetchall()]

    async def revoke(self, key_id: str, *, revoked_at: datetime) -> bool:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cursor = await db.execute(
                """UPDATE api_keys
                   SET revoked_at = ?
                   WHERE id = ? AND org_id = ? AND revoked_at IS NULL""",
                (_encode_dt(revoked_at), key_id, org_id),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def revoke_by_workspace(self, workspace_id: str, *, revoked_at: datetime) -> int:
        org_id = require_current_scope().org_id
        async with get_connection() as db:
            cursor = await db.execute(
                """UPDATE api_keys
                   SET revoked_at = ?
                   WHERE org_id = ? AND workspace_id = ? AND revoked_at IS NULL""",
                (_encode_dt(revoked_at), org_id, workspace_id),
            )
            await db.commit()
            return max(cursor.rowcount, 0)
