"""Ask (#462) — what one turn of the chat over a document is made of.

A turn is a fixed pipeline, not an agent: the sections of the document are
ranked against the question, the best ones are read, and, when a model is
configured, it writes an answer whose quotes the server checks in the
document. These are the value objects of that turn: what was offered, what
was read, what is cited, and the events a turn sends as it goes.

The rules live beside them: `ask_sections` (candidates and reads),
`ask_ranking` (order, rounds, what is shown) and `ask_markers` (the model's
citation syntax).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from datetime import datetime

# How far a turn goes: "find" stops at the sections read (no model writes),
# "answer" has a model word the answer. "off" is the service without a ranker.
AskLevel = Literal["off", "find", "answer"]
# "low": the ranker itself doubts any section answers. Shown, never acted on.
AskConfidence = Literal["ok", "low"]
AskRole = Literal["user", "assistant"]

QUESTION_MAX_CHARS = 2000
# What a model may write in one reply, in tokens: an answer is a few
# sentences, and a model that never stops must not hold a turn.
ANSWER_MAX_TOKENS = 1024
# Room for a reasoning model's thinking, which counts against the same limit
# as its answer and must not use it up. A local host is given less: the room
# is also added to the window it allocates on this machine.
THINKING_TOKENS = 3072
LOCAL_THINKING_TOKENS = 2048
# Sampling temperature of a local model's answers. Not 0: at temperature 0 a
# reasoning model can loop for good on an odd passage. ASK_TEMPERATURE
# overrides it.
ANSWER_TEMPERATURE = 0.6
# The same bound on the reader's side, in characters: past it the reply is
# no longer read.
ANSWER_MAX_CHARS = 6000
# Citations kept in one answer; a marker past them leaves no mark.
MAX_CITATIONS = 12
# Turns kept in a thread: the oldest go when a new one is stored.
MAX_THREAD_TURNS = 50


class AskError(Exception):
    """A question that cannot become a turn."""


class AskNotFoundError(AskError):
    """The analysis does not exist."""


class AskUnavailableError(AskError):
    """The analysis has nothing to read: not completed, no pages, or kept
    without its Docling document."""


class AskInvalidError(AskError):
    """The request does not fit the document: a scope that is not in it."""


class AskOffError(AskError):
    """No ranker could be built: Ask cannot run at all."""


class ChatModelError(Exception):
    """Raised by a `ChatModel` that cannot answer: host unreachable, unknown
    model, a broken stream. The message is shown to the reader: it names the
    model, never the host or what the host said."""


class RankerLoadError(Exception):
    """Raised by a `SectionRanker` whose model cannot be loaded: nothing to
    fetch it from, a folder that is not a model. Not a failure of one
    ranking: another ranker may take over for good."""


@dataclass(frozen=True)
class ChatMessage:
    """One message of a conversation with a chat model."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class Ranking:
    """A ranker's answer: one score per passage, higher is better, on the
    ranker's own scale. `none_score` is the score of "no passage answers",
    when the ranker has one."""

    scores: tuple[float, ...]
    none_score: float | None = None


@dataclass(frozen=True)
class AskScope:
    """The section a question is asked inside."""

    ref: str
    title: str


@dataclass(frozen=True)
class AskCandidate:
    """A section offered for a question, with its rank and whether it was read."""

    rank: int
    ref: str
    title: str
    breadcrumb: str
    page_start: int
    page_end: int
    est_tokens: int
    # 0 to 1, relative to the best candidate of the turn.
    score: float
    read: bool
    snippet: str


@dataclass(frozen=True)
class AskRead:
    """A section as it was opened: what was read of it, and what it cost."""

    ref: str
    title: str
    page_start: int
    page_end: int
    tokens: int
    element_refs: tuple[str, ...]


@dataclass(frozen=True)
class AskMark:
    """One line of a quote on its page, in fractions of the page from the
    top-left corner: `(left, top, right, bottom)`."""

    page: int
    rect: tuple[float, float, float, float]


@dataclass(frozen=True)
class AskCitation:
    """A quote of the answer, and where the document holds it.

    `verified` is the server's word, not the model's: false when the words are
    not in the element. `bbox` is in page points from the top-left corner.
    """

    n: int
    ref: str
    label: str
    section_ref: str
    section_title: str
    page: int | None
    bbox: tuple[float, float, float, float] | None
    quote: str
    verified: bool
    marks: tuple[AskMark, ...] = ()


@dataclass(frozen=True)
class AskSources:
    """How much of the document a turn read."""

    sections_read: int
    sections_total: int
    tokens_read: int
    tokens_total: int
    percent: int


# --- The events of a turn, in the order a turn sends them --------------------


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


# --- The stored conversation ---------------------------------------------------


@dataclass(frozen=True)
class AskMessage:
    """One message of the thread of an analysis.

    A question carries its scope; an answer carries everything the turn
    showed, and the saved-edit sequence of the document it read.
    """

    id: str
    role: AskRole
    content: str
    created_at: datetime
    scope: AskScope | None = None
    level: AskLevel | None = None
    found: bool | None = None
    confidence: AskConfidence | None = None
    section_count: int | None = None
    unreadable_sections: int = 0
    candidates: tuple[AskCandidate, ...] = ()
    reads: tuple[AskRead, ...] = ()
    citations: tuple[AskCitation, ...] = ()
    sources: AskSources | None = None
    model_id: str | None = None
    applied_sequence: int | None = None
    # The analysis has saved edits newer than the ones this answer read.
    # Computed when the thread is read, never stored.
    stale: bool = False


@dataclass(frozen=True)
class AskHistoryEntry:
    """An earlier message as a new turn needs it: who said what, and how far
    the turn went. Nothing of what the answer showed."""

    role: AskRole
    content: str
    scope: AskScope | None = None
    level: AskLevel | None = None


@dataclass(frozen=True)
class AskThread:
    analysis_id: str
    messages: tuple[AskMessage, ...] = ()


def is_stale(message: AskMessage, current_sequence: int) -> bool:
    """Whether the page may no longer hold what an answer read."""
    return message.applied_sequence is not None and current_sequence > message.applied_sequence
