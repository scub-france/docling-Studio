"""Sample document — the ready-made analysis a first visit can open (#458)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from services.errors import ServiceError

if TYPE_CHECKING:
    from domain.authorization import AccessScope
    from domain.models import Document
    from domain.ports import CurrentAnalysisReader, SampleDocumentSource
    from domain.value_objects import SampleDescription
    from services.analysis_service import AnalysisService
    from services.document_service import DocumentService

logger = logging.getLogger(__name__)


class SampleUnavailableError(ServiceError):
    """The shipped sample could not be turned into a document."""

    http_status = 500


@dataclass(frozen=True)
class SampleOffer:
    """The sample as the library offers it: what it is, and the document it
    became once opened."""

    description: SampleDescription
    document_id: str | None


@dataclass(frozen=True)
class OpenedSample:
    """The sample document with the analysis to open it on."""

    document: Document
    analysis_id: str
    created: bool


class SampleDocumentService:
    """Turns the shipped PDF and its analysis into a document, once.

    Opening runs no conversion: the PDF is stored like an upload and its
    Docling document is imported like any supplied analysis.
    """

    def __init__(
        self,
        *,
        source: SampleDocumentSource,
        documents: DocumentService,
        analyses: AnalysisService,
        current_analysis: CurrentAnalysisReader,
    ) -> None:
        self._source = source
        self._documents = documents
        self._analyses = analyses
        self._current = current_analysis
        # One lock per org so concurrent opens in one org do not duplicate
        # the sample or serialize unrelated orgs.
        self._opening_locks: dict[str, asyncio.Lock] = {}

    def _lock_for(self, org_id: str) -> asyncio.Lock:
        return self._opening_locks.setdefault(org_id, asyncio.Lock())

    async def describe(self, *, scope: AccessScope) -> SampleOffer:
        sample = await self._documents.find_sample(scope=scope)
        return SampleOffer(
            description=self._source.describe(),
            document_id=sample.id if sample else None,
        )

    def read_thumbnail(self) -> bytes:
        """A small image of the first page. Blocks on the filesystem."""
        return self._source.read_thumbnail()

    async def open(self, *, scope: AccessScope) -> OpenedSample:
        """The sample document and its analysis for `scope.org_id`, created on first call."""
        async with self._lock_for(scope.org_id):
            sample = await self._documents.find_sample(scope=scope)
            if sample is None:
                return await self._create(scope=scope)
            analysis_id = await self._current.find_current_analysis_id(sample.id, scope=scope)
            if analysis_id is None:
                # Its analyses were deleted while the document was kept.
                analysis_id = await self._import_analysis(sample, scope=scope)
            return OpenedSample(document=sample, analysis_id=analysis_id, created=False)

    async def _create(self, *, scope: AccessScope) -> OpenedSample:
        description = self._source.describe()
        pdf = await asyncio.to_thread(self._source.open_pdf)
        try:
            document = await self._documents.add_sample(description.filename, pdf, scope=scope)
        finally:
            pdf.close()
        try:
            analysis_id = await self._import_analysis(document, scope=scope)
        except Exception:
            # A sample without its analysis would only offer a conversion.
            await self._documents.delete(document.id, scope=scope)
            raise
        logger.info("Sample document created: %s (org=%s)", document.id, scope.org_id)
        return OpenedSample(document=document, analysis_id=analysis_id, created=True)

    async def _import_analysis(self, document: Document, *, scope: AccessScope) -> str:
        try:
            docling_document = await asyncio.to_thread(self._source.load_docling_document)
            job = await self._analyses.import_docling_document(
                document.id, docling_document, scope=scope
            )
        except (ServiceError, ValueError, OSError) as exc:
            logger.exception("The shipped sample analysis could not be imported")
            raise SampleUnavailableError("The sample document could not be opened") from exc
        return job.id
