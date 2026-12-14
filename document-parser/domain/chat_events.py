"""The events of a chat turn (#483), and the view they add up to.

A turn tells what it does as it does it: it started, how it understood the
question, which documents it kept, which sections it ranked and opened, the
answer piece by piece with the passages it stands on, how much it read, then
how it ended. The events are numbered 1, 2, 3… inside their turn, with no gap, and
exactly one of them ends it: completed, failed or cancelled.

The list of events is the one account of a turn. What is shown while it runs
and what is stored when it ends are both `reduce_turn` applied to that list,
so a reader who reloads sees what the stream had drawn. The client runs the
same reduction over the same events.

Order, by construction of the pipeline (`services/chat_turn_service.py`):

    turn.started  question.rewritten?  documents.selected  sections.ranked
    ( section.read+  ( answer.delta | citation.added )*  round.started? )+
    sources.summarised  proof.updated?  turn.completed

`citation.added` for the number n follows the `answer.delta` that carries
its mark, and comes before any later delta. A round whose reply said the
excerpts do not answer, while sections were left, sends no delta.
`proof.updated` comes once, for an answer that found: it may turn a citation
from solid to uncertain, never the other way round.

`turn.failed` or `turn.cancelled` may take the place of anything after
`turn.started`.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import TYPE_CHECKING, Any, assert_never

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from domain.chat import TurnLevel
    from domain.chat_failures import TurnFailure
    from domain.chat_view import (
        ChatCitation,
        ChatSources,
        DocumentCandidate,
        SectionCandidate,
        SectionRead,
        SelectionConfidence,
        Sent,
        SkippedDocument,
        TurnSummary,
        TurnView,
    )
    from domain.claims import Claim
    from domain.figures import FiguresCheck
    from domain.perimeter import PerimeterSnapshot
    from domain.proof import Certainty, RelatesMethod, RelatesProof

# Raised when a client written for the events below could no longer read them.
PROTOCOL = 1


@dataclass(frozen=True)
class TurnStarted:
    """The question was accepted and is stored. Always the first event."""

    turn_id: str
    conversation_id: str
    position: int
    question: str
    level: TurnLevel
    perimeter: PerimeterSnapshot
    created_at: datetime
    # Who writes the answer, and who the excerpts are sent to when that is
    # outside this machine. None at level "find".
    model_id: str | None = None
    remote_provider: str | None = None
    protocol: int = PROTOCOL


@dataclass(frozen=True)
class QuestionRewritten:
    """The question as the turn understood it: a follow-up rewritten to
    stand alone. Only when it differs from the question asked."""

    standalone: str


@dataclass(frozen=True)
class DocumentsSelected:
    """The documents of the perimeter that are read, those set aside, and
    those that could not be read. Once a turn."""

    confidence: SelectionConfidence
    # Documents the ranker scored; none when the perimeter is one document.
    ranked: int
    # Documents of the perimeter that are not in `documents`.
    not_shown: int
    documents: tuple[DocumentCandidate, ...]
    skipped: tuple[SkippedDocument, ...]


@dataclass(frozen=True)
class SectionsRanked:
    """Every section of the documents kept, ranked in one list. Once a turn."""

    section_count: int
    unreadable_sections: int
    candidates: tuple[SectionCandidate, ...]


@dataclass(frozen=True)
class SectionOpened:
    read: SectionRead


@dataclass(frozen=True)
class RoundStarted:
    """The sections read did not answer: more are opened. From 2."""

    round: int


@dataclass(frozen=True)
class AnswerDelta:
    """The next piece of the answer. Its marks are the server's."""

    text: str


@dataclass(frozen=True)
class CitationAdded:
    citation: ChatCitation


@dataclass(frozen=True)
class SourcesSummarised:
    sources: ChatSources


@dataclass(frozen=True)
class ProvedCitation:
    """Link 2 of the proof of a citation, and the certainty with it."""

    n: int
    figures: FiguresCheck
    missing_figures: tuple[str, ...]
    relates: RelatesProof
    certainty: Certainty


