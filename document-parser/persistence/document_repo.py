"""Document repository — SQLite CRUD for documents table."""

from __future__ import annotations

from datetime import datetime

from domain.models import Document
from domain.value_objects import DocumentLifecycleState
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso, require_iso


def _escape_like(text: str) -> str:
    """Make `%`, `_` and the escape itself match literally in a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _row_to_document(row) -> Document:
    created = require_iso(row["created_at"])
    # The schema defines both lifecycle columns inline (#279 schema
    # reset), so direct access is always safe.
    lifecycle_value = row["lifecycle_state"]
    lifecycle_state = (
        DocumentLifecycleState(lifecycle_value)
        if lifecycle_value
        else DocumentLifecycleState.UPLOADED
    )
    lifecycle_state_at = parse_iso(row["lifecycle_state_at"])
    return Document(
        id=row["id"],
        filename=row["filename"],
        content_type=row["content_type"],
        file_size=row["file_size"],
        page_count=row["page_count"],
        storage_path=row["storage_path"],
        created_at=created,
        lifecycle_state=lifecycle_state,
        lifecycle_state_at=lifecycle_state_at,
        is_sample=bool(row["is_sample"]),
    )


class SqliteDocumentRepository:
    """SQLite implementation of the DocumentRepository port."""

    async def insert(self, doc: Document) -> None:
        """Persist a new document record."""
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO documents (
                       id, filename, content_type, file_size, page_count,
                       storage_path, created_at, lifecycle_state, lifecycle_state_at,
                       is_sample
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    doc.id,
                    doc.filename,
                    doc.content_type,
                    doc.file_size,
                    doc.page_count,
                    doc.storage_path,
                    str(doc.created_at),
                    doc.lifecycle_state.value,
                    str(doc.lifecycle_state_at) if doc.lifecycle_state_at else None,
                    int(doc.is_sample),
                ),
            )
            await db.commit()

    async def find_all(
        self, *, limit: int | None = None, offset: int = 0, filename_like: str | None = None
    ) -> list[Document]:
        """Return documents newest first, ordered by ID when creation times match.

        `filename_like` keeps those whose filename contains it, case-folded
        (ASCII only — SQLite's `lower`).
        """
        where, params = "", ()
        if filename_like:
            where = r"WHERE lower(filename) LIKE ? ESCAPE '\' "
            params = (f"%{_escape_like(filename_like.lower())}%",)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents {where}ORDER BY created_at DESC, id LIMIT ? OFFSET ?",
                (*params, -1 if limit is None else limit, offset),
            )
            rows = await cursor.fetchall()
            return [_row_to_document(r) for r in rows]

    async def find_by_id(self, doc_id: str) -> Document | None:
        """Find a document by its ID, or return None."""
        async with get_connection() as db:
            cursor = await db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,))
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_sample(self) -> Document | None:
        """The sample document, or None while it has not been opened."""
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM documents WHERE is_sample = 1 ORDER BY created_at LIMIT 1"
            )
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_by_ids(self, doc_ids: list[str]) -> dict[str, Document]:
        """Return the requested documents keyed by id, in a single query.

        Batches what would otherwise be one `find_by_id` per id (N+1) into a
        single `WHERE id IN (...)`. Missing ids are simply absent from the
        mapping — callers default accordingly.
        """
        if not doc_ids:
            return {}
        placeholders = ",".join("?" for _ in doc_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE id IN ({placeholders})",
                tuple(doc_ids),
            )
            rows = await cursor.fetchall()
            return {row["id"]: _row_to_document(row) for row in rows}

    async def update_page_count(self, doc_id: str, page_count: int) -> None:
        """Update the page count after conversion has determined it."""
        async with get_connection() as db:
            await db.execute(
                "UPDATE documents SET page_count = ? WHERE id = ?",
                (page_count, doc_id),
            )
            await db.commit()

    async def update_lifecycle(
        self,
        doc_id: str,
        state: DocumentLifecycleState,
        at: datetime,
    ) -> None:
        """Persist a lifecycle state transition for a document.

        Callers must have already validated the transition via
        `Document.transition_to()` — this method does not check the
        transition graph; it just writes.
        """
        async with get_connection() as db:
            await db.execute(
                "UPDATE documents SET lifecycle_state = ?, lifecycle_state_at = ? WHERE id = ?",
                (state.value, str(at), doc_id),
            )
            await db.commit()

    async def delete(self, doc_id: str) -> bool:
        """Delete a document by ID. Returns True if a row was removed."""
        async with get_connection() as db:
            cursor = await db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            await db.commit()
            return cursor.rowcount > 0
