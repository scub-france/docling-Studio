"""SQLite adapter for the cards of analysed documents (#486)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.document_card import DocumentCard
from persistence.database import get_connection

if TYPE_CHECKING:
    from collections.abc import Sequence

    import aiosqlite

_COLUMNS = (
    "analysis_id, document_id, applied_sequence, builder_version, title, passage, "
    "page_count, section_count, est_tokens, unreadable_sections"
)


def _placeholders(values: Sequence[str]) -> str:
    return ",".join("?" for _ in values)


def _to_card(row: aiosqlite.Row) -> DocumentCard:
    return DocumentCard(
        analysis_id=row["analysis_id"],
        document_id=row["document_id"],
        applied_sequence=row["applied_sequence"],
        builder_version=row["builder_version"],
        title=row["title"],
        passage=row["passage"],
        page_count=row["page_count"],
        section_count=row["section_count"],
        est_tokens=row["est_tokens"],
        unreadable_sections=row["unreadable_sections"],
    )


class SqliteDocumentCardRepository:
    """SQLite implementation of the `DocumentCardRepository` port."""

    async def upsert(self, card: DocumentCard) -> None:
        async with get_connection() as db:
            await db.execute(
                f"""INSERT INTO document_cards ({_COLUMNS}, built_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(analysis_id) DO UPDATE SET
                        document_id = excluded.document_id,
                        applied_sequence = excluded.applied_sequence,
                        builder_version = excluded.builder_version,
                        title = excluded.title,
                        passage = excluded.passage,
                        page_count = excluded.page_count,
                        section_count = excluded.section_count,
                        est_tokens = excluded.est_tokens,
                        unreadable_sections = excluded.unreadable_sections,
                        built_at = excluded.built_at
                    WHERE excluded.applied_sequence >= document_cards.applied_sequence""",
                (
                    card.analysis_id,
                    card.document_id,
                    card.applied_sequence,
                    card.builder_version,
                    card.title,
                    card.passage,
                    card.page_count,
                    card.section_count,
                    card.est_tokens,
                    card.unreadable_sections,
                    str(datetime.now(UTC)),
                ),
            )
            await db.commit()

    async def list_for_analyses(self, analysis_ids: Sequence[str]) -> list[DocumentCard]:
        if not analysis_ids:
            return []
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT {_COLUMNS} FROM document_cards
                    WHERE analysis_id IN ({_placeholders(analysis_ids)})""",
                tuple(analysis_ids),
            )
            cards = {row["analysis_id"]: _to_card(row) for row in await cursor.fetchall()}
        return [cards[analysis_id] for analysis_id in analysis_ids if analysis_id in cards]

    async def list_missing(self, analysis_ids: Sequence[str], builder_version: int) -> list[str]:
        if not analysis_ids:
            return []
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT analysis_id FROM document_cards
                    WHERE builder_version = ?
                      AND analysis_id IN ({_placeholders(analysis_ids)})""",
                (builder_version, *analysis_ids),
            )
            built = {row["analysis_id"] for row in await cursor.fetchall()}
        return [analysis_id for analysis_id in analysis_ids if analysis_id not in built]
