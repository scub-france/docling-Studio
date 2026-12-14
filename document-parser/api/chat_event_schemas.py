"""The stream of a chat turn on the wire (#487): the data of each event, and
its frame (docs/design/chat-tab.md §7.2).

    id: 3
    event: sections.ranked
    data: {"sectionCount":5,…}

`id` is the number of the event in its turn: 1, 2, 3… with no gap. `data` is
one JSON object on one line, in camelCase. The last event of a turn is
`turn.completed`, `turn.failed` or `turn.cancelled`, and each says when the
turn ended. A client ignores the events and the fields it does not know.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING, assert_never

from api.chat_schemas import (
    DocumentCandidateResponse,
    PerimeterSnapshotResponse,
    SectionCandidateResponse,
    SectionReadResponse,
    SkippedDocumentResponse,
    SourcesResponse,
    TurnFailureResponse,
    TurnSummaryResponse,
)
from api.schemas import _CamelModel
from api.sse import encode_frame
from domain.chat import TurnLevel
from domain.chat_events import (
    DocumentsSelected,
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

    from domain.chat_events import ChatEvent, EventRecord


class TurnStartedData(_CamelModel):
    protocol: int
    turn_id: str
    conversation_id: str
    position: int
    question: str
    level: TurnLevel
    perimeter: PerimeterSnapshotResponse
    created_at: datetime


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
    total: int


class TurnCompletedData(_CamelModel):
    found: bool
    summary: TurnSummaryResponse
    durations_ms: TurnDurationsResponse
    finished_at: datetime


class TurnFailedData(TurnFailureResponse):
    finished_at: datetime


class TurnCancelledData(_CamelModel):
    finished_at: datetime


def to_wire(event: ChatEvent) -> tuple[str, BaseModel]:
    """The name an event is sent under, and its data."""
    match event:
        case TurnStarted():
            return "turn.started", TurnStartedData(**asdict(event))
        case DocumentsSelected():
            return "documents.selected", DocumentsSelectedData(**asdict(event))
        case SectionsRanked():
            return "sections.ranked", SectionsRankedData(**asdict(event))
        case SectionOpened():
            return "section.read", SectionReadResponse(**asdict(event.read))
        case SourcesSummarised():
            return "sources.summarised", SourcesResponse(**asdict(event.sources))
        case TurnCompleted():
            return "turn.completed", TurnCompletedData(
                found=event.found,
                summary=asdict(event.summary),
                durations_ms=asdict(event.durations),
                finished_at=event.finished_at,
            )
        case TurnFailed():
            failure = TurnFailureResponse.from_failure(event.failure)
            return "turn.failed", TurnFailedData(
                **failure.model_dump(), finished_at=event.finished_at
            )
        case TurnCancelled():
            return "turn.cancelled", TurnCancelledData(finished_at=event.finished_at)
        case _:
            assert_never(event)


def encode_record(record: EventRecord) -> str:
    """A numbered event of a turn as its stream carries it."""
    name, data = to_wire(record.event)
    return encode_frame(name, data, event_id=record.id)
