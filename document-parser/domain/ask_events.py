"""The events a turn sends as it goes, in the order it sends them (#462).

What was chosen, each section as it is opened, the answer piece by piece
with its citations, what was read in all, then the end: `done`, or `error`.
The reading core (`services/reading_rounds.py`) sends the middle of that
list for whoever runs it; `domain.ask` holds what the events carry.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from domain.ask import (
        AskCandidate,
        AskCitation,
        AskConfidence,
        AskLevel,
        AskRead,
        AskScope,
        AskSources,
    )
    from domain.evidence import PassageProof


@dataclass(frozen=True)
class SelectionEvent:
    message_id: str
    level: AskLevel
    confidence: AskConfidence
    section_count: int
    scope: AskScope | None
    candidates: tuple[AskCandidate, ...]
    # Sections of the whole document left out because their text layer
    # cannot be read.
    unreadable_sections: int = 0


@dataclass(frozen=True)
class ReadEvent:
    read: AskRead


@dataclass(frozen=True)
class RoundEvent:
    round: int


@dataclass(frozen=True)
class DeltaEvent:
    text: str


@dataclass(frozen=True)
class CitationEvent:
    citation: AskCitation
    # The analysis the citation is in, and how its passage was obtained:
    # filled by the reading core, for a turn that reads several documents.
    analysis_id: str = ""
    passage: PassageProof | None = None


@dataclass(frozen=True)
class SourcesEvent:
    sources: AskSources


@dataclass(frozen=True)
class DoneEvent:
    message_id: str
    found: bool
    answer: str | None
    model_id: str | None
    duration_ms: int


@dataclass(frozen=True)
class ErrorEvent:
    message: str


AskEvent = (
    SelectionEvent
    | ReadEvent
    | RoundEvent
    | DeltaEvent
    | CitationEvent
    | SourcesEvent
    | DoneEvent
    | ErrorEvent
)

# Those the reading core sends, for whoever runs it.
ReadingEvent = ReadEvent | RoundEvent | DeltaEvent | CitationEvent
