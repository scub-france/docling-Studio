"""SQLite adapter for the tags documents carry (#485)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.tags import Tag, TagCount
from persistence.database import get_connection

if TYPE_CHECKING:
    from collections.abc import Sequence


def _placeholders(values: Sequence[str]) -> str:
    return ",".join("?" for _ in values)


class SqliteTagRepository:
    """SQLite implementation of the `TagRepository` port."""

    async def add(self, document_ids: Sequence[str], tag: Tag) -> None:
        created_at = str(datetime.now(UTC))
        async with get_connection() as db:
            await db.executemany(
                """INSERT OR IGNORE INTO document_tags (document_id, tag_key, label, created_at)
                   VALUES (?, ?, ?, ?)""",
                [(document_id, tag.key, tag.label, created_at) for document_id in document_ids],
            )
            await db.commit()

    async def remove(self, document_ids: Sequence[str], key: str) -> None:
        if not document_ids:
            return
        async with get_connection() as db:
            await db.execute(
                f"""DELETE FROM document_tags
                    WHERE tag_key = ? AND document_id IN ({_placeholders(document_ids)})""",
                (key, *document_ids),
            )
            await db.commit()

    async def find_label(self, key: str) -> str | None:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT label FROM document_tags WHERE tag_key = ? LIMIT 1", (key,)
            )
            row = await cursor.fetchone()
            return row["label"] if row else None

    async def list_document_ids(self, key: str) -> list[str]:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT document_id FROM document_tags WHERE tag_key = ? ORDER BY document_id",
                (key,),
            )
            return [row["document_id"] for row in await cursor.fetchall()]

    async def list_with_counts(self) -> list[TagCount]:
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT tag_key, MIN(label) AS label, COUNT(*) AS documents
                   FROM document_tags GROUP BY tag_key ORDER BY tag_key"""
            )
            return [
                TagCount(tag=Tag(key=row["tag_key"], label=row["label"]), count=row["documents"])
                for row in await cursor.fetchall()
            ]

    async def list_for_documents(self, document_ids: Sequence[str]) -> dict[str, tuple[str, ...]]:
        if not document_ids:
            return {}
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT document_id, label FROM document_tags
                    WHERE document_id IN ({_placeholders(document_ids)})
                    ORDER BY tag_key""",
                tuple(document_ids),
            )
            labels: dict[str, list[str]] = {}
            for row in await cursor.fetchall():
                labels.setdefault(row["document_id"], []).append(row["label"])
            return {document_id: tuple(found) for document_id, found in labels.items()}
