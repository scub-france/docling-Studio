"""Document-version repository — SQLite CRUD for frozen (analysis, chunks)
pairs (#267).
"""

from __future__ import annotations

import sqlite3

from domain.access_context import require_current_scope
from domain.models import DocumentVersion, DocumentVersionKind
from persistence.database import get_connection
from persistence.iso_datetime import require_iso


def _row_to_version(row) -> DocumentVersion:
    return DocumentVersion(
        id=row["id"],
        document_id=row["document_id"],
        kind=DocumentVersionKind(row["kind"]),
        analysis_id=row["analysis_id"],
        chunks_source_analysis_id=row["chunks_source_analysis_id"],
        chunks_source_result_hash=row["chunks_source_result_hash"],
        chunks_snapshot=row["chunks_snapshot"],
        summary=row["summary"] or "",
        created_at=require_iso(row["created_at"]),
        created_by_user_id=row["created_by_user_id"],
        created_by_name=row["created_by_name"],
    )


_INSERT_SQL = """INSERT INTO document_versions
    (id, document_id, kind, analysis_id, chunks_source_analysis_id, chunks_source_result_hash,
     chunks_snapshot, summary, created_at, created_by_user_id, created_by_name)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


class SqliteDocumentVersionRepository:
    """Persists `DocumentVersion` rows ordered newest-first per document."""

    async def insert(self, version: DocumentVersion) -> None:
        scope = require_current_scope()
        async with get_connection() as conn:
            cur = await conn.execute(
                "SELECT 1 FROM documents WHERE id = ? AND org_id = ?",
                (version.document_id, scope.org_id),
            )
            if await cur.fetchone() is None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            default_user_id = (
                None
                if scope.user_id == "system" and scope.auth_mode == "disabled"
                else scope.user_id
            )
            created_by_user_id = (
                version.created_by_user_id
                if version.created_by_user_id is not None
                else default_user_id
            )
            created_by_name = (
                version.created_by_name if version.created_by_name is not None else scope.actor_name
            )
            await conn.execute(
                _INSERT_SQL,
                (
                    version.id,
                    version.document_id,
                    version.kind.value,
                    version.analysis_id,
                    version.chunks_source_analysis_id,
                    version.chunks_source_result_hash,
                    version.chunks_snapshot,
                    version.summary,
                    str(version.created_at),
                    created_by_user_id,
                    created_by_name,
                ),
            )
            await conn.commit()

    async def find_by_id(self, version_id: str) -> DocumentVersion | None:
        scope = require_current_scope()
        async with get_connection() as conn:
            cur = await conn.execute(
                """SELECT v.* FROM document_versions v
                   WHERE v.id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = v.document_id AND d.org_id = ?
                     )""",
                (version_id, scope.org_id),
            )
            row = await cur.fetchone()
            return _row_to_version(row) if row else None

    async def find_for_document(self, document_id: str) -> list[DocumentVersion]:
        """Returns all versions for the document in the active tenant, newest-first."""
        scope = require_current_scope()
        async with get_connection() as conn:
            cur = await conn.execute(
                """SELECT v.* FROM document_versions v
                   WHERE v.document_id = ?
                     AND EXISTS (
                         SELECT 1 FROM documents d WHERE d.id = v.document_id AND d.org_id = ?
                     )
                   ORDER BY v.created_at DESC""",
                (document_id, scope.org_id),
            )
            rows = await cur.fetchall()
            return [_row_to_version(r) for r in rows]
