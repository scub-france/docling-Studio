"""Which documents a chat turn reads, and in what order it opens them (#488).

A question asked over the library or a tag is not read in every document:
the ranker scores the card of each one, and a fixed rule keeps a few. The
model never chooses a document.

    kept     the `keep` best ranked ("ranked"), and the documents the turn
             before cited that the ranking would have left out ("previous",
             `MAX_STICKY` at most): a follow-up stays on what it was about.
    shown    the kept ones, then the best of the others, set aside:
             `MAX_DOCUMENT_CANDIDATES` in all.

Pure functions over positions: of a document in its perimeter, of a section
in the pool of the documents kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.chat_view import MAX_DOCUMENT_CANDIDATES

if TYPE_CHECKING:
    from collections.abc import Collection, Hashable, Mapping, Sequence

    from domain.ask_ranking import Standing
    from domain.chat_view import KeptReason, TurnView

# Documents kept because the turn before cited them, whatever their rank.
MAX_STICKY = 2


@dataclass(frozen=True)
class Choice:
    """A document of the perimeter, as the ranking of a question leaves it."""

    # Its place in the perimeter.
    position: int
    rank: int
    # 0 to 1, relative to the best document of the turn.
    score: float
    # Why it is read; None for a document set aside.
    reason: KeptReason | None

    @property
    def kept(self) -> bool:
        return self.reason is not None


def keep_documents(standing: Standing, sticky: Sequence[int], keep: int) -> tuple[Choice, ...]:
    """The documents shown for a question: those kept, then the best of
    those set aside, each list best ranked first.

    `sticky` are the positions of the documents the turn before cited. One
    the ranking keeps anyway is kept as "ranked"; the best `MAX_STICKY` of
    the others are kept as "previous".
    """
    reasons: dict[int, KeptReason] = dict.fromkeys(standing.order[:keep], "ranked")
    wanted = set(sticky) - set(reasons)
    for position in [p for p in standing.order if p in wanted][:MAX_STICKY]:
        reasons[position] = "previous"
    kept = [position for position in standing.order if position in reasons]
    aside = [position for position in standing.order if position not in reasons]
    ranks = {position: rank for rank, position in enumerate(standing.order, start=1)}
    return tuple(
        Choice(position, ranks[position], standing.scores[position], reasons.get(position))
        for position in [*kept, *aside[: max(MAX_DOCUMENT_CANDIDATES - len(kept), 0)]]
    )


def order_first_round(order: Sequence[int], owners: Sequence[Hashable]) -> list[int]:
    """The order the sections of the pool are opened in: the best section of
    each document first, the documents in the order the pool lists them
    (their rank), then every other section by score.

    `order` is the pool by score, best first; `owners[position]` says which
    document the section at `position` belongs to. Each document kept is
    opened before any is opened twice: one long document that matches the
    words of the question does not take the whole round.
    """
    best: dict[Hashable, int] = {}
    for position in order:
        best.setdefault(owners[position], position)
    first = [best[owner] for owner in dict.fromkeys(owners) if owner in best]
    opened = set(first)
    return [*first, *(position for position in order if position not in opened)]


def build_shortlist(order: Sequence[int], opened: Collection[int], limit: int) -> tuple[int, ...]:
    """The sections a model may ask to open next: the best ranked of the
    pool that are not opened yet, `limit` at most, best first. Its lines are
    numbered S1, S2… as they stand here, for the round they are shown in."""
    waiting = (position for position in order if position not in opened)
    return tuple(position for position, _ in zip(waiting, range(limit), strict=False))


def list_previous_documents(view: TurnView) -> tuple[str, ...]:
    """The documents a completed turn leaned on, for the question after it:
    those its answer cited, in the order cited. A turn no model answered
    cited none."""
    return tuple(dict.fromkeys(citation.document_id for citation in view.citations))


def allocate_labels(known: Mapping[str, str], document_ids: Sequence[str]) -> dict[str, str]:
    """The label of each of these documents in a conversation that has given
    the labels `known`: a document keeps its own, a new one takes the next
    of "D1", "D2"… in the order asked. A label is never given twice."""
    labels = dict(known)
    for document_id in document_ids:
        if document_id not in labels:
            labels[document_id] = f"D{len(labels) + 1}"
    return {document_id: labels[document_id] for document_id in document_ids}
