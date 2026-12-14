"""Chat (#483): a conversation over the analysed documents, and its turns.

A conversation is a list of turns asked over a perimeter. A turn is one
question and what answering it did. It is stored the instant it is accepted
and lives on its own from then on: it runs whether or not anybody watches,
and it ends exactly once.

    running ──▶ completed | failed | cancelled
       └──────▶ interrupted   (the process that ran it is gone)

A turn changes through its events only (`domain.chat_events`): `open` sends
the first, `advance` each step, `close` the last. A turn that is over takes
nothing more.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal

from domain.ask import QUESTION_MAX_CHARS
from domain.chat_events import (
    EventRecord,
    TurnCompleted,
    TurnFailed,
    TurnStarted,
    reduce_turn,
)
from domain.chat_view import EMPTY_VIEW, Sent

if TYPE_CHECKING:
    from datetime import datetime

    from domain.chat_events import ChatEvent, ProgressEvent, TerminalEvent, TurnDurations
    from domain.chat_failures import TurnFailure
    from domain.chat_view import TurnView
    from domain.perimeter import Perimeter, PerimeterSnapshot
    from domain.proof import Rechecked

# How far a turn goes: "find" stops at the sections read, "answer" has a
# model word the answer. Chat itself is "off" without a ranker.
TurnLevel = Literal["find", "answer"]
ChatLevel = Literal["off", "find", "answer"]
TurnStatus = Literal["running", "completed", "failed", "cancelled", "interrupted"]
# Why a perimeter gives a question nothing to read.
EmptyReason = Literal["no_document", "none_analysed", "preparing", "tag_gone", "document_gone"]

TERMINAL: frozenset[TurnStatus] = frozenset({"completed", "failed", "cancelled", "interrupted"})
TITLE_MAX_CHARS = 120
# A conversation without a title takes the start of its first question.
DEFAULT_TITLE_CHARS = 60
# Nothing is forgotten silently: past this, the reader starts a new conversation.
MAX_TURNS = 100


class ChatError(Exception):
    """A request Chat refuses."""


class ChatOffError(ChatError):
    """Chat does not run on this server."""


class ConversationNotFoundError(ChatError):
    pass


class TurnNotFoundError(ChatError):
    pass


class TurnFinishedError(ChatError):
    """The turn is over and its events are no longer kept: what it showed
    is read with its conversation."""


class TurnRunningError(ChatError):
    """The conversation already has a turn running: `turn_id`."""

    def __init__(self, turn_id: str) -> None:
        super().__init__("A turn of this conversation is still running")
        self.turn_id = turn_id


class ConversationFullError(ChatError):
    """The conversation holds `MAX_TURNS` turns."""


class PerimeterEmptyError(ChatError):
    """The perimeter has nothing a question could be answered from."""

    def __init__(self, reason: EmptyReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class QuestionInvalidError(ChatError):
    """The question, or the id its turn is given, cannot be accepted."""


class TitleInvalidError(ChatError):
    pass


class TurnClosedError(Exception):
    """An event for a turn that is over, or out of its place in a turn."""


def check_question(text: str) -> str:
    """The question as it is kept, or a refusal."""
    question = text.strip()
    if not question:
        raise QuestionInvalidError("The question must not be empty")
    if len(question) > QUESTION_MAX_CHARS:
        raise QuestionInvalidError(f"A question holds at most {QUESTION_MAX_CHARS} characters")
    return question


def check_turn_id(text: str) -> str:
    """The id a client made for its turn, in its canonical form."""
    try:
        return str(uuid.UUID(text))
    except ValueError as exc:
        raise QuestionInvalidError("The turn id must be a UUID") from exc


def check_title(text: str) -> str:
    title = " ".join(text.split())
    if not 1 <= len(title) <= TITLE_MAX_CHARS:
        raise TitleInvalidError(f"A title holds 1 to {TITLE_MAX_CHARS} characters")
    return title


@dataclass(frozen=True)
class DocumentPin:
    """Exactly which text a turn read of one document."""

    document_id: str
    analysis_id: str
    applied_sequence: int
    label: str


@dataclass
class ChatTurn:
    """One question of a conversation. Its id is made by the client, so
    asking twice with the same id is asking once."""

    id: str
    conversation_id: str
    question: str
    level: TurnLevel
    perimeter: PerimeterSnapshot
    created_at: datetime
    # Its place in the conversation, from 1: given when it is stored.
    position: int = 0
    # Who writes its answer, and who that is sent to when it is outside this
    # machine; None at level "find", where no model writes.
    model_id: str | None = None
    remote_provider: str | None = None
    # What ranked its sections, for the log; not stored.
    ranker_id: str | None = field(default=None, compare=False)
    status: TurnStatus = "running"
    view: TurnView = EMPTY_VIEW
    failure: TurnFailure | None = None
    durations: TurnDurations | None = None
    finished_at: datetime | None = None
    # What looking for the passage of a citation again found, by the number
    # of the citation (#493): asked for after the turn, kept with it.
    rechecks: dict[int, Rechecked] = field(default_factory=dict)

    @property
    def is_over(self) -> bool:
        return self.status in TERMINAL

    @property
    def pins(self) -> tuple[DocumentPin, ...]:
        """The analysis and saved-edit sequence of each document it read."""
        return tuple(
            DocumentPin(d.document_id, d.analysis_id, d.applied_sequence, d.label)
            for d in self.view.documents
            if d.kept
        )

    @property
    def labels(self) -> dict[str, str]:
        """Document id → the label it showed it under, kept or set aside."""
        return {d.document_id: d.label for d in self.view.documents}

    def open(self) -> EventRecord:
        """Its first event: it started."""
        if self.is_over or self.view.last_event_id:
            raise TurnClosedError(f"Turn {self.id} has already started")
        return self._count(
            TurnStarted(
                turn_id=self.id,
                conversation_id=self.conversation_id,
                position=self.position,
                question=self.question,
                level=self.level,
                perimeter=self.perimeter,
                created_at=self.created_at,
                model_id=self.model_id,
                remote_provider=self.remote_provider,
            )
        )

    def advance(self, event: ProgressEvent) -> EventRecord:
        """One more step of a turn that runs."""
        self._require_running()
        return self._count(event)

    def close(self, event: TerminalEvent) -> EventRecord:
        """Its last event. What it showed until then stays; a turn that
        fails or is stopped says what it had sent its model by then."""
        self._require_running()
        if isinstance(event, TurnCompleted):
            self.status, self.durations = "completed", event.durations
        elif isinstance(event, TurnFailed):
            self.status, self.failure = "failed", event.failure
            event = replace(event, sent=event.sent or self._sent_so_far())
        else:
            self.status = "cancelled"
            event = replace(event, sent=event.sent or self._sent_so_far())
        self.finished_at = event.finished_at
        return self._count(event)

    def _sent_so_far(self) -> Sent | None:
        """The sections opened to be sent to the model that writes the
        answer, from the documents they are in; None at level "find", and
        before any was opened. Each section is sent as soon as its round is
        read: an opened one is counted as sent."""
        reads = self.view.reads
        if self.level != "answer" or not reads:
            return None
        return Sent(self.remote_provider, len(reads), len({read.document_id for read in reads}))

    def _require_running(self) -> None:
        if self.is_over:
            raise TurnClosedError(f"Turn {self.id} is over: {self.status}")
        if not self.view.last_event_id:
            raise TurnClosedError(f"Turn {self.id} has not started")

    def _count(self, event: ChatEvent) -> EventRecord:
        record = EventRecord(self.view.last_event_id + 1, event)
        self.view = reduce_turn(self.view, record)
        return record


@dataclass
class Conversation:
    id: str
    perimeter: Perimeter
    created_at: datetime
    updated_at: datetime
    # Empty until it is named, or until its first question names it.
    title: str = ""
    # Document id → "D1", "D2"…, as its turns have shown them: a label, once
    # given, is never given again (`domain.chat_selection.allocate_labels`).
    labels: dict[str, str] = field(default_factory=dict)

    def rename(self, title: str, at: datetime) -> None:
        self.title = check_title(title)
        self.updated_at = at

    def set_perimeter(
        self, perimeter: Perimeter, at: datetime, *, running_turn_id: str | None
    ) -> None:
        """Choose what the next question is asked over; not while one runs."""
        if running_turn_id is not None:
            raise TurnRunningError(running_turn_id)
        self.perimeter = perimeter
        self.updated_at = at

    def record_question(self, question: str, at: datetime) -> None:
        """A question was asked: it names a conversation that has no title."""
        if not self.title:
            self.title = " ".join(question.split())[:DEFAULT_TITLE_CHARS].rstrip()
        self.updated_at = at


@dataclass(frozen=True)
class ConversationSummary:
    """A conversation as a list shows it."""

    conversation: Conversation
    turn_count: int
    running_turn_id: str | None


@dataclass(frozen=True)
class Admission:
    """What asking a question gave: its turn, and whether this call started it."""

    turn: ChatTurn
    created: bool
