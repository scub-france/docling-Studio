"""One turn of Chat (#483), as the events it sends.

The pipeline is fixed code, as Ask's is: a few documents of the perimeter
are kept and loaded (`services/chat_documents.py`), their sections are
ranked in one pool, the best are read, and the turn says what it read.

    perimeter → keep, load, pin (analysis, sequence) ▶ documents.selected
              → rank every section in one pool ──────▶ sections.ranked
              → read a round ────────────────────────▶ section.read, n times
              → what was read, per document ─────────▶ sources.summarised
                                                       turn.completed

The round opens the best section of each document kept before it opens a
second one of any (`domain.chat_selection.order_first_round`).

No model writes here yet: a turn stops at the sections read (level "find").

`run` is a generator of events and nothing else: it stores nothing and knows
no conversation. Who runs it (`ChatTurnRunner`) numbers the events, keeps
them, and ends the turn. A turn that cannot go on raises `TurnAbortedError` with
the reason the reader is given.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.ask_ranking import build_standing, take_round
from domain.ask_sections import read_section
from domain.chat import TurnAbortedError, TurnFailure
from domain.chat_events import (
    SectionOpened,
    SectionsRanked,
    SourcesSummarised,
    TurnCompleted,
    TurnDurations,
)
from domain.chat_reading import (
    OpenedSection,
    describe_read,
    lay_out_pool,
    select_section_candidates,
    summarise_reading,
    summarise_turn,
)
from domain.chat_selection import order_first_round

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Sequence
    from datetime import datetime

    from domain.ask_ranking import Standing
    from domain.chat import ChatLevel
    from domain.chat_events import ProgressEvent
    from domain.chat_reading import PoolPlace
    from domain.chat_view import ChatSources
    from services.chat_documents import ChatDocumentSelector, LoadedDocument, TurnPlan
    from services.chat_ranking import TurnRanker
    from services.reading_rounds import ReadingConfig

NOTHING_READABLE = "None of the documents of this perimeter could be read."


class ChatTurnService:
    def __init__(
        self,
        *,
        selector: ChatDocumentSelector,
        ranker: TurnRanker | None,
        reading: ReadingConfig,
        now: Callable[[], datetime],
    ) -> None:
        self._selector = selector
        # Scores sections; None where Chat is off.
        self._ranker = ranker
        self._reading = reading
        self._now = now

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
        documents = await self._selector.select(plan)
        yield documents.announced
        loaded = documents.loaded
        if not loaded:
            raise TurnAbortedError(TurnFailure("nothing_readable", NOTHING_READABLE))
        selected = self._now()
        pool = lay_out_pool([entry.readable for entry in loaded])
        passages = [place.section.passage for place in pool]
        standing = build_standing(await self._ranker.rank(plan.question, passages))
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
        yield _complete(opened, sources, (started, selected, ranked, self._now()))

    def _read_round(
        self, loaded: Sequence[LoadedDocument], pool: tuple[PoolPlace, ...], standing: Standing
    ) -> list[OpenedSection]:
        """The first sections in line, opened: one round, since no model
        says whether to read on."""
        indexes = {entry.readable.document_id: entry.document.index for entry in loaded}
        queue = order_first_round(standing.order, [place.document.document_id for place in pool])
        opened: list[OpenedSection] = []
        for at in take_round(queue, 0, self._reading.budget):
            place = pool[at]
            section = read_section(
                indexes[place.document.document_id], place.section, self._reading.read_tokens
            )
            if section is not None:
                opened.append(OpenedSection(place=place, round=1, read=section.read))
        return opened


def _complete(
    opened: Sequence[OpenedSection],
    sources: ChatSources,
    marks: tuple[datetime, datetime, datetime, datetime],
) -> TurnCompleted:
    """The end of a turn that read `opened`, at the last of its four moments."""
    return TurnCompleted(
        found=bool(opened),
        summary=summarise_turn(sources),
        durations=_time(marks),
        finished_at=marks[-1],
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
