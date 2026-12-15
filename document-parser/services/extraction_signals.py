"""What Studio knows of the reading of an analysis (#490), read for the
proof of the citations of a chat turn.

Three things, each from where it is already kept: the confidence Docling
had in each page (stored with the analysis), the pages a reader marked
verified (the page reviews, whose "modified since" flags the saved edits
keep up to date), and the elements a reader corrected (the saved edits).

A saved edit names its elements by ids that do not move, and the working
copy of the edited analysis says which element each id is now. The
corrected elements are therefore known for the sequence that working copy
stands at, and given for that sequence only: for another one they are left
empty rather than guessed.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from domain.analysis_editing import AnalysisEditError
from domain.confidence import parse_confidence
from domain.extraction import ExtractionSignals, list_edited_refs

if TYPE_CHECKING:
    from domain.confidence import PageConfidence
    from domain.ports import AnalysisEditRepository, AnalysisRepository, PageReviewRepository

logger = logging.getLogger(__name__)


class ExtractionSignalsService:
    """Implements the `ExtractionSignalsReader` port over the repositories."""

    def __init__(
        self,
        *,
        analyses: AnalysisRepository,
        reviews: PageReviewRepository,
        edits: AnalysisEditRepository,
    ) -> None:
        self._analyses = analyses
        self._reviews = reviews
        self._edits = edits

    async def read_signals(self, analysis_id: str, applied_sequence: int) -> ExtractionSignals:
        reviews = await self._reviews.list_for_analysis(analysis_id)
        return ExtractionSignals(
            pages=await self._read_pages(analysis_id),
            reviews={review.page_number: review for review in reviews},
            edited_refs=await self._read_edited_refs(analysis_id, applied_sequence),
        )

    async def _read_pages(self, analysis_id: str) -> dict[int, PageConfidence]:
        stored = await self._analyses.find_confidence_json(analysis_id)
        if not stored:
            return {}
        try:
            payload = json.loads(stored)
        except ValueError:
            logger.warning("The confidence report of analysis %s cannot be read", analysis_id)
            return {}
        return parse_confidence(payload) if isinstance(payload, dict) else {}

    async def _read_edited_refs(self, analysis_id: str, applied_sequence: int) -> frozenset[str]:
        if not applied_sequence:
            return frozenset()
        cache = await self._edits.find_cache(analysis_id)
        if cache is None or cache.applied_through_sequence != applied_sequence:
            # Edited again since the turn read it, or its working copy is
            # gone: which element each edit names now is not known.
            return frozenset()
        commands = await self._edits.list_commands(analysis_id)
        try:
            return list_edited_refs(commands, json.loads(cache.editor_model_json))
        except (AnalysisEditError, ValueError):
            logger.warning("The saved edits of analysis %s cannot be read", analysis_id)
            return frozenset()
