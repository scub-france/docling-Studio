"""SQLite repository for immutable chunk push records."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from domain.access_context import require_current_scope
from domain.models import ChunkPush
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso


def _row_to_push(row) -> ChunkPush:
    return ChunkPush(
        id=row["id"],
        document_id=row["document_id"],
        store_id=row["store_id"],
        chunkset_hash=row["chunkset_hash"],
        chunk_ids=json.loads(row["chunk_ids"]) if row["chunk_ids"] else [],
        pushed_at=parse_iso(row["pushed_at"]) or datetime.now(UTC),
    )


class SqliteChunkPushRepository:
    """SQLite implementation of the ChunkPushRepository port."""

    async def insert(self, push: ChunkPush) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT 1 FROM documents d WHERE d.id = ? AND {access_sql}",
                (push.document_id, *access_params),
            )
            if await cursor.fetchone() is None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            await db.execute(
                """INSERT INTO chunk_pushes
                   (id, document_id, store_id, chunkset_hash, chunk_ids, pushed_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    push.id,
                    push.document_id,
                    push.store_id,
                    push.chunkset_hash,
                    json.dumps(push.chunk_ids),
                    str(push.pushed_at),
                ),
            )
            await db.commit()

    async def find_by_id(self, push_id: str) -> ChunkPush | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT p.* FROM chunk_pushes p
                   WHERE p.id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = p.document_id AND {access_sql}
                     )""",
                (push_id, *access_params),
            )
            row = await cursor.fetchone()
            return _row_to_push(row) if row else None

    async def find_latest(self, document_id: str, store_id: str) -> ChunkPush | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT p.* FROM chunk_pushes p
                   WHERE p.document_id = ? AND p.store_id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = p.document_id AND {access_sql}
                     )
                   ORDER BY p.pushed_at DESC
                   LIMIT 1""",
                (document_id, store_id, *access_params),
            )
            row = await cursor.fetchone()
            return _row_to_push(row) if row else None

    async def find_for_document(
        self,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChunkPush]:
        """Return every push for `document_id` visible to the active scope, newest first.

        Used by `GET /api/documents/{id}/chunks/pushes` (#283) to
        drive the Ingest tab's history list. Hits the
        `idx_chunk_pushes_doc_store_pushed` covering index.
        """
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT p.* FROM chunk_pushes p
                   WHERE p.document_id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = p.document_id AND {access_sql}
                     )
                   ORDER BY p.pushed_at DESC
                   LIMIT ? OFFSET ?""",
                (document_id, *access_params, limit, offset),
            )
            rows = await cursor.fetchall()
            return [_row_to_push(row) for row in rows]

    async def count_for_document(self, document_id: str) -> int:
        """Return the total number of pushes recorded for the document visible to the active scope.

        Lets paginated callers expose a "showing N of M" hint without
        a second query against `find_for_document`.
        """
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT COUNT(*) AS n FROM chunk_pushes p
                   WHERE p.document_id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = p.document_id AND {access_sql}
                     )""",
                (document_id, *access_params),
            )
            row = await cursor.fetchone()
            return row["n"] if row else 0
