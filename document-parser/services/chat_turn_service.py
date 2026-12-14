"""One turn of Chat (#483), as the events it sends.

The pipeline is fixed code, as Ask's is: the documents of the perimeter are
loaded, their sections are ranked in one pool, the best are read, and the
turn says what it read.

    perimeter → load, pin (analysis, sequence) ──▶ documents.selected
              → rank every section in one pool ──▶ sections.ranked
              → read a round ────────────────────▶ section.read, n times
              → what was read, per document ─────▶ sources.summarised
                                                   turn.completed

No model writes here yet: a turn stops at the sections read (level "find").

`run` is a generator of events and nothing else: it stores nothing and knows
no conversation. Who runs it (`ChatTurnRunner`) numbers the events, keeps
them, and ends the turn. A turn that cannot go on raises `TurnAbortedError` with
the reason the reader is given.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask import AskNotFoundError, AskUnavailableError
from domain.ask_ranking import build_standing, plan_reading, take_round
from domain.ask_sections import read_section
from domain.chat import TurnAbortedError, TurnFailure
from domain.chat_events import (
    DocumentsSelected,
    SectionOpened,
    SectionsRanked,
    SourcesSummarised,
    TurnCompleted,
    TurnDurations,
)
from domain.chat_reading import (
    OpenedSection,
    ReadableDocument,
    describe_read,
    lay_out_pool,
    select_section_candidates,
    summarise_reading,
    summarise_turn,
)
from domain.chat_view import DocumentCandidate, SkippedDocument

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Mapping
    from concurrent.futures import Executor
    from datetime import datetime

    from domain.ask_ranking import Standing
    from domain.chat import ChatLevel
    from domain.chat_events import ProgressEvent
    from domain.chat_reading import PoolPlace
    from domain.perimeter import PerimeterDocument
    from domain.ports import SectionRanker
    from services.ask_document import AskDocument, AskDocumentLoader
    from services.reading_rounds import ReadingConfig

NOTHING_READABLE = "None of the documents of this perimeter could be read."
RANKER_FAILED = "The sections could not be ranked. Ask again."


@dataclass(frozen=True)
class TurnPlan:
    """A question accepted, and what its turn may read."""

    question: str
    documents: tuple[PerimeterDocument, ...]
    # Document id → its label in the conversation.
    labels: Mapping[str, str]


@dataclass(frozen=True)
class _Loaded:
    """A document of the perimeter, loaded: what is ranked and read of it."""

    source: PerimeterDocument
    document: AskDocument
    readable: ReadableDocument


class ChatTurnService:
    def __init__(
        self,
        *,
        documents: AskDocumentLoader,
        ranker: SectionRanker | None,
        reading: ReadingConfig,
        now: Callable[[], datetime],
        rank_executor: Executor | None = None,
    ) -> None:
        self._documents = documents
        self._ranker = ranker
        self._reading = reading
        self._now = now
        # Where the ranker runs: the one thread Ask ranks on, so that two
        # rankings never run at once.
        self._rank_executor = rank_executor

    @property
    def level(self) -> ChatLevel:
        return "off" if self._ranker is None else "find"

    async def run(self, plan: TurnPlan) -> AsyncIterator[ProgressEvent | TurnCompleted]:
        """The events of the turn after its first, in order, ending with
        `turn.completed`.

        Raises:
            TurnAbortedError: nothing could be read, or the ranker failed.
        """
        started = self._now()
        loaded, skipped = await self._load(plan)
        yield _announce_documents(loaded, skipped)
        if not loaded:
            raise TurnAbortedError(TurnFailure("nothing_readable", NOTHING_READABLE))
        selected = self._now()
        pool = lay_out_pool([entry.readable for entry in loaded])
        standing = await self._rank(plan.question, pool)
        yield SectionsRanked(
            section_count=len(pool),
            unreadable_sections=sum(entry.readable.unreadable_sections for entry in loaded),
            candidates=select_section_candidates(pool, standing),
        )
        ranked = self._now()
        opened = self._read_round(loaded, pool, standing)
        for order, section in enumerate(opened, start=1):
            yield SectionOpened(describe_read(section, order))
        sources = summarise_reading([entry.readable for entry in loaded], opened)
        yield SourcesSummarised(sources)
        finished = self._now()
        yield TurnCompleted(
            found=bool(opened),
            summary=summarise_turn(sources),
            durations=_time((started, selected, ranked, finished)),
            finished_at=finished,
        )

    async def _load(self, plan: TurnPlan) -> tuple[list[_Loaded], list[SkippedDocument]]:
        """Each document with its saved edits, indexed; those that cannot be
        read are set apart and the turn goes on with the others."""
        loaded: list[_Loaded] = []
        skipped: list[SkippedDocument] = []
        for source in plan.documents:
            try:
                document = await self._documents.load(source.analysis_id)
            except AskUnavailableError:
                skipped.append(SkippedDocument(source.document_id, source.title, "unreadable"))
            except AskNotFoundError:
                skipped.append(SkippedDocument(source.document_id, source.title, "load_failed"))
            else:
                loaded.append(_describe(source, document, plan.labels[source.document_id]))
        return loaded, skipped

    async def _rank(self, question: str, pool: tuple[PoolPlace, ...]) -> Standing:
        """Every section of the pool scored for the question, off the event loop."""
        passages = [place.section.passage for place in pool]
        loop = asyncio.get_running_loop()
        try:
            ranking = await loop.run_in_executor(
                self._rank_executor, self._ranker.rank, question, passages
            )
        except Exception as exc:
            raise TurnAbortedError(TurnFailure("ranker_failed", RANKER_FAILED)) from exc
        return build_standing(ranking)

    def _read_round(
        self, loaded: list[_Loaded], pool: tuple[PoolPlace, ...], standing: Standing
    ) -> list[OpenedSection]:
        """The best ranked sections, opened: one round, since no model says
        whether to read on."""
        indexes = {entry.readable.document_id: entry.document.index for entry in loaded}
        opened: list[OpenedSection] = []
        for at in take_round(plan_reading(standing.order, []), 0, self._reading.budget):
            place = pool[at]
            section = read_section(
                indexes[place.document.document_id], place.section, self._reading.read_tokens
            )
            if section is not None:
                opened.append(OpenedSection(place=place, round=1, read=section.read))
        return opened


def _describe(source: PerimeterDocument, document: AskDocument, label: str) -> _Loaded:
    outline = document.outline
    return _Loaded(
        source=source,
        document=document,
        readable=ReadableDocument(
            label=label,
            document_id=document.document_id,
            analysis_id=document.analysis_id,
            sections=outline.sections,
            total_tokens=outline.total_tokens,
            unreadable_sections=outline.unreadable_sections,
        ),
    )


def _announce_documents(loaded: list[_Loaded], skipped: list[SkippedDocument]) -> DocumentsSelected:
    """Every document of the perimeter that loaded is read: nothing ranks
    the documents of a one-document perimeter."""
    return DocumentsSelected(
        confidence="ok",
        ranked=0,
        not_shown=0,
        documents=tuple(
            DocumentCandidate(
                label=entry.readable.label,
                document_id=entry.readable.document_id,
                analysis_id=entry.readable.analysis_id,
                applied_sequence=entry.document.applied_sequence,
                title=entry.source.title,
                filename=entry.source.filename,
                page_count=entry.source.page_count or entry.document.index.page_count or None,
                section_count=len(entry.readable.sections),
                rank=rank,
                score=1.0,
                kept=True,
                reason="perimeter",
            )
            for rank, entry in enumerate(loaded, start=1)
        ),
        skipped=tuple(skipped),
    )


def _time(marks: tuple[datetime, datetime, datetime, datetime]) -> TurnDurations:
    """The stages between the four moments of a turn, in milliseconds."""

    def between(start: datetime, end: datetime) -> int:
        return int((end - start).total_seconds() * 1000)

    started, selected, ranked, finished = marks
    return TurnDurations(
        selection=between(started, selected),
        ranking=between(selected, ranked),
        reading=between(ranked, finished),
        total=between(started, finished),
    )