@dataclass(frozen=True)
class ProofUpdated:
    """The answer is whole: its sentences, and what each citation is worth
    now that the sentence it backs can be read against its passage."""

    claims: tuple[Claim, ...]
    citations: tuple[ProvedCitation, ...]
    relates_method: RelatesMethod


@dataclass(frozen=True)
class TurnDurations:
    """Where the time of a completed turn went, in milliseconds."""

    selection: int
    ranking: int
    reading: int
    answering: int
    proving: int
    total: int


@dataclass(frozen=True)
class TurnCompleted:
    found: bool
    # The whole answer, as its deltas spelled it; None at level "find".
    answer: str | None
    summary: TurnSummary
    sent: Sent
    durations: TurnDurations
    finished_at: datetime


@dataclass(frozen=True)
class TurnFailed:
    failure: TurnFailure
    finished_at: datetime
    # What it had sent to its model by then; None when it sent nothing.
    sent: Sent | None = None


@dataclass(frozen=True)
class TurnCancelled:
    finished_at: datetime
    # What it had sent to its model by then; None when it sent nothing.
    sent: Sent | None = None


ProgressEvent = (
    QuestionRewritten
    | DocumentsSelected
    | SectionsRanked
    | SectionOpened
    | RoundStarted
    | AnswerDelta
    | CitationAdded
    | SourcesSummarised
    | ProofUpdated
)
TerminalEvent = TurnCompleted | TurnFailed | TurnCancelled
ChatEvent = TurnStarted | ProgressEvent | TerminalEvent


@dataclass(frozen=True)
class EventRecord:
    """An event with its number in its turn."""

    id: int
    event: ChatEvent


def _read_fields(event: DocumentsSelected | SectionsRanked) -> dict[str, Any]:
    return {field.name: getattr(event, field.name) for field in fields(event)}


def apply_proof(
    citations: Sequence[ChatCitation], proved: Sequence[ProvedCitation]
) -> tuple[ChatCitation, ...]:
    """The citations with the second link of their proof, each that was
    given one."""
    links = {link.n: link for link in proved}
    return tuple(
        _prove(citation, links[citation.n]) if citation.n in links else citation
        for citation in citations
    )


def _prove(citation: ChatCitation, link: ProvedCitation) -> ChatCitation:
    proof = replace(
        citation.proof,
        figures=link.figures,
        missing_figures=link.missing_figures,
        relates=link.relates,
    )
    return replace(citation, proof=proof, certainty=link.certainty)


def _count_proof(view: TurnView, event: ProofUpdated) -> TurnView:
    return replace(
        view,
        claims=event.claims,
        relates_method=event.relates_method,
        citations=apply_proof(view.citations, event.citations),
    )


def reduce_turn(view: TurnView, record: EventRecord) -> TurnView:
    """The view once `record` is counted in.

    Only the next event counts: one the view already holds (replayed after a
    reconnection) or one that would leave a gap changes nothing. The same
    events, in the same order, always give the same view.
    """
    if record.id != view.last_event_id + 1:
        return view
    counted = replace(view, last_event_id=record.id)
    event = record.event
    match event:
        case DocumentsSelected() | SectionsRanked():
            # Their fields are the view's, under the same names.
            return replace(counted, **_read_fields(event))
        case QuestionRewritten():
            return replace(counted, standalone=event.standalone)
        case SectionOpened():
            return replace(counted, reads=(*counted.reads, event.read))
        case AnswerDelta():
            return replace(counted, answer=counted.answer + event.text)
        case CitationAdded():
            return replace(counted, citations=(*counted.citations, event.citation))
        case SourcesSummarised():
            return replace(counted, sources=event.sources)
        case ProofUpdated():
            return _count_proof(counted, event)
        case TurnCompleted():
            return replace(counted, found=event.found, summary=event.summary, sent=event.sent)
        case TurnFailed() | TurnCancelled():
            return replace(counted, sent=event.sent)
        case TurnStarted() | RoundStarted():
            # They change the turn itself, not what it shows.
            return counted
        case _:
            assert_never(event)
