"""Document-Store link repository — SQLite CRUD on `document_store_links`."""

from __future__ import annotations

import sqlite3

from domain.access_context import require_current_scope
from domain.models import DocumentStoreLink
from domain.value_objects import DocumentStoreLinkState
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso


def _row_to_link(row) -> DocumentStoreLink:
    return DocumentStoreLink(
        id=row["id"],
        document_id=row["document_id"],
        store_id=row["store_id"],
        state=DocumentStoreLinkState(row["state"]),
        chunkset_hash=row["chunkset_hash"],
        last_push_at=parse_iso(row["last_push_at"]),
        last_run_id=row["last_run_id"],
        error_message=row["error_message"],
    )


class SqliteDocumentStoreLinkRepository:
    """SQLite implementation of the DocumentStoreLinkRepository port."""

    async def upsert(self, link: DocumentStoreLink) -> None:
        """Insert a new link or update the existing (document_id, store_id) row."""
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT 1 FROM documents d WHERE d.id = ? AND {access_sql}",
                (link.document_id, *access_params),
            )
            if await cursor.fetchone() is None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            await db.execute(
                """INSERT INTO document_store_links
                   (id, document_id, store_id, state, chunkset_hash,
                    last_push_at, last_run_id, error_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(document_id, store_id) DO UPDATE SET
                     state         = excluded.state,
                     chunkset_hash = excluded.chunkset_hash,
                     last_push_at  = excluded.last_push_at,
                     last_run_id   = excluded.last_run_id,
                     error_message = excluded.error_message""",
                (
                    link.id,
                    link.document_id,
                    link.store_id,
                    link.state.value,
                    link.chunkset_hash,
                    str(link.last_push_at) if link.last_push_at else None,
                    link.last_run_id,
                    link.error_message,
                ),
            )
            await db.commit()

    async def find_for_document(self, document_id: str) -> list[DocumentStoreLink]:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT l.* FROM document_store_links l
                    WHERE l.document_id = ?
                      AND EXISTS (
                          SELECT 1 FROM documents d WHERE d.id = l.document_id AND {access_sql}
                      )""",
                (document_id, *access_params),
            )
            rows = await cursor.fetchall()
            return [_row_to_link(r) for r in rows]

    async def find_for_store(self, store_id: str) -> list[DocumentStoreLink]:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT l.* FROM document_store_links l
                    WHERE l.store_id = ?
                      AND EXISTS (
                          SELECT 1 FROM documents d WHERE d.id = l.document_id AND {access_sql}
                      )""",
                (store_id, *access_params),
            )
            rows = await cursor.fetchall()
            return [_row_to_link(r) for r in rows]

    async def count_by_store(self) -> dict[str, int]:
        """Return the visible document count per store in the active scope in a single query.

        Batches what would otherwise be one `find_for_store` per store
        (N+1) into a single `GROUP BY`. Stores with no links are simply
        absent from the mapping — callers default to 0.
        """
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT l.store_id, COUNT(*) AS n
                    FROM document_store_links l
                    WHERE EXISTS (
                        SELECT 1 FROM documents d WHERE d.id = l.document_id AND {access_sql}
                    )
                    GROUP BY l.store_id""",
                access_params,
            )
            rows = await cursor.fetchall()
            return {row["store_id"]: row["n"] for row in rows}

    async def find_one(self, document_id: str, store_id: str) -> DocumentStoreLink | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT l.* FROM document_store_links l
                    WHERE l.document_id = ? AND l.store_id = ?
                      AND EXISTS (
                          SELECT 1 FROM documents d WHERE d.id = l.document_id AND {access_sql}
                      )""",
                (document_id, store_id, *access_params),
            )
            row = await cursor.fetchone()
            return _row_to_link(row) if row else None

    async def delete(self, document_id: str, store_id: str) -> bool:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""DELETE FROM document_store_links
                    WHERE document_id = ? AND store_id = ?
                      AND EXISTS (
                          SELECT 1 FROM documents d
                          WHERE d.id = document_store_links.document_id AND {access_sql}
                      )""",
                (document_id, store_id, *access_params),
            )
            await db.commit()
            return cursor.rowcount > 0
