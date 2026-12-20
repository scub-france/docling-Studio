"""Verified pages (#459) — mark the pages of an analysis as checked."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.models import AnalysisStatus
from domain.page_review import (
    PageReview,
    PageReviewNotFoundError,
    PageReviewState,
    PageReviewUnavailableError,
    hash_pages,
)

if TYPE_CHECKING:
    from domain.authorization import AccessScope
    from domain.models import AnalysisJob
    from domain.ports import (
        AnalysisRepository,
        CurrentAnalysisResultReader,
        PageReviewRepository,
    )

logger = logging.getLogger(__name__)


class PageReviewService:
    """Keeps which pages of an analysis were verified, and whether they still
    hold what was verified.

    A page is compared through its fingerprint in the result the reader sees:
    the analysis with its saved edits. The stored "modified since" flags are
    brought up to date on every read and after every saved edit, so listings
    can count verified pages without loading any result.
    """

    def __init__(
        self,
        *,
        analysis_repo: AnalysisRepository,
        review_repo: PageReviewRepository,
        results: CurrentAnalysisResultReader,
    ) -> None:
        self._analyses = analysis_repo
        self._reviews = review_repo
        self._results = results

    async def read(self, analysis_id: str, *, scope: AccessScope) -> PageReviewState:
        job = await self._require_analysis(analysis_id, scope=scope)
        return await self._sync(
            job.id, await self._hash_current_pages(job, scope=scope), scope=scope
        )

    async def verify(
        self, analysis_id: str, page_number: int, *, scope: AccessScope
    ) -> PageReviewState:
        job = await self._require_completed(analysis_id, scope=scope)
        hashes = await self._hash_current_pages(job, scope=scope)
        if page_number not in hashes:
            raise PageReviewNotFoundError(f"This analysis has no page {page_number}")
        await self._reviews.save(
            PageReview(
                analysis_id=job.id,
                page_number=page_number,
                content_hash=hashes[page_number],
                verified_at=datetime.now(UTC),
            ),
            scope=scope,
        )
        return await self._sync(job.id, hashes, scope=scope)

    async def unverify(
        self, analysis_id: str, page_number: int, *, scope: AccessScope
    ) -> PageReviewState:
        job = await self._require_analysis(analysis_id, scope=scope)
        hashes = await self._hash_current_pages(job, scope=scope)
        if page_number not in hashes:
            raise PageReviewNotFoundError(f"This analysis has no page {page_number}")
        await self._reviews.delete(job.id, page_number, scope=scope)
        return await self._sync(job.id, hashes, scope=scope)

    async def count_verified(
        self, analysis_ids: list[str], *, scope: AccessScope
    ) -> dict[str, int]:
        """Pages verified and unchanged since, for each analysis that has any."""
        return await self._reviews.count_verified(analysis_ids, scope=scope)

    async def on_result_saved(
        self, analysis_id: str, pages_json: str, *, scope: AccessScope
    ) -> None:
        """A saved edit changed the result of `analysis_id`: bring the flags of
        its verified pages up to date."""
        await self._sync(analysis_id, hash_pages(pages_json), scope=scope)

    async def _sync(
        self, analysis_id: str, hashes: dict[int, str], *, scope: AccessScope
    ) -> PageReviewState:
        """The reviews of an analysis against the pages it holds now, with the
        stored flags corrected where they no longer say the truth."""
        stored = await self._reviews.list_for_analysis(analysis_id, scope=scope)
        current = [
            replace(review, modified_since=hashes.get(review.page_number) != review.content_hash)
            for review in stored
        ]
        changed = {
            now.page_number: now.modified_since
            for before, now in zip(stored, current, strict=True)
            if before.modified_since != now.modified_since
        }
        await self._reviews.set_modified_since(analysis_id, changed, scope=scope)
        return PageReviewState(
            analysis_id=analysis_id, page_count=len(hashes), reviews=tuple(current)
        )

    async def _hash_current_pages(self, job: AnalysisJob, *, scope: AccessScope) -> dict[int, str]:
        """Fingerprints of the pages as the reader sees them: with the saved
        edits when the analysis kept its Docling document, as converted
        otherwise (nothing can edit such an analysis)."""
        if job.status != AnalysisStatus.COMPLETED:
            return {}
        if not job.has_docling_document():
            return hash_pages(job.pages_json)
        snapshot = await self._results.load_editor(job.document_id, job.id, scope=scope)
        return hash_pages(snapshot.projection.pages_json)

    async def _require_analysis(self, analysis_id: str, *, scope: AccessScope) -> AnalysisJob:
        job = await self._analyses.find_by_id(analysis_id, scope=scope)
        if job is None:
            raise PageReviewNotFoundError(f"Analysis not found: {analysis_id}")
        return job

    async def _require_completed(self, analysis_id: str, *, scope: AccessScope) -> AnalysisJob:
        job = await self._require_analysis(analysis_id, scope=scope)
        if job.status != AnalysisStatus.COMPLETED:
            raise PageReviewUnavailableError("Only a completed analysis can be verified")
        return job
