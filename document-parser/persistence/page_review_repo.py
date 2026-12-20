"""SQLite adapter for the verified pages of an analysis (#459)."""

from __future__ import annotations

from domain.access_context import require_current_scope
from domain.page_review import PageReview
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection
from persistence.iso_datetime import require_iso


def _to_review(row) -> PageReview:
    return PageReview(
        analysis_id=row["analysis_id"],
        page_number=row["page_number"],
        content_hash=row["content_hash"],
        verified_at=require_iso(row["verified_at"]),
        modified_since=bool(row["modified_since"]),
        verified_by_user_id=row["verified_by_user_id"],
        verified_by_name=row["verified_by_name"],
    )


class SqlitePageReviewRepository:
    """SQLite implementation of the `PageReviewRepository` port."""

    async def list_for_analysis(self, analysis_id: str) -> list[PageReview]:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT r.* FROM analysis_page_reviews r
                   JOIN analysis_jobs aj ON aj.id = r.analysis_id
                   JOIN documents d ON d.id = aj.document_id
                   WHERE r.analysis_id = ? AND aj.org_id = ? AND {access_sql}
                   ORDER BY r.page_number""",
                (analysis_id, scope.org_id, *access_params),
            )
            return [_to_review(row) for row in await cursor.fetchall()]

    async def save(self, review: PageReview) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT 1 FROM analysis_jobs aj
                    JOIN documents d ON d.id = aj.document_id
                    WHERE aj.id = ? AND aj.org_id = ? AND {access_sql}""",
                (review.analysis_id, scope.org_id, *access_params),
            )
            if await cursor.fetchone() is None:
                return
            verified_by_user_id = (
                None
                if scope.user_id == "system" and scope.auth_mode == "disabled"
                else scope.user_id
            )
            verified_by_name = scope.actor_name
            await db.execute(
                """INSERT INTO analysis_page_reviews
                       (analysis_id, page_number, content_hash, modified_since, verified_at,
                        verified_by_user_id, verified_by_name)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(analysis_id, page_number) DO UPDATE SET
                       content_hash = excluded.content_hash,
                       modified_since = excluded.modified_since,
                       verified_at = excluded.verified_at,
                       verified_by_user_id = excluded.verified_by_user_id,
                       verified_by_name = excluded.verified_by_name""",
                (
                    review.analysis_id,
                    review.page_number,
                    review.content_hash,
                    int(review.modified_since),
                    str(review.verified_at),
                    verified_by_user_id,
                    verified_by_name,
                ),
            )
            await db.commit()

    async def delete(self, analysis_id: str, page_number: int) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            await db.execute(
                f"""DELETE FROM analysis_page_reviews
                   WHERE analysis_id = ? AND page_number = ?
                     AND EXISTS (
                         SELECT 1 FROM analysis_jobs aj
                         JOIN documents d ON d.id = aj.document_id
                         WHERE aj.id = analysis_page_reviews.analysis_id
                           AND aj.org_id = ? AND {access_sql}
                     )""",
                (analysis_id, page_number, scope.org_id, *access_params),
            )
            await db.commit()

    async def set_modified_since(self, analysis_id: str, modified: dict[int, bool]) -> None:
        scope = require_current_scope()
        if not modified:
            return
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            await db.executemany(
                f"""UPDATE analysis_page_reviews SET modified_since = ?
                   WHERE analysis_id = ? AND page_number = ?
                     AND EXISTS (
                         SELECT 1 FROM analysis_jobs aj
                         JOIN documents d ON d.id = aj.document_id
                         WHERE aj.id = analysis_page_reviews.analysis_id
                           AND aj.org_id = ? AND {access_sql}
                     )""",
                [
                    (int(flag), analysis_id, page, scope.org_id, *access_params)
                    for page, flag in modified.items()
                ],
            )
            await db.commit()

    async def count_verified(self, analysis_ids: list[str]) -> dict[str, int]:
        scope = require_current_scope()
        if not analysis_ids:
            return {}
        access_sql, access_params = document_read_access_sql("d", scope)
        placeholders = ",".join("?" for _ in analysis_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT r.analysis_id, COUNT(*) AS verified
                    FROM analysis_page_reviews r
                    JOIN analysis_jobs aj ON aj.id = r.analysis_id
                    JOIN documents d ON d.id = aj.document_id
                    WHERE r.modified_since = 0 AND aj.org_id = ? AND {access_sql}
                      AND r.analysis_id IN ({placeholders})
                    GROUP BY r.analysis_id""",
                (scope.org_id, *access_params, *analysis_ids),
            )
            return {row["analysis_id"]: row["verified"] for row in await cursor.fetchall()}
