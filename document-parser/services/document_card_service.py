"""Keeps the cards of analysed documents (#486).

A card is built when an analysis completes and again each time an edit of it
is saved: this service listens to both. The card of a saved edit is built in
the background, so that saving does not wait for a whole document to be
parsed again; edits saved meanwhile make one more build, of the last state.
Analyses completed before cards existed, and cards built by an older version
of the rule, are caught up by the backfill, in the background and a few at
a time.

An analysis whose card could not be built is not tried again by every
backfill: it waits for its next saved edit, or completion, or the next start
of the server (`prepare` leaves it out).

The card describes the document as the reader sees it, saved edits included:
the same projection Ask reads (`services/ask_document.py`). Nothing is
cached here: a card is built once per saved state, and the backfill must not
push a reader's documents out of Ask's index cache.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

from domain.analysis_editing import AnalysisEditUnavailableError
from domain.ask_sections import list_sections
from domain.document_card import CARD_BUILDER_VERSION, CardSource, build_card
from domain.models import AnalysisStatus
from domain.parse_index import build_index
from services.ask_document import MAX_OUTLINE_NODES

if TYPE_CHECKING:
    from collections.abc import Collection

    from domain.document_card import DocumentCard
    from domain.ports import (
        AnalysisRepository,
        CurrentAnalysisReader,
        CurrentAnalysisResultReader,
        DocumentCardRepository,
        DocumentRepository,
        DocumentTreeReader,
    )

logger = logging.getLogger(__name__)

# Cards the backfill builds at once: indexing a document is CPU work, and a
# reader may be using the application meanwhile.
BACKFILL_CONCURRENCY = 2
# Documents whose current analysis is looked up per query.
_DOCUMENT_PAGE = 200


class DocumentCardService:
    """Builds and stores the card of an analysis.

    Implements `AnalysisCompletionListener` and `AnalysisResultListener`.
    """

    def __init__(
        self,
        *,
        card_repo: DocumentCardRepository,
        analysis_repo: AnalysisRepository,
        document_repo: DocumentRepository,
        current_analysis: CurrentAnalysisReader,
        results: CurrentAnalysisResultReader,
        tree_reader: DocumentTreeReader,
    ) -> None:
        self._cards = card_repo
        self._analyses = analysis_repo
        self._documents = document_repo
        self._current = current_analysis
        self._results = results
        self._tree = tree_reader
        self._backfill: asyncio.Task[int] | None = None
        # The builds that follow saved edits, by analysis, and the analyses
        # saved again while theirs ran.
        self._rebuilds: dict[str, asyncio.Task[None]] = {}
        self._saved_again: set[str] = set()
        # Analyses whose card could not be built, left out of the backfill.
        self._unbuildable: set[str] = set()

    async def on_analysis_completed(self, analysis_id: str) -> None:
        self._unbuildable.discard(analysis_id)
        await self.build(analysis_id)

    async def on_result_saved(self, analysis_id: str, pages_json: str) -> None:
        """A saved edit changed the result of `analysis_id`: its headings or
        its text may read differently. Its card is built again in the
        background; the save does not wait for it."""
        self._unbuildable.discard(analysis_id)
        if analysis_id in self._rebuilds:
            self._saved_again.add(analysis_id)
            return
        self._rebuilds[analysis_id] = asyncio.create_task(self._rebuild(analysis_id))

    async def settle(self) -> None:
        """Wait for the cards of the edits saved so far."""
        while self._rebuilds:
            await asyncio.gather(*self._rebuilds.values(), return_exceptions=True)

    async def _rebuild(self, analysis_id: str) -> None:
        try:
            while True:
                self._saved_again.discard(analysis_id)
                await self._build_or_note(analysis_id)
                if analysis_id not in self._saved_again:
                    return
        finally:
            self._rebuilds.pop(analysis_id, None)

    async def _build_or_note(self, analysis_id: str) -> bool:
        """Build a card; one that cannot be built is logged and noted."""
        try:
            built = await self.build(analysis_id) is not None
        except Exception:
            logger.exception("No card could be built for analysis %s", analysis_id)
            built = False
        if not built:
            self._unbuildable.add(analysis_id)
        return built

    def prepare(self, missing: Collection[str]) -> int:
        """Have the cards of these analyses built in the background, without
        waiting: how many of them are being prepared. One whose card could
        not be built is not, and starts no backfill."""
        preparing = [analysis_id for analysis_id in missing if analysis_id not in self._unbuildable]
        if preparing:
            self.start_backfill()
        return len(preparing)

    async def build(self, analysis_id: str) -> DocumentCard | None:
        """Build and store the card of an analysis as it reads now.

        None, and nothing stored, for an analysis that is gone, did not
        complete or kept no Docling document.
        """
        job = await self._analyses.find_summary_by_id(analysis_id)
        if job is None or job.status != AnalysisStatus.COMPLETED:
            return None
        document = await self._documents.find_by_id(job.document_id)
        if document is None:
            return None
        try:
            snapshot = await self._results.load_editor(job.document_id, job.id)
        except AnalysisEditUnavailableError:
            return None
        source = CardSource(
            analysis_id=job.id,
            document_id=job.document_id,
            applied_sequence=snapshot.applied_through_sequence,
            filename=document.filename,
        )
        # Parsing and walking a document is CPU work, kept off the event loop.
        card = await asyncio.to_thread(self._build, source, snapshot.projection.document_json)
        await self._cards.upsert(card)
        return card

    def _build(self, source: CardSource, document_json: str) -> DocumentCard:
        index = build_index(json.loads(document_json), self._tree)
        return build_card(source, index, list_sections(index, max_nodes=MAX_OUTLINE_NODES))

    def start_backfill(self) -> None:
        """Catch up in the background, without waiting; a call while a
        backfill runs starts nothing."""
        if self._backfill is None or self._backfill.done():
            self._backfill = asyncio.create_task(self.backfill())

    async def backfill(self) -> int:
        """Build the card of every document's current analysis that has none
        by this version of the rule, `BACKFILL_CONCURRENCY` at a time.

        Returns how many were built. An analysis whose card cannot be built
        is logged, and left out of the backfills that follow.
        """
        missing = [a for a in await self._list_missing() if a not in self._unbuildable]
        slots = asyncio.Semaphore(BACKFILL_CONCURRENCY)

        async def build_one(analysis_id: str) -> bool:
            async with slots:
                return await self._build_or_note(analysis_id)

        built = sum(await asyncio.gather(*(build_one(analysis_id) for analysis_id in missing)))
        if missing:
            logger.info("Document cards backfilled: %d of %d", built, len(missing))
        return built

    async def _list_missing(self) -> list[str]:
        """The current analyses, across the library, that need a card."""
        missing: list[str] = []
        offset = 0
        while documents := await self._documents.find_all(limit=_DOCUMENT_PAGE, offset=offset):
            offset += len(documents)
            current = await self._current.find_current_parse_ids([doc.id for doc in documents])
            missing += await self._cards.list_missing(list(current.values()), CARD_BUILDER_VERSION)
        return missing
