"""What Ask reads (#462): an analysis as the reader sees it, saved edits included.

The MCP tools read an analysis as converted (`services/parse_loader.py`).
Ask answers about what is on screen: a reader who corrects a table and asks
about it must get the corrected value. So the document is the one the editor
projects, `load_editor(...).projection.document_json`, indexed like any
parse.

The index is cached by `(analysis, saved-edit sequence)`: a sequence only
grows, and each value names one document, so an entry can never be stale.
The loader is built once and outlives every rebuild of the service above it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.analysis_editing import AnalysisEditNotFoundError, AnalysisEditUnavailableError
from domain.ask import AskNotFoundError, AskUnavailableError
from domain.ask_sections import AskOutline, list_sections
from domain.models import AnalysisStatus
from domain.parse_index import build_index

if TYPE_CHECKING:
    from domain.models import AnalysisJob
    from domain.parse_index import DocumentIndex
    from domain.ports import (
        ActiveAnalysisResultReader,
        AnalysisRepository,
        DocumentRepository,
        DocumentTreeReader,
    )

logger = logging.getLogger(__name__)

# Indexed documents kept: the analyses a reader goes back and forth between.
_CACHE_SIZE = 4
# Headings taken as candidates. Far above the 200 an agent is shown through
# the MCP outline: a ranker does not tire of a long list, and a section left
# out of it could never be found.
_MAX_OUTLINE_NODES = 1000


@dataclass(frozen=True)
class AskDocument:
    """One analysis, ready to be asked about."""

    analysis_id: str
    document_id: str
    # The stored PDF, for placing quoted words on the page. Empty without one.
    storage_path: str
    applied_sequence: int
    index: DocumentIndex
    outline: AskOutline


class AskDocumentLoader:
    def __init__(
        self,
        *,
        analysis_repo: AnalysisRepository,
        document_repo: DocumentRepository,
        results: ActiveAnalysisResultReader,
        tree_reader: DocumentTreeReader,
    ) -> None:
        self._analyses = analysis_repo
        self._documents = document_repo
        self._results = results
        self._tree = tree_reader
        self._cache: OrderedDict[tuple[str, int], tuple[DocumentIndex, AskOutline]] = OrderedDict()

    async def require_analysis(self, analysis_id: str) -> AnalysisJob:
        job = await self._analyses.find_by_id(analysis_id)
        if job is None:
            raise AskNotFoundError(f"Analysis not found: {analysis_id}")
        return job

    async def read_sequence(self, job: AnalysisJob) -> int:
        """The sequence of the last saved edit of an analysis, 0 without any."""
        if not job.has_docling_document():
            return 0
        try:
            snapshot = await self._results.load_editor(job.document_id, job.id)
        except (AnalysisEditNotFoundError, AnalysisEditUnavailableError):
            return 0
        return snapshot.applied_through_sequence

    async def load(self, analysis_id: str) -> AskDocument:
        """The analysis with its saved edits, indexed.

        Raises:
            AskNotFoundError: no such analysis.
            AskUnavailableError: nothing to read in it.
        """
        job = await self.require_analysis(analysis_id)
        if job.status != AnalysisStatus.COMPLETED:
            raise AskUnavailableError("Only a completed analysis can be asked about")
        if not job.has_docling_document():
            raise AskUnavailableError(
                "This analysis has no Docling document. Re-run the analysis to ask about it."
            )
        try:
            snapshot = await self._results.load_editor(job.document_id, job.id)
        except AnalysisEditNotFoundError as exc:
            raise AskNotFoundError(str(exc)) from exc
        except AnalysisEditUnavailableError as exc:
            raise AskUnavailableError(str(exc)) from exc
        sequence = snapshot.applied_through_sequence
        index, outline = await self._index(job.id, sequence, snapshot.projection.document_json)
        if not outline.sections:
            raise AskUnavailableError("This analysis has no page with text to read")
        document = await self._documents.find_by_id(job.document_id)
        return AskDocument(
            analysis_id=job.id,
            document_id=job.document_id,
            storage_path=document.storage_path if document else "",
            applied_sequence=sequence,
            index=index,
            outline=outline,
        )

    async def _index(
        self, analysis_id: str, sequence: int, document_json: str
    ) -> tuple[DocumentIndex, AskOutline]:
        key = (analysis_id, sequence)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        # Parsing and walking a document is CPU work, kept off the event loop.
        built = await asyncio.to_thread(self._build, analysis_id, document_json)
        self._cache[key] = built
        while len(self._cache) > _CACHE_SIZE:
            self._cache.popitem(last=False)
        return built

    def _build(self, analysis_id: str, document_json: str) -> tuple[DocumentIndex, AskOutline]:
        try:
            data = json.loads(document_json or "{}")
        except json.JSONDecodeError as exc:
            logger.exception("Unreadable Docling document for analysis %s", analysis_id)
            raise AskUnavailableError("The document of this analysis cannot be read") from exc
        index = build_index(data, self._tree)
        return index, list_sections(index, max_nodes=_MAX_OUTLINE_NODES)
