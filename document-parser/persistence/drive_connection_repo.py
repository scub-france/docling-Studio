"""Google Drive OAuth connection repository — multitenant SQLite CRUD on `drive_connections`."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from domain.google_drive import DriveConnection
from persistence.database import get_connection

if TYPE_CHECKING:
    import aiosqlite


def _row_to_connection(row: aiosqlite.Row) -> DriveConnection:
    scopes_raw = row["scopes_json"] or "[]"
    try:
        parsed_scopes = json.loads(scopes_raw)
    except (TypeError, ValueError):
        scopes: tuple[str, ...] = ()
    else:
        scopes = (
            tuple(str(scope) for scope in parsed_scopes) if isinstance(parsed_scopes, list) else ()
        )

    return DriveConnection(
        org_id=row["org_id"],
        user_id=row["user_id"],
        account_email=row["account_email"],
        account_name=row["account_name"],
        scopes=scopes,
        sealed_access_token=row["sealed_access_token"],
        sealed_refresh_token=row["sealed_refresh_token"],
        token_expires_at=row["token_expires_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class SqliteDriveConnectionRepository:
    """SQLite implementation of the `DriveConnectionRepository` port."""

    async def get(self, org_id: str, user_id: str) -> DriveConnection | None:
        """Fetch a Google Drive OAuth connection strictly scoped by `(org_id, user_id)`."""
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM drive_connections WHERE org_id = ? AND user_id = ?",
                (org_id, user_id),
            )
            row = await cursor.fetchone()
            return _row_to_connection(row) if row is not None else None

    async def upsert(self, connection: DriveConnection) -> None:
        """Insert or update a tenant- and user-scoped Google Drive connection."""
        scopes_json = json.dumps(list(connection.scopes))
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO drive_connections (
                       org_id, user_id, account_email, account_name, scopes_json,
                       sealed_access_token, sealed_refresh_token, token_expires_at,
                       created_at, updated_at
                   ) VALUES (
                       ?, ?, ?, ?, ?,
                       ?, ?, ?,
                       COALESCE(NULLIF(?, ''), datetime('now')),
                       COALESCE(NULLIF(?, ''), datetime('now'))
                   )
                   ON CONFLICT(org_id, user_id) DO UPDATE SET
                       account_email        = excluded.account_email,
                       account_name         = excluded.account_name,
                       scopes_json          = excluded.scopes_json,
                       sealed_access_token  = excluded.sealed_access_token,
                       sealed_refresh_token = excluded.sealed_refresh_token,
                       token_expires_at     = excluded.token_expires_at,
                       updated_at           = excluded.updated_at""",
                (
                    connection.org_id,
                    connection.user_id,
                    connection.account_email,
                    connection.account_name,
                    scopes_json,
                    connection.sealed_access_token,
                    connection.sealed_refresh_token,
                    connection.token_expires_at,
                    connection.created_at,
                    connection.updated_at,
                ),
            )
            await db.commit()

    async def delete(self, org_id: str, user_id: str) -> bool:
        """Delete the connection for `(org_id, user_id)`. Returns True when a row was removed."""
        async with get_connection() as db:
            cursor = await db.execute(
                "DELETE FROM drive_connections WHERE org_id = ? AND user_id = ?",
                (org_id, user_id),
            )
            await db.commit()
            return cursor.rowcount > 0
