"""SQLite adapter for the verified pages of an analysis (#459)."""

from __future__ import annotations

from domain.page_review import PageReview
from persistence.database import get_connection
from persistence.iso_datetime import require_iso


def _to_review(row) -> PageReview:
    return PageReview(
        analysis_id=row["analysis_id"],
        page_number=row["page_number"],
        content_hash=row["content_hash"],
        verified_at=require_iso(row["verified_at"]),
        modified_since=bool(row["modified_since"]),
    )


class SqlitePageReviewRepository:
    """SQLite implementation of the `PageReviewRepository` port."""

    async def list_for_analysis(self, analysis_id: str) -> list[PageReview]:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM analysis_page_reviews WHERE analysis_id = ? ORDER BY page_number",
                (analysis_id,),
            )
            return [_to_review(row) for row in await cursor.fetchall()]

    async def save(self, review: PageReview) -> None:
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO analysis_page_reviews
                       (analysis_id, page_number, content_hash, modified_since, verified_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(analysis_id, page_number) DO UPDATE SET
                       content_hash = excluded.content_hash,
                       modified_since = excluded.modified_since,
                       verified_at = excluded.verified_at""",
                (
                    review.analysis_id,
                    review.page_number,
                    review.content_hash,
                    int(review.modified_since),
                    str(review.verified_at),
                ),
            )
            await db.commit()

    async def delete(self, analysis_id: str, page_number: int) -> None:
        async with get_connection() as db:
            await db.execute(
                "DELETE FROM analysis_page_reviews WHERE analysis_id = ? AND page_number = ?",
                (analysis_id, page_number),
            )
            await db.commit()

    async def set_modified_since(self, analysis_id: str, modified: dict[int, bool]) -> None:
        if not modified:
            return
        async with get_connection() as db:
            await db.executemany(
                """UPDATE analysis_page_reviews SET modified_since = ?
                   WHERE analysis_id = ? AND page_number = ?""",
                [(int(flag), analysis_id, page) for page, flag in modified.items()],
            )
            await db.commit()

    async def count_verified(self, analysis_ids: list[str]) -> dict[str, int]:
        if not analysis_ids:
            return {}
        placeholders = ",".join("?" for _ in analysis_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT analysis_id, COUNT(*) AS verified FROM analysis_page_reviews
                    WHERE modified_since = 0 AND analysis_id IN ({placeholders})
                    GROUP BY analysis_id""",
                tuple(analysis_ids),
            )
            return {row["analysis_id"]: row["verified"] for row in await cursor.fetchall()}
