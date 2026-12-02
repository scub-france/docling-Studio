"""Google Drive document link repository — multitenant SQLite CRUD on `drive_document_links`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.google_drive import DriveDocumentLink
from persistence.database import get_connection

if TYPE_CHECKING:
    from collections.abc import Sequence

    import aiosqlite


def _row_to_link(row: aiosqlite.Row) -> DriveDocumentLink:
    return DriveDocumentLink(
        org_id=row["org_id"],
        user_id=row["user_id"],
        drive_file_id=row["drive_file_id"],
        pdf_name=row["pdf_name"],
        pdf_size_bytes=row["pdf_size_bytes"],
        sister_file_id=row["sister_file_id"],
        sister_md5=row["sister_md5"],
        document_id=row["document_id"],
        analysis_id=row["analysis_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class SqliteDriveDocumentLinkRepository:
    """SQLite implementation of the `DriveDocumentLinkRepository` port."""

    async def get(self, org_id: str, user_id: str, drive_file_id: str) -> DriveDocumentLink | None:
        """Fetch a Drive document link strictly scoped by `(org_id, user_id, drive_file_id)`."""
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT * FROM drive_document_links
                   WHERE org_id = ? AND user_id = ? AND drive_file_id = ?""",
                (org_id, user_id, drive_file_id),
            )
            row = await cursor.fetchone()
            return _row_to_link(row) if row is not None else None

    async def list_for_files(
        self,
        org_id: str,
        user_id: str,
        drive_file_ids: Sequence[str],
    ) -> dict[str, DriveDocumentLink]:
        """Batch-fetch links for `drive_file_ids` under `(org_id, user_id)`, keyed by `drive_file_id`."""
        if not drive_file_ids:
            return {}
        unique_ids = tuple(dict.fromkeys(drive_file_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT * FROM drive_document_links
                    WHERE org_id = ? AND user_id = ? AND drive_file_id IN ({placeholders})""",
                (org_id, user_id, *unique_ids),
            )
            rows = await cursor.fetchall()
            return {row["drive_file_id"]: _row_to_link(row) for row in rows}

    async def find_by_document_id(self, document_id: str) -> DriveDocumentLink | None:
        """Find the Drive link associated with `document_id`, or return None."""
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT * FROM drive_document_links
                   WHERE document_id = ?
                   ORDER BY updated_at DESC, created_at DESC
                   LIMIT 1""",
                (document_id,),
            )
            row = await cursor.fetchone()
            return _row_to_link(row) if row is not None else None

    async def upsert(self, link: DriveDocumentLink) -> None:
        """Insert or update a `(org_id, user_id, drive_file_id)` Drive document link."""
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO drive_document_links (
                       org_id, user_id, drive_file_id, pdf_name, pdf_size_bytes,
                       sister_file_id, sister_md5, document_id, analysis_id,
                       created_at, updated_at
                   ) VALUES (
                       ?, ?, ?, ?, ?,
                       ?, ?, ?, ?,
                       COALESCE(NULLIF(?, ''), datetime('now')),
                       COALESCE(NULLIF(?, ''), datetime('now'))
                   )
                   ON CONFLICT(org_id, user_id, drive_file_id) DO UPDATE SET
                       pdf_name       = excluded.pdf_name,
                       pdf_size_bytes = excluded.pdf_size_bytes,
                       sister_file_id = excluded.sister_file_id,
                       sister_md5     = excluded.sister_md5,
                       document_id    = excluded.document_id,
                       analysis_id    = excluded.analysis_id,
                       updated_at     = excluded.updated_at""",
                (
                    link.org_id,
                    link.user_id,
                    link.drive_file_id,
                    link.pdf_name,
                    link.pdf_size_bytes,
                    link.sister_file_id,
                    link.sister_md5,
                    link.document_id,
                    link.analysis_id,
                    link.created_at,
                    link.updated_at,
                ),
            )
            await db.commit()

    async def delete_by_document_id(self, document_id: str) -> bool:
        """Delete any Drive document link for `document_id`. Returns True when a row was removed."""
        async with get_connection() as db:
            cursor = await db.execute(
                "DELETE FROM drive_document_links WHERE document_id = ?",
                (document_id,),
            )
            await db.commit()
            return cursor.rowcount > 0
