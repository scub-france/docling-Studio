"""Chunk repository — SQLite CRUD for first-class chunks (#205)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.exceptions import AnalysisNotSelectableError
from domain.models import Chunk
from domain.value_objects import ChunkBbox, ChunkDocItem
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection
from persistence.document_analysis_repo import (
    adopt_selection,
    write_chunk_source,
    write_selection,
)
from persistence.iso_datetime import parse_iso

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    import aiosqlite

    from domain.models import ChunkReplacement


def _row_to_chunk(row) -> Chunk:
    headings = json.loads(row["headings"]) if row["headings"] else []
    bboxes_raw = json.loads(row["bboxes"]) if row["bboxes"] else []
    doc_items_raw = json.loads(row["doc_items"]) if row["doc_items"] else []
    return Chunk(
        id=row["id"],
        document_id=row["document_id"],
        sequence=row["sequence"],
        text=row["text"],
        headings=headings,
        source_page=row["source_page"],
        bboxes=[ChunkBbox(page=b["page"], bbox=b["bbox"]) for b in bboxes_raw],
        doc_items=[ChunkDocItem(self_ref=d["self_ref"], label=d["label"]) for d in doc_items_raw],
        token_count=row["token_count"],
        created_at=parse_iso(row["created_at"]) or datetime.now(UTC),
        updated_at=parse_iso(row["updated_at"]) or datetime.now(UTC),
        deleted_at=parse_iso(row["deleted_at"]),
    )


def _chunk_to_params(c: Chunk) -> tuple:
    return (
        c.id,
        c.document_id,
        c.sequence,
        c.text,
        json.dumps(c.headings),
        c.source_page,
        json.dumps([asdict(b) for b in c.bboxes]),
        json.dumps([asdict(d) for d in c.doc_items]),
        c.token_count,
        str(c.created_at),
        str(c.updated_at),
        str(c.deleted_at) if c.deleted_at else None,
    )


_INSERT_SQL = """INSERT INTO chunks
    (id, document_id, sequence, text, headings, source_page,
     bboxes, doc_items, token_count, created_at, updated_at, deleted_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


class SqliteChunkRepository:
    """SQLite implementation of the ChunkRepository port."""

    async def insert(self, chunk: Chunk) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT 1 FROM documents d WHERE d.id = ? AND {access_sql}",
                (chunk.document_id, *access_params),
            )
            if await cursor.fetchone() is None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            await db.execute(_INSERT_SQL, _chunk_to_params(chunk))
            await db.commit()

    async def insert_many(self, chunks: list[Chunk]) -> None:
        scope = require_current_scope()
        if not chunks:
            return
        access_sql, access_params = document_read_access_sql("d", scope)
        doc_ids = sorted({c.document_id for c in chunks})
        placeholders = ",".join("?" for _ in doc_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT COUNT(*) AS n FROM documents d WHERE {access_sql} AND d.id IN ({placeholders})",
                (*access_params, *doc_ids),
            )
            row = await cursor.fetchone()
            if row is None or int(row["n"]) != len(doc_ids):
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            await db.executemany(_INSERT_SQL, [_chunk_to_params(c) for c in chunks])
            await db.commit()

    async def update(self, chunk: Chunk) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            await db.execute(
                f"""UPDATE chunks SET
                       sequence = ?, text = ?, headings = ?, source_page = ?,
                       bboxes = ?, doc_items = ?, token_count = ?,
                       updated_at = ?, deleted_at = ?
                   WHERE id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d
                         WHERE d.id = chunks.document_id AND {access_sql}
                     )""",
                (
                    chunk.sequence,
                    chunk.text,
                    json.dumps(chunk.headings),
                    chunk.source_page,
                    json.dumps([asdict(b) for b in chunk.bboxes]),
                    json.dumps([asdict(d) for d in chunk.doc_items]),
                    chunk.token_count,
                    str(chunk.updated_at),
                    str(chunk.deleted_at) if chunk.deleted_at else None,
                    chunk.id,
                    *access_params,
                ),
            )
            await db.commit()

    async def soft_delete(self, chunk_id: str, *, at: datetime) -> bool:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""UPDATE chunks SET deleted_at = ?, updated_at = ?
                   WHERE id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d
                         WHERE d.id = chunks.document_id AND {access_sql}
                     )""",
                (str(at), str(at), chunk_id, *access_params),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def soft_delete_many(self, chunk_ids: list[str], *, at: datetime) -> int:
        """Soft-delete the given chunks in one statement; returns how many were hit."""
        scope = require_current_scope()
        if not chunk_ids:
            return 0
        access_sql, access_params = document_read_access_sql("d", scope)
        placeholders = ", ".join("?" for _ in chunk_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""UPDATE chunks SET deleted_at = ?, updated_at = ?
                    WHERE id IN ({placeholders})
                      AND EXISTS (
                          SELECT 1 FROM documents d
                          WHERE d.id = chunks.document_id AND {access_sql}
                      )""",
                (str(at), str(at), *chunk_ids, *access_params),
            )
            await db.commit()
            return cursor.rowcount

    async def replace_and_select(self, replacement: ChunkReplacement) -> int:
        """Replace a document's live chunks and write its selection, atomically (restore)."""
        return await self._replace(replacement, write_selection)

    async def replace_keeping_selection(self, replacement: ChunkReplacement) -> int:
        """Replace a document's live chunks, keeping its selection, atomically (rechunk).

        `replacement.current_analysis_id` is only adopted by a state row this write creates.
        """
        return await self._replace(replacement, adopt_selection)

    async def _replace(
        self,
        replacement: ChunkReplacement,
        write_state_selection: Callable[[aiosqlite.Connection, str, str | None], Awaitable[None]],
    ) -> int:
        """Replace a document's live chunks and write its analysis state, atomically.

        Soft-deletes every live chunk, inserts `replacement.chunks`, writes the
        selection (with `write_state_selection`) and the chunk source in one
        transaction (02-2.4.3): the live chunks and the record of where they
        came from never disagree after a failure. Returns how many chunks were
        soft-deleted.
        """
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        document_id = replacement.document_id
        chunk_source = replacement.chunk_source
        if chunk_source is not None and chunk_source.document_id != document_id:
            raise ValueError("The chunk source must belong to the document")
        at = str(replacement.at)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT 1 FROM documents d WHERE d.id = ? AND {access_sql}",
                (document_id, *access_params),
            )
            if await cursor.fetchone() is None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            cursor = await db.execute(
                f"""UPDATE chunks SET deleted_at = ?, updated_at = ?
                    WHERE document_id = ? AND deleted_at IS NULL
                      AND EXISTS (
                          SELECT 1 FROM documents d
                          WHERE d.id = chunks.document_id AND {access_sql}
                      )""",
                (at, at, document_id, *access_params),
            )
            deleted = cursor.rowcount
            if replacement.chunks:
                await db.executemany(_INSERT_SQL, [_chunk_to_params(c) for c in replacement.chunks])
            try:
                await write_state_selection(db, document_id, replacement.current_analysis_id)
            except sqlite3.IntegrityError as exc:
                raise AnalysisNotSelectableError(
                    f"Analysis {replacement.current_analysis_id} is no longer available"
                ) from exc
            await write_chunk_source(db, document_id, chunk_source)
            await db.commit()
        return deleted

    async def shift_sequences(
        self,
        document_id: str,
        *,
        from_sequence: int,
        at: datetime,
        by: int = 1,
    ) -> int:
        """Move every live chunk at `sequence >= from_sequence` up by `by`, in one statement.

        `chunks` has no UNIQUE constraint on (document_id, sequence), so the
        rows can be shifted in place without a temporary offset.
        """
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""UPDATE chunks SET sequence = sequence + ?, updated_at = ?
                   WHERE document_id = ? AND sequence >= ? AND deleted_at IS NULL
                     AND EXISTS (
                         SELECT 1 FROM documents d
                         WHERE d.id = chunks.document_id AND {access_sql}
                     )""",
                (by, str(at), document_id, from_sequence, *access_params),
            )
            await db.commit()
            return cursor.rowcount

    async def find_for_document(
        self,
        document_id: str,
        *,
        include_deleted: bool = False,
    ) -> list[Chunk]:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        clause = "" if include_deleted else " AND c.deleted_at IS NULL"
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT c.* FROM chunks c
                    WHERE c.document_id = ?{clause}
                      AND EXISTS (
                          SELECT 1 FROM documents d WHERE d.id = c.document_id AND {access_sql}
                      )
                    ORDER BY c.sequence ASC""",
                (document_id, *access_params),
            )
            rows = await cursor.fetchall()
            return [_row_to_chunk(r) for r in rows]

    async def find_by_id(self, chunk_id: str) -> Chunk | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT c.* FROM chunks c
                   WHERE c.id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = c.document_id AND {access_sql}
                     )""",
                (chunk_id, *access_params),
            )
            row = await cursor.fetchone()
            return _row_to_chunk(row) if row else None

    async def count_for_document(self, document_id: str) -> int:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT COUNT(*) AS n FROM chunks c
                   WHERE c.document_id = ? AND c.deleted_at IS NULL
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = c.document_id AND {access_sql}
                     )""",
                (document_id, *access_params),
            )
            row = await cursor.fetchone()
            return int(row["n"]) if row else 0
