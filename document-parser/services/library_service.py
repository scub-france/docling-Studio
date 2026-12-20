"""Library (#460) — what the documents list shows of each document's analyses,
and which one is the current one."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.exceptions import AnalysisNotSelectableError
from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.authorization import AccessScope
    from domain.models import AnalysisJob
    from domain.ports import (
        AnalysisRepository,
        CurrentAnalysisReader,
        CurrentAnalysisResultReader,
        DocumentRepository,
        GraphWriter,
        PageReviewRepository,
    )

logger = logging.getLogger(__name__)


class LibraryNotFoundError(ServiceError):
    """The document, or the analysis in it, does not exist."""

    http_status = 404


class AnalysisCannotBeCurrentError(ServiceError):
    """The analysis cannot be the current one: it did not complete
    (`AnalysisJob.can_be_current`). One that is gone is a
    `LibraryNotFoundError`."""

    http_status = 409


@dataclass(frozen=True)
class DocumentAnalysisOverview:
    """The analyses of one document, as its row in the library sums them up."""

    document_id: str
    # The analysis every document feature reads by default.
    current_analysis_id: str | None
    analysis_count: int
    # The most recent analysis, whatever its status, without its content.
    latest: AnalysisJob | None
    # Pages of the current analysis verified and unchanged since (#459).
    verified_page_count: int


class LibraryService:
    def __init__(
        self,
        *,
        document_repo: DocumentRepository,
        analysis_repo: AnalysisRepository,
        current_analysis: CurrentAnalysisReader,
        review_repo: PageReviewRepository,
        results: CurrentAnalysisResultReader,
        graph_writer: GraphWriter | None = None,
    ) -> None:
        self._documents = document_repo
        self._analyses = analysis_repo
        self._current = current_analysis
        self._reviews = review_repo
        self._results = results
        self._graph_writer = graph_writer

    async def read_overview(self, *, scope: AccessScope) -> list[DocumentAnalysisOverview]:
        """One entry per document the documents list holds, in the same order.

        A fixed number of queries whatever the count, and no analysis content.
        """
        document_ids = [document.id for document in await self._documents.find_all(scope=scope)]
        current = await self._current.find_current_analysis_ids(document_ids, scope=scope)
        counts = await self._analyses.count_by_document(document_ids, scope=scope)
        latest = await self._analyses.find_latest_summaries(document_ids, scope=scope)
        verified = await self._reviews.count_verified(list(current.values()), scope=scope)
        return [
            DocumentAnalysisOverview(
                document_id=document_id,
                current_analysis_id=current.get(document_id),
                analysis_count=counts.get(document_id, 0),
                latest=latest.get(document_id),
                verified_page_count=verified.get(current.get(document_id, ""), 0),
            )
            for document_id in document_ids
        ]

    async def select_current(
        self, document_id: str, analysis_id: str, *, scope: AccessScope
    ) -> str:
        """Make a completed analysis of the document its current one.

        Only the selection changes: the chunks stay, and read as stale when
        they were made from another analysis.
        """
        document = await self._documents.find_by_id(document_id, scope=scope)
        if document is None:
            raise LibraryNotFoundError(f"Document not found: {document_id}")
        analysis = await self._analyses.find_by_id(analysis_id, scope=scope)
        if analysis is None or analysis.document_id != document_id:
            raise LibraryNotFoundError(f"Analysis not found: {analysis_id}")
        if not analysis.can_be_current():
            raise AnalysisCannotBeCurrentError("Only a completed analysis can be made current")
        try:
            await self._analyses.select_as_current(document_id, analysis_id, scope=scope)
        except AnalysisNotSelectableError as exc:
            # Deleted between the check and the write.
            raise LibraryNotFoundError(f"Analysis not found: {analysis_id}") from exc
        if analysis.has_docling_document():
            await self._refresh_graph(document_id, document.filename, analysis_id, scope=scope)
        return analysis_id

    async def _refresh_graph(
        self, document_id: str, filename: str, analysis_id: str, *, scope: AccessScope
    ) -> None:
        """Mirror the newly current analysis, with its saved edits, into the
        graph store, when one is wired."""
        if self._graph_writer is None:
            return
        try:
            snapshot = await self._results.load_editor(document_id, analysis_id, scope=scope)
            await self._graph_writer.write_document_tree(
                doc_id=document_id,
                filename=filename,
                document_json=snapshot.projection.document_json,
                org_id=scope.org_id,
            )
        except Exception:
            # SQLite is authoritative; the graph is a rebuildable projection.
            logger.exception("Graph refresh failed after selecting %s", analysis_id)
