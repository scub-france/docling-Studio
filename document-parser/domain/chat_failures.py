"""How a chat turn fails (#483, #489): what the reader is told, and whether
asking again may get past it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

FailureCode = Literal[
    # The chat model could not answer: host down, unknown model, broken stream.
    "model_unavailable",
    # The model wrote no answer at all.
    "model_empty",
    # The turn passed its hard deadline (`domain.chat_budget`).
    "deadline_exceeded",
    "ranker_failed",
    "nothing_readable",
    "internal",
]
# The failures asking again may get past.
RETRYABLE: frozenset[FailureCode] = frozenset(
    {"model_unavailable", "model_empty", "deadline_exceeded", "ranker_failed"}
)


@dataclass(frozen=True)
class TurnFailure:
    code: FailureCode
    # Shown to the reader: never a host, never the text of a document.
    message: str

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE


class TurnAbortedError(Exception):
    """A turn that cannot go on: `failure` is what the reader is told."""

    def __init__(self, failure: TurnFailure) -> None:
        super().__init__(failure.message)
        self.failure = failure
