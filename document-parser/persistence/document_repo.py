"""Document repository — SQLite CRUD for documents table."""

from __future__ import annotations

from datetime import datetime

from domain.access_context import require_current_scope
from domain.models import Document
from domain.value_objects import DocumentLifecycleState
from persistence.access_sql import document_read_access_sql, document_trash_access_sql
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
    keys = row.keys()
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
        workspace_id=row["workspace_id"],
        deleted_at=parse_iso(row["deleted_at"]) if "deleted_at" in keys else None,
        deleted_by_user_id=row["deleted_by_user_id"] if "deleted_by_user_id" in keys else None,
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
                       is_sample, org_id, created_by_user_id, visibility, workspace_id
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                    doc.workspace_id,
                ),
            )
            await db.commit()
        doc.org_id = scope.org_id
        doc.created_by_user_id = created_by

    async def find_all(
        self,
        *,
        limit: int = 200,
        offset: int = 0,
        filename_like: str | None = None,
        workspace_id: str | None = None,
    ) -> list[Document]:
        """Return documents visible to the active scope ordered by creation date (newest first).

        `filename_like` keeps those whose filename contains it, case-folded
        (ASCII only — SQLite's `lower`). `workspace_id="__unassigned__"` keeps
        documents with `workspace_id IS NULL`.
        """
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("documents", scope)
        where = f"WHERE {access_sql} "
        params: list[object] = list(access_params)
        if filename_like:
            where += r"AND lower(filename) LIKE ? ESCAPE '\' "
            params.append(f"%{_escape_like(filename_like.lower())}%")
        if workspace_id == "__unassigned__":
            where += "AND workspace_id IS NULL "
        elif workspace_id:
            where += "AND workspace_id = ? "
            params.append(workspace_id)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents {where}ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
            rows = await cursor.fetchall()
            return [_row_to_document(r) for r in rows]

    async def find_by_id(self, doc_id: str) -> Document | None:
        """Find an active document by its ID visible to the active scope, or return None."""
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE id = ? AND {access_sql}",
                (doc_id, *access_params),
            )
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_by_id_including_deleted(self, doc_id: str) -> Document | None:
        """Find an active or trashed document by ID visible to the active scope, or return None."""
        scope = require_current_scope()
        active_sql, active_params = document_read_access_sql("documents", scope)
        trash_sql, trash_params = document_trash_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE id = ? AND (({active_sql}) OR ({trash_sql}))",
                (doc_id, *active_params, *trash_params),
            )
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_trash(
        self,
        *,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Document]:
        """Return soft-deleted documents visible in Trash to the active scope (newest deleted first)."""
        scope = require_current_scope()
        trash_sql, trash_params = document_trash_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE {trash_sql} "
                "ORDER BY deleted_at DESC, created_at DESC LIMIT ? OFFSET ?",
                (*trash_params, limit, offset),
            )
            rows = await cursor.fetchall()
            return [_row_to_document(r) for r in rows]

    async def find_sample(self) -> Document | None:
        """The sample document visible to the active scope, or None while unopened."""
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE is_sample = 1 AND {access_sql} "
                "ORDER BY created_at LIMIT 1",
                access_params,
            )
            row = await cursor.fetchone()
            return _row_to_document(row) if row else None

    async def find_by_ids(self, doc_ids: list[str]) -> dict[str, Document]:
        """Return the requested documents visible to the active scope keyed by id.

        Batches what would otherwise be one `find_by_id` per id (N+1) into a
        single query. Missing, cross-tenant, or unshared private ids are simply
        absent from the mapping — callers default accordingly.
        """
        scope = require_current_scope()
        if not doc_ids:
            return {}
        access_sql, access_params = document_read_access_sql("documents", scope)
        placeholders = ",".join("?" for _ in doc_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT * FROM documents WHERE {access_sql} AND id IN ({placeholders})",
                (*access_params, *doc_ids),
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

    async def update_visibility(self, doc_id: str, visibility: str) -> Document | None:
        """Update a document's visibility within the active tenant and return the updated record."""
        return await self.update_access(doc_id, visibility=visibility)

    async def update_access(
        self,
        doc_id: str,
        *,
        visibility: str | None = None,
        workspace_id: str | None = None,
        update_workspace: bool = False,
    ) -> Document | None:
        """Partially update visibility and/or workspace assignment within the active tenant."""
        scope = require_current_scope()
        sets: list[str] = []
        params: list[object] = []
        if visibility is not None:
            sets.append("visibility = ?")
            params.append(visibility)
        if update_workspace:
            sets.append("workspace_id = ?")
            params.append(workspace_id)
        async with get_connection() as db:
            if sets:
                cursor = await db.execute(
                    f"UPDATE documents SET {', '.join(sets)} "
                    "WHERE id = ? AND org_id = ? AND deleted_at IS NULL",
                    (*params, doc_id, scope.org_id),
                )
                if cursor.rowcount == 0:
                    await db.commit()
                    return None
                await db.commit()
            read_cursor = await db.execute(
                "SELECT * FROM documents WHERE id = ? AND org_id = ? AND deleted_at IS NULL",
                (doc_id, scope.org_id),
            )
            row = await read_cursor.fetchone()
            return _row_to_document(row) if row else None

    async def soft_delete(
        self,
        doc_id: str,
        *,
        deleted_at: datetime,
        deleted_by_user_id: str,
    ) -> bool:
        """Mark an active document soft-deleted in Trash. Returns True if updated."""
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"UPDATE documents SET deleted_at = ?, deleted_by_user_id = ? "
                f"WHERE id = ? AND {access_sql}",
                (str(deleted_at), deleted_by_user_id, doc_id, *access_params),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def restore(self, doc_id: str) -> Document | None:
        """Restore a soft-deleted document visible in Trash to the active scope."""
        scope = require_current_scope()
        trash_sql, trash_params = document_trash_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"UPDATE documents SET deleted_at = NULL, deleted_by_user_id = NULL "
                f"WHERE id = ? AND {trash_sql}",
                (doc_id, *trash_params),
            )
            if cursor.rowcount == 0:
                await db.commit()
                return None
            await db.commit()
            read_cursor = await db.execute(
                "SELECT * FROM documents WHERE id = ? AND org_id = ? AND deleted_at IS NULL",
                (doc_id, scope.org_id),
            )
            row = await read_cursor.fetchone()
            return _row_to_document(row) if row else None

    async def update_owner(self, doc_id: str, owner_user_id: str) -> Document | None:
        """Transfer a document's owner (`created_by_user_id`) within the active tenant."""
        scope = require_current_scope()
        async with get_connection() as db:
            cursor = await db.execute(
                "UPDATE documents SET created_by_user_id = ? WHERE id = ? AND org_id = ?",
                (owner_user_id, doc_id, scope.org_id),
            )
            await db.commit()
            if cursor.rowcount == 0:
                return None
            read_cursor = await db.execute(
                "SELECT * FROM documents WHERE id = ? AND org_id = ?",
                (doc_id, scope.org_id),
            )
            row = await read_cursor.fetchone()
            return _row_to_document(row) if row else None

    async def delete(self, doc_id: str) -> bool:
        """Permanently delete an active or trashed document visible to the active scope."""
        scope = require_current_scope()
        active_sql, active_params = document_read_access_sql("documents", scope)
        trash_sql, trash_params = document_trash_access_sql("documents", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"DELETE FROM documents WHERE id = ? AND (({active_sql}) OR ({trash_sql}))",
                (doc_id, *active_params, *trash_params),
            )
            await db.commit()
            return cursor.rowcount > 0
