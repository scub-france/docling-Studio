"""The document's analysis state: current analysis and live chunk provenance.

The only module with SQL on `document_analysis_state` (02-2.4.3). The state is
written in two independent parts, each by the writer that changes it: the
selection (`write_selection`, `adopt_selection`) and the chunk source
(`write_chunk_source`). The repositories that change it in their own
transaction call these functions with their connection and commit.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.models import DocumentAnalysisState, DocumentChunkSource
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection

if TYPE_CHECKING:
    import aiosqlite

    from domain.authorization import AccessScope

_SELECT_SQL = """INSERT INTO document_analysis_state
   (document_id, current_analysis_id) VALUES (?, ?)
   ON CONFLICT(document_id) DO UPDATE SET
     current_analysis_id = excluded.current_analysis_id"""

_ADOPT_SQL = """INSERT INTO document_analysis_state
   (document_id, current_analysis_id) VALUES (?, ?)
   ON CONFLICT(document_id) DO NOTHING"""

# An UPDATE, not an upsert: clearing never creates a row (#391 reads a missing
# row and a NULL selection differently).
_CLEAR_SELECTION_SQL = """UPDATE document_analysis_state
   SET current_analysis_id = NULL
   WHERE document_id = ?
     AND EXISTS (SELECT 1 FROM documents WHERE id = document_analysis_state.document_id AND org_id = ?)"""

_RECORD_CHUNK_SOURCE_SQL = """INSERT INTO document_analysis_state
   (document_id, chunks_source_analysis_id, chunks_source_result_hash)
   VALUES (?, ?, ?)
   ON CONFLICT(document_id) DO UPDATE SET
     chunks_source_analysis_id = excluded.chunks_source_analysis_id,
     chunks_source_result_hash = excluded.chunks_source_result_hash"""

_CLEAR_CHUNK_SOURCE_SQL = """UPDATE document_analysis_state
   SET chunks_source_analysis_id = NULL, chunks_source_result_hash = NULL
   WHERE document_id = ?
     AND EXISTS (SELECT 1 FROM documents WHERE id = document_analysis_state.document_id AND org_id = ?)"""


def _row_to_state(row) -> DocumentAnalysisState:
    source = None
    if (
        row["chunks_source_analysis_id"] is not None
        and row["chunks_source_result_hash"] is not None
    ):
        source = DocumentChunkSource(
            row["document_id"],
            row["chunks_source_analysis_id"],
            row["chunks_source_result_hash"],
        )
    return DocumentAnalysisState(row["document_id"], row["current_analysis_id"], source)


async def read_document_analysis_state(
    db: aiosqlite.Connection, document_id: str, *, scope: AccessScope | None = None
) -> DocumentAnalysisState | None:
    """The document's state on the caller's connection, or None without a visible row."""
    effective_scope = scope if scope is not None else require_current_scope()
    access_sql, access_params = document_read_access_sql("d", effective_scope)
    cursor = await db.execute(
        f"""SELECT s.* FROM document_analysis_state s
            JOIN documents d ON d.id = s.document_id
            WHERE s.document_id = ? AND {access_sql}""",
        (document_id, *access_params),
    )
    row = await cursor.fetchone()
    return _row_to_state(row) if row else None


async def write_selection(
    db: aiosqlite.Connection, document_id: str, analysis_id: str | None
) -> None:
    """Make `analysis_id` the document's current analysis, without committing.

    None clears an existing selection and never creates a row. The chunk
    source is left as it is.

    Raises:
        sqlite3.IntegrityError: the analysis is gone, belongs to another
            document, or is outside the active tenant.
    """
    org_id = require_current_scope().org_id
    if analysis_id is None:
        await db.execute(_CLEAR_SELECTION_SQL, (document_id, org_id))
        return
    cursor = await db.execute(
        """SELECT 1 FROM analysis_jobs aj
           JOIN documents d ON d.id = aj.document_id
           WHERE aj.id = ? AND aj.document_id = ? AND aj.org_id = ? AND d.org_id = ?""",
        (analysis_id, document_id, org_id, org_id),
    )
    if await cursor.fetchone() is None:
        raise sqlite3.IntegrityError("Current analysis must belong to the document")
    await db.execute(_SELECT_SQL, (document_id, analysis_id))


async def adopt_selection(
    db: aiosqlite.Connection, document_id: str, analysis_id: str | None
) -> None:
    """Create the document's state row selecting `analysis_id`, if it has none.

    An existing row is left alone, so a selection made meanwhile is kept.
    Writers that create the row for another reason (a chunk source) call this
    first with the document's current analysis: the new row then keeps the
    analysis the fallback rule was giving, instead of hiding it behind a NULL
    selection. None does nothing.
    """
    org_id = require_current_scope().org_id
    if analysis_id is None:
        return
    cursor = await db.execute(
        """SELECT 1 FROM analysis_jobs aj
           JOIN documents d ON d.id = aj.document_id
           WHERE aj.id = ? AND aj.document_id = ? AND aj.org_id = ? AND d.org_id = ?""",
        (analysis_id, document_id, org_id, org_id),
    )
    if await cursor.fetchone() is None:
        raise sqlite3.IntegrityError("Current analysis must belong to the document")
    await db.execute(_ADOPT_SQL, (document_id, analysis_id))


async def write_chunk_source(
    db: aiosqlite.Connection, document_id: str, source: DocumentChunkSource | None
) -> None:
    """Record where the live chunks came from, without committing.

    None forgets it (the chunks count as stale) and never creates a row. The
    selection is left as it is.
    """
    org_id = require_current_scope().org_id
    if source is None:
        await db.execute(_CLEAR_CHUNK_SOURCE_SQL, (document_id, org_id))
        return
    cursor = await db.execute(
        "SELECT 1 FROM documents WHERE id = ? AND org_id = ?",
        (document_id, org_id),
    )
    if await cursor.fetchone() is None:
        raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
    await db.execute(
        _RECORD_CHUNK_SOURCE_SQL, (document_id, source.analysis_id, source.result_hash)
    )


class SqliteDocumentAnalysisRepository:
    """SQLite implementation of the DocumentAnalysisStateRepository port."""

    async def find_state(self, document_id: str) -> DocumentAnalysisState | None:
        scope = require_current_scope()
        async with get_connection() as db:
            return await read_document_analysis_state(db, document_id, scope=scope)

    async def find_states(self, document_ids: list[str]) -> dict[str, DocumentAnalysisState]:
        scope = require_current_scope()
        if not document_ids:
            return {}
        access_sql, access_params = document_read_access_sql("d", scope)
        placeholders = ",".join("?" for _ in document_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT s.* FROM document_analysis_state s
                    JOIN documents d ON d.id = s.document_id
                    WHERE {access_sql} AND s.document_id IN ({placeholders})""",
                (*access_params, *document_ids),
            )
            return {row["document_id"]: _row_to_state(row) for row in await cursor.fetchall()}
