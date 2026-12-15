"""The reading core (#484): the rounds of a turn, over a pool of sections.

Round after round: open the next sections, have the model answer from them,
until it has, or nothing is left to open. Without a model, one round is read
and the turn stops there.

The pool is a list of `(document, section)`, not the sections of one
document: Ask gives the sections of its analysis, Chat those of every
document it kept. A section is read in its own document, and a quote is
looked for in the document of its handle. What is said around the excerpts
(the rules, the outline) is the use case's: its `RoundBrief`.

The core knows neither a thread nor a conversation. It sends the events of
the middle of a turn (`read`, `round`, `delta`, `citation`) and leaves in
the `Reading` it was given what the turn opened, read and answered.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from domain.ask_events import ReadEvent, RoundEvent
from domain.ask_ranking import fit_round, move_up, take_round
from domain.ask_sections import read_section
from services.ask_answer import AnswerRound, TurnAnswer
from services.ask_prompt import OpenedSection, RoundKind

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

    from domain.ask import AskHistoryEntry, AskRead
    from domain.ask_events import ReadingEvent
    from domain.ask_ranking import ReadingBudget
    from domain.ask_sections import AskSection
    from services.ask_answer import AnswerWriter, Outline
    from services.ask_document import AskDocument


@dataclass(frozen=True)
class PoolEntry:
    """One section a turn may open, and the document it is in."""

    document: AskDocument
    section: AskSection


class RoundBrief(ABC):
    """What a use case says around the excerpts of a round. Ask and Chat
    each have one."""

    @abstractmethod
    def write_rules(self, kind: RoundKind) -> str:
        """The rules the model answers under, for a round of this kind."""

    @abstractmethod
    def render_outline(self, pool: Sequence[PoolEntry], opened: Sequence[int]) -> Outline:
        """What the model is shown of what can be read, under its own label,
        and what each of its numbers names in `pool`. `opened` are the
        positions read so far."""

    @abstractmethod
    def head_excerpt(self, entry: PoolEntry) -> str:
        """The line the excerpt of a section opens with: where it is from."""


@dataclass(frozen=True)
class ReadingConfig:
    """The bounds of the rounds of a turn."""

    budget: ReadingBudget
    # Tokens read of one section.
    read_tokens: int
    # Tokens of sections one prompt can carry.
    round_tokens: int


@dataclass(frozen=True)
class ReadingRequest:
    """What the rounds of a turn are run for."""

    pool: tuple[PoolEntry, ...]
    question: str
    history: list[AskHistoryEntry]
    brief: RoundBrief


@dataclass
class Reading:
    """What the rounds of a turn open, read and answer, as they go."""

    # Positions in the pool: the order sections are opened in, and the next
    # round's.
    queue: list[int]
    batch: list[int]
    opened: list[int] = field(default_factory=list)
    reads: list[AskRead] = field(default_factory=list)
    answer: TurnAnswer = field(default_factory=TurnAnswer)


class ReadingRounds:
    def __init__(self, *, writer: AnswerWriter | None, config: ReadingConfig) -> None:
        self._writer = writer
        self._config = config

    def take_first_round(
        self, pool: Sequence[PoolEntry], queue: list[int], forced: int
    ) -> list[int]:
        """The sections of the first round: the `forced` first of `queue`
        whatever their number, then the best ranked."""
        return self._take_round(pool, queue, 0, forced=forced)

    async def run(self, request: ReadingRequest, reading: Reading) -> AsyncIterator[ReadingEvent]:
        """The rounds, from `reading.batch` on. `reading.answer.found` says
        afterwards whether the model answered."""
        round_number = 1
        while reading.batch:
            opened: list[OpenedSection] = []
            for position in reading.batch:
                reading.opened.append(position)
                entry = request.pool[position]
                section = read_section(
                    entry.document.index, entry.section, self._config.read_tokens
                )
                if section is not None:
                    heading = request.brief.head_excerpt(entry)
                    opened.append(OpenedSection(entry.document, section, heading))
                    reading.reads.append(section.read)
                    yield ReadEvent(section.read)
            if self._writer is None:
                break
            reading.batch = self._take_round(request.pool, reading.queue, len(reading.opened))
            answer_round = self._brief_round(request, reading, opened)
            async with aclosing(self._writer.write(answer_round, reading.answer)) as events:
                async for event in events:
                    yield event
            if reading.answer.found or not reading.batch:
                break
            self._move_wanted_up(request.pool, reading)
            round_number += 1
            yield RoundEvent(round_number)

    def _brief_round(
        self, request: ReadingRequest, reading: Reading, opened: list[OpenedSection]
    ) -> AnswerRound:
        """The round as the writer is given it. Sections are left to open
        after it when the next batch is not empty."""
        kind = RoundKind.MORE_TO_READ if reading.batch else RoundKind.LAST
        return AnswerRound(
            question=request.question,
            history=request.history,
            readings=opened,
            kind=kind,
            rules=request.brief.write_rules(kind),
            outline=request.brief.render_outline(request.pool, reading.opened),
        )

    def _move_wanted_up(self, pool: Sequence[PoolEntry], reading: Reading) -> None:
        """The model read the outline too: the sections it named go first."""
        wanted = reading.answer.wanted
        if wanted:
            reading.queue = move_up(reading.queue, len(reading.opened), wanted)
            reading.batch = self._take_round(pool, reading.queue, len(reading.opened))

    def _take_round(
        self, pool: Sequence[PoolEntry], queue: list[int], already_read: int, *, forced: int = 0
    ) -> list[int]:
        """The sections of the next round. With a model, no more than its
        window holds: sections asked for past that are read in the order
        asked, and the rest waits for the next round."""
        config = self._config
        batch = take_round(queue, already_read, config.budget, forced=forced)
        if self._writer is None:
            return batch
        sections = tuple(entry.section for entry in pool)
        return fit_round(
            batch, sections, read_tokens=config.read_tokens, budget=config.round_tokens
        )
