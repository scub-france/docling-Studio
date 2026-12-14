"""A turn of Ask (#462), and how it is given to the reading core (#484):
its bounds, the question accepted, what the ranking made of it, and what Ask
says around the excerpts.

Ask reads one document. Its pool is the sections of that document, or those
of the section the question is asked inside; its outline is always the whole
document's, so the model knows what the document is whatever was opened.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask_ranking import ReadingBudget
from services.ask_answer import Outline
from services.ask_prompt import (
    OUTLINE_MAX_ENTRIES,
    build_outline,
    size_context,
    size_round,
    write_rules,
)
from services.navigation_config import MAX_ROUNDS
from services.reading_rounds import PoolEntry, ReadingConfig, ReadingRequest, RoundBrief

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.ask import AskConfidence, AskHistoryEntry, AskScope
    from domain.ask_ranking import Standing
    from domain.ask_sections import AskSection
    from services.ask_document import AskDocument
    from services.ask_prompt import RoundKind

# How long a model may take to make a follow-up stand alone. The rewrite
# only helps the ranker: past this, the question is ranked as typed.
REWRITE_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class AskConfig:
    """The bounds of a turn. `max_reads` and `read_tokens` are the MCP ones,
    shared on purpose: one reading budget for both ways of asking a document."""

    sections_per_round: int = 3
    # Sections read in a turn, all rounds together.
    max_reads: int = MAX_ROUNDS
    # Tokens read of one section.
    read_tokens: int = 1200
    rewrite_timeout: float = REWRITE_TIMEOUT_SECONDS

    @property
    def context_tokens(self) -> int:
        """The window the model is asked for: what a full round sends, and
        the answer. One value for every call of a turn and of the next."""
        return size_context(self.sections_per_round, self.read_tokens)

    @property
    def round_tokens(self) -> int:
        """Tokens of sections one prompt can carry in that window."""
        return size_round(self.context_tokens)

    @property
    def budget(self) -> ReadingBudget:
        return ReadingBudget(per_round=self.sections_per_round, max_reads=self.max_reads)

    @property
    def reading(self) -> ReadingConfig:
        """The same bounds, as the rounds take them."""
        return ReadingConfig(
            budget=self.budget, read_tokens=self.read_tokens, round_tokens=self.round_tokens
        )


@dataclass(frozen=True)
class AskTurn:
    """A question accepted: what it is about and what it may read."""

    document: AskDocument
    question: str
    scope: AskScope | None
    # The candidates the question is asked over: the scope's, or all.
    pool: tuple[AskSection, ...]
    # Positions in `pool` of the sections to read whatever their rank.
    forced: list[int]
    # The last turns, as the model and the rewrite need them.
    history: list[AskHistoryEntry]
    # The thread the turn started from: it is stored there or not at all.
    thread_id: str

    def to_reading_request(self) -> ReadingRequest:
        """The turn as the rounds take it: a pool of one document."""
        return ReadingRequest(
            pool=tuple(PoolEntry(self.document, section) for section in self.pool),
            question=self.question,
            history=self.history,
            brief=AskBrief(self.document),
        )


@dataclass(frozen=True)
class TurnPlan:
    """What the ranking made of a turn, before anything is read."""

    message_id: str
    standing: Standing
    confidence: AskConfidence


@dataclass(frozen=True)
class AskBrief(RoundBrief):
    """What Ask says around the excerpts: its rules, and the outline of the
    document the turn is about."""

    document: AskDocument

    def write_rules(self, kind: RoundKind) -> str:
        return write_rules(kind)

    def render_outline(self, pool: Sequence[PoolEntry], opened: Sequence[int]) -> Outline:
        """Every section of the document, opened or not, in the scope asked
        or not: a section outside the pool is shown and cannot be named."""
        sections = self.document.outline.sections
        positions = {entry.section.ref: position for position, entry in enumerate(pool)}
        return Outline(
            text=build_outline(sections),
            numbered=tuple(
                positions.get(section.ref) for section in sections[:OUTLINE_MAX_ENTRIES]
            ),
        )
