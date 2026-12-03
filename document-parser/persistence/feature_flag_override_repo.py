"""SQLite adapter for the `FeatureFlagOverrideRepository` port."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, cast

from domain.feature_flags import (
    LEGACY_FLAG_KEY_ALIASES,
    FlagOverride,
    FlagOverrideScope,
    FlagValue,
    canonical_flag_key,
)
from persistence.database import get_connection

if TYPE_CHECKING:
    import aiosqlite

logger = logging.getLogger(__name__)


def _row_to_override(row: aiosqlite.Row) -> FlagOverride | None:
    try:
        parsed = json.loads(row["value_json"])
    except (TypeError, json.JSONDecodeError):
        logger.warning(
            "Ignoring unparseable feature_flag_overrides row (%s, %s, %s, %s)",
            row["scope_type"],
            row["org_id"],
            row["user_id"],
            row["flag_key"],
        )
        return None

    if not isinstance(parsed, (bool, str, int, float)):
        logger.warning(
            "Ignoring non-scalar feature_flag_overrides value for flag '%s'",
            row["flag_key"],
        )
        return None

    try:
        return FlagOverride(
            scope_type=cast("FlagOverrideScope", str(row["scope_type"])),
            org_id=str(row["org_id"]),
            user_id=str(row["user_id"]),
            flag_key=canonical_flag_key(str(row["flag_key"])),
            value=cast("FlagValue", parsed),
            updated_by=str(row["updated_by"] or ""),
            updated_at=str(row["updated_at"] or ""),
        )
    except ValueError:
        logger.warning(
            "Ignoring invalid feature_flag_overrides scope row for '%s'", row["flag_key"]
        )
        return None


class SqliteFeatureFlagOverrideRepository:
    """aiosqlite-backed implementation of `FeatureFlagOverrideRepository`."""

    async def list_all(self) -> list[FlagOverride]:
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT scope_type, org_id, user_id, flag_key, value_json, updated_by, updated_at
                   FROM feature_flag_overrides
                   ORDER BY scope_type, org_id, user_id, flag_key"""
            )
            rows = await cursor.fetchall()
        overrides: list[FlagOverride] = []
        for row in rows:
            ov = _row_to_override(row)
            if ov is not None:
                overrides.append(ov)
        return overrides

    async def upsert(self, override: FlagOverride) -> FlagOverride:
        serialized = json.dumps(override.value)
        canonical_key = canonical_flag_key(override.flag_key)
        legacy_aliases = [
            alias for alias, target in LEGACY_FLAG_KEY_ALIASES.items() if target == canonical_key
        ]
        async with get_connection() as db:
            for alias in legacy_aliases:
                await db.execute(
                    """DELETE FROM feature_flag_overrides
                       WHERE scope_type = ? AND org_id = ? AND user_id = ? AND flag_key = ?""",
                    (override.scope_type, override.org_id, override.user_id, alias),
                )
            await db.execute(
                """INSERT INTO feature_flag_overrides
                   (scope_type, org_id, user_id, flag_key, value_json, updated_by, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
                   ON CONFLICT (scope_type, org_id, user_id, flag_key) DO UPDATE SET
                       value_json = excluded.value_json,
                       updated_by = excluded.updated_by,
                       updated_at = excluded.updated_at""",
                (
                    override.scope_type,
                    override.org_id,
                    override.user_id,
                    canonical_key,
                    serialized,
                    override.updated_by,
                ),
            )
            await db.commit()
            cursor = await db.execute(
                """SELECT scope_type, org_id, user_id, flag_key, value_json, updated_by, updated_at
                   FROM feature_flag_overrides
                   WHERE scope_type = ? AND org_id = ? AND user_id = ? AND flag_key = ?""",
                (override.scope_type, override.org_id, override.user_id, canonical_key),
            )
            row = await cursor.fetchone()
        assert row is not None
        saved = _row_to_override(row)
        assert saved is not None
        return saved

    async def delete_one(
        self,
        *,
        scope_type: FlagOverrideScope,
        org_id: str,
        user_id: str,
        flag_key: str,
    ) -> bool:
        canonical_key = canonical_flag_key(flag_key)
        keys_to_delete = tuple(
            {
                canonical_key,
                *(
                    alias
                    for alias, target in LEGACY_FLAG_KEY_ALIASES.items()
                    if target == canonical_key
                ),
            }
        )
        placeholders = ", ".join("?" for _ in keys_to_delete)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""DELETE FROM feature_flag_overrides
                    WHERE scope_type = ? AND org_id = ? AND user_id = ?
                      AND flag_key IN ({placeholders})""",
                (scope_type, org_id, user_id, *keys_to_delete),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def delete_scope(
        self,
        *,
        scope_type: FlagOverrideScope,
        org_id: str = "",
        user_id: str = "",
    ) -> int:
        async with get_connection() as db:
            cursor = await db.execute(
                """DELETE FROM feature_flag_overrides
                   WHERE scope_type = ? AND org_id = ? AND user_id = ?""",
                (scope_type, org_id, user_id),
            )
            await db.commit()
            return cursor.rowcount
