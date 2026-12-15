"""The stream of a chat turn on the wire (#487): the data of each event, and
its frame (docs/design/chat-tab.md §7.2).

    id: 3
    event: sections.ranked
    data: {"sectionCount":5,…}

`id` is the number of the event in its turn: 1, 2, 3… with no gap. `data` is
one JSON object on one line, in camelCase. A quote is the document's own
text: what a model wrote under a handle is never sent. The last event of a turn is
`turn.completed`, `turn.failed` or `turn.cancelled`, and each says when the
turn ended. A client ignores the events and the fields it does not know.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING, assert_never

from api.chat_citation_schemas import CitationResponse, SentResponse
from api.chat_proof_schemas import ProofUpdatedData, TurnSummaryResponse
from api.chat_schemas import (
    DocumentCandidateResponse,
    PerimeterSnapshotResponse,
    SectionCandidateResponse,
    SectionReadResponse,
    SkippedDocumentResponse,
    SourcesResponse,
    TurnFailureResponse,
)
from api.schemas import _CamelModel
from api.sse import encode_frame
from domain.chat import TurnLevel
from domain.chat_events import (
    AnswerDelta,
    CitationAdded,
    DocumentsSelected,
    ProofUpdated,
    QuestionRewritten,
    RoundStarted,
    SectionOpened,
    SectionsRanked,
    SourcesSummarised,
    TurnCancelled,
    TurnCompleted,
    TurnFailed,
    TurnStarted,
)
from domain.chat_view import SelectionConfidence

if TYPE_CHECKING:
    from pydantic import BaseModel

    from domain.chat_events import ChatEvent, EventRecord, TerminalEvent
    from domain.chat_view import Sent


class TurnStartedData(_CamelModel):
    protocol: int
    turn_id: str
    conversation_id: str
    position: int
    question: str
    level: TurnLevel
    perimeter: PerimeterSnapshotResponse
    model_id: str | None
    remote_provider: str | None
    created_at: datetime


class QuestionRewrittenData(_CamelModel):
    standalone: str


class RoundStartedData(_CamelModel):
    round: int


class AnswerDeltaData(_CamelModel):
    text: str


class DocumentsSelectedData(_CamelModel):
    confidence: SelectionConfidence
    ranked: int
    not_shown: int
    documents: list[DocumentCandidateResponse]
    skipped: list[SkippedDocumentResponse]


class SectionsRankedData(_CamelModel):
    section_count: int
    unreadable_sections: int
    candidates: list[SectionCandidateResponse]


class TurnDurationsResponse(_CamelModel):
    selection: int
    ranking: int
    reading: int
    answering: int
    proving: int
    total: int


class TurnCompletedData(_CamelModel):
    found: bool
    # The whole answer, with its marks; null at level "find".
    answer: str | None
    summary: TurnSummaryResponse
    sent: SentResponse
    durations_ms: TurnDurationsResponse
    finished_at: datetime


class TurnFailedData(TurnFailureResponse):
    finished_at: datetime
    # What the turn had sent to its model by then; null when nothing.
    sent: SentResponse | None = None


class TurnCancelledData(_CamelModel):
    finished_at: datetime
    # What the turn had sent to its model by then; null when nothing.
    sent: SentResponse | None = None


def to_wire(event: ChatEvent) -> tuple[str, BaseModel]:
    """The name an event is sent under, and its data."""
    match event:
        case TurnStarted():
            return "turn.started", TurnStartedData(**asdict(event))
        case QuestionRewritten():
            return "question.rewritten", QuestionRewrittenData(standalone=event.standalone)
        case DocumentsSelected():
            return "documents.selected", DocumentsSelectedData(**asdict(event))
        case SectionsRanked():
            return "sections.ranked", SectionsRankedData(**asdict(event))
        case SectionOpened():
            return "section.read", SectionReadResponse(**asdict(event.read))
        case RoundStarted():
            return "round.started", RoundStartedData(round=event.round)
        case AnswerDelta():
            return "answer.delta", AnswerDeltaData(text=event.text)
        case CitationAdded():
            return "citation.added", CitationResponse.from_citation(event.citation)
        case SourcesSummarised():
            return "sources.summarised", SourcesResponse(**asdict(event.sources))
        case ProofUpdated():
            return "proof.updated", ProofUpdatedData.from_event(event)
        case TurnCompleted() | TurnFailed() | TurnCancelled():
            return _end_to_wire(event)
        case _:
            assert_never(event)


def _end_to_wire(event: TerminalEvent) -> tuple[str, BaseModel]:
    """The last event of a turn: how it ended, and when."""
    match event:
        case TurnCompleted():
            return "turn.completed", TurnCompletedData(
                found=event.found,
                answer=event.answer,
                summary=asdict(event.summary),
                sent=asdict(event.sent),
                durations_ms=asdict(event.durations),
                finished_at=event.finished_at,
            )
        case TurnFailed():
            failure = TurnFailureResponse.from_failure(event.failure)
            return "turn.failed", TurnFailedData(
                **failure.model_dump(), finished_at=event.finished_at, sent=_sent(event.sent)
            )
        case TurnCancelled():
            return "turn.cancelled", TurnCancelledData(
                finished_at=event.finished_at, sent=_sent(event.sent)
            )
        case _:
            assert_never(event)


def _sent(sent: Sent | None) -> dict | None:
    return asdict(sent) if sent is not None else None


def encode_record(record: EventRecord) -> str:
    """A numbered event of a turn as its stream carries it."""
    name, data = to_wire(record.event)
    return encode_frame(name, data, event_id=record.id)
