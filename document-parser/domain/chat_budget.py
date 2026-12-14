"""The bounds of a chat turn (#489), and the time it has.

A turn reads and writes within fixed bounds, whatever the library holds and
whatever the model does. `ChatBudget` is those that are Chat's own, the
sections a turn reads in all among them: it reads across several documents,
where Ask reads one. How many documents are kept is the selection's
(`services.chat_documents`); how many sections a round opens and how much
of each is read is the reading core's, shared with Ask on purpose.

Time is one of the bounds, and it has two marks:

    soft deadline   past it no new round of reading is started: the turn
                    closes with what it has
    hard deadline   past it the turn fails, `deadline_exceeded`, and keeps
                    what it had shown

`TurnWatch` is the time of one turn: each step of the pipeline marks it, so
the same object says where the time went and whether any is left.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from domain.chat_events import TurnDurations
from domain.chat_failures import TurnAbortedError, TurnFailure

if TYPE_CHECKING:
    from datetime import datetime

Stage = Literal["selection", "ranking", "reading", "answering", "proving"]
DEADLINE_EXCEEDED = "The answer took too long and was stopped. Ask again."


@dataclass(frozen=True)
class ChatBudget:
    # Sections a turn reads, all rounds together (docs/design/chat-tab.md
    # §11.2); Ask's is the MCP one, for one document.
    max_reads: int = 8
    # Sections the model is offered to open next, at most.
    shortlist_lines: int = 24
    # Citations kept in one answer: one across documents cites more than Ask's.
    max_citations: int = 16
    # How long the model may take to make a follow-up stand alone; past it
    # the question is ranked as typed.
    rewrite_timeout: float = 15.0
    # How long the ranker may take to look at the relation of each sentence
    # to its passages, once the answer is written; past it, what was not
    # looked at reads "unmeasured". It never holds the answer.
    proof_seconds: float = 4.0
    # The hard deadline of a turn, in seconds (CHAT_TURN_DEADLINE_SECONDS).
    deadline_seconds: float = 180.0
    # The share of it past which no new round is started.
    soft_share: float = 0.6

    def start_watch(self, at: datetime) -> TurnWatch:
        """The time of a turn that starts at `at`."""
        return TurnWatch(budget=self, started_at=at, marked_at=at)

    def fail(self) -> TurnAbortedError:
        """What a turn past its hard deadline ends with."""
        return TurnAbortedError(TurnFailure("deadline_exceeded", DEADLINE_EXCEEDED))


DEFAULT_BUDGET = ChatBudget()


@dataclass
class TurnWatch:
    """The time of one turn: where it went, and whether any is left."""

    budget: ChatBudget
    started_at: datetime
    # The last moment marked.
    marked_at: datetime
    _spent: dict[Stage, int] = field(default_factory=dict)

    def mark(self, stage: Stage, at: datetime) -> None:
        """The time since the last mark went to `stage`.

        Raises:
            TurnAbortedError: `at` is past the hard deadline.
        """
        elapsed = int((at - self.marked_at).total_seconds() * 1000)
        self._spent[stage] = self._spent.get(stage, 0) + elapsed
        self.marked_at = at
        if self._elapsed_seconds > self.budget.deadline_seconds:
            raise self.budget.fail()

    @property
    def is_closing(self) -> bool:
        """Past the soft deadline: the turn starts no new round."""
        return self._elapsed_seconds > self.budget.deadline_seconds * self.budget.soft_share

    def read(self) -> TurnDurations:
        """Where the time went, up to the last mark."""
        return TurnDurations(
            selection=self._spent.get("selection", 0),
            ranking=self._spent.get("ranking", 0),
            reading=self._spent.get("reading", 0),
            answering=self._spent.get("answering", 0),
            proving=self._spent.get("proving", 0),
            total=int(self._elapsed_seconds * 1000),
        )

    @property
    def _elapsed_seconds(self) -> float:
        return (self.marked_at - self.started_at).total_seconds()
