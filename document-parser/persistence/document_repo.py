"""Document repository — SQLite CRUD for documents table."""

from __future__ import annotations

from datetime import datetime

from domain.access_context import require_current_scope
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
        org_id=row["org_id"],
        created_by_user_id=row["created_by_user_id"],
        visibility=row["visibility"],
    )


class SqliteDocumentRepository:
    """SQLite implementation of the DocumentRepository port."""

    async def insert(self, doc: Document) -> None:
        """Persist a new document record scoped to the active tenant."""
        scope = require_current_scope()
        created_by = scope.user_id if doc.created_by_user_id == "system" else doc.created_by_user_id
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO documents (
                       id, filename, content_type, file_size, page_count,
                       storage_path, created_at, lifecycle_state, lifecycle_state_at,
                       is_sample, org_id, created_by_user_id, visibility
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                    scope.org_id,
                    created_by,
                    doc.visibility,
                ),
            )
            await db.commit()

    async def find_all(
        self, *, limit: int = 200, offset: int = 0, filename_like: str | None = None
    ) -> list[Document]:
        """Return documents in the active tenant ordered by creation date (newest first).

        `filename_like` keeps those whose filename contains it, case-folded
        (ASCII only — SQLite's `lower`).
        """
        scope = require_current_scope()
        where = "WHERE org_id = ? "
        params: tuple[object, ...] = (scope.org_id,)
        if filename_like:
            where += r"AND lower(filename) LIKE ? ESCAPE '\' "
            params = (scope.org_id, f"%{_escape_like(filename_like.lower())}%")
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents {where}ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
            rows = await cursor.fetchall()
            return [_row_to_document(r) for r in rows]

    async def find_by_id(self, doc_id: str) -> Document | None:
        """Find a document by its ID within the active tenant, or return None."""
        scope = require_current_scope()
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM documents WHERE id = ? AND org_id = ?",
                (doc_id, scope.org_id),
            )
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_sample(self) -> Document | None:
        """The sample document in the active tenant, or None while it has not been opened."""
        scope = require_current_scope()
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM documents WHERE is_sample = 1 AND org_id = ? "
                "ORDER BY created_at LIMIT 1",
                (scope.org_id,),
            )
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_by_ids(self, doc_ids: list[str]) -> dict[str, Document]:
        """Return the requested documents in the active tenant keyed by id, in a single query.

        Batches what would otherwise be one `find_by_id` per id (N+1) into a
        single `WHERE org_id = ? AND id IN (...)`. Missing or cross-tenant ids
        are simply absent from the mapping — callers default accordingly.
        """
        scope = require_current_scope()
        if not doc_ids:
            return {}
        placeholders = ",".join("?" for _ in doc_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE org_id = ? AND id IN ({placeholders})",
                (scope.org_id, *doc_ids),
            )
            rows = await cursor.fetchall()
            return {row["id"]: _row_to_document(row) for row in rows}

    async def update_page_count(self, doc_id: str, page_count: int) -> None:
        """Update the page count after conversion has determined it."""
        scope = require_current_scope()
        async with get_connection() as db:
            await db.execute(
                "UPDATE documents SET page_count = ? WHERE id = ? AND org_id = ?",
                (page_count, doc_id, scope.org_id),
            )
            await db.commit()

    async def update_lifecycle(
        self,
        doc_id: str,
        state: DocumentLifecycleState,
        at: datetime,
    ) -> None:
        """Persist a lifecycle state transition for a document in the active tenant.

        Callers must have already validated the transition via
        `Document.transition_to()` — this method does not check the
        transition graph; it just writes.
        """
        scope = require_current_scope()
        async with get_connection() as db:
            await db.execute(
                "UPDATE documents SET lifecycle_state = ?, lifecycle_state_at = ? "
                "WHERE id = ? AND org_id = ?",
                (state.value, str(at), doc_id, scope.org_id),
            )
            await db.commit()

    async def delete(self, doc_id: str) -> bool:
        """Delete a document by ID within the active tenant. Returns True if removed."""
        scope = require_current_scope()
        async with get_connection() as db:
            cursor = await db.execute(
                "DELETE FROM documents WHERE id = ? AND org_id = ?",
                (doc_id, scope.org_id),
            )
            await db.commit()
            return cursor.rowcount > 0
