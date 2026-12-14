"""Wire models of the Chat API (#487): conversations and their turns
(docs/design/chat-tab.md §9.3, §9.4).

A stored turn and the events of a running one (`api/chat_event_schemas.py`)
carry the same objects under the same names: a client that applies the
events of a turn one by one ends with the `TurnResponse` its conversation
returns.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING

from api.schemas import _CamelModel
from domain.chat import FailureCode, TurnLevel, TurnStatus
from domain.chat_view import KeptReason, SelectionConfidence, SkippedReason
from domain.perimeter import Perimeter, PerimeterKind

if TYPE_CHECKING:
    from domain.chat import ChatTurn, Conversation, TurnFailure
    from services.chat_conversation_service import (
        ConversationDetail,
        ConversationPage,
        DescribedConversation,
    )


class PerimeterBody(_CamelModel):
    """`{kind: "library"}`, `{kind: "tag", tag}` or `{kind: "document", documentId}`."""

    kind: str
    # The key of the tag, as `GET /api/tags` gives it.
    tag: str | None = None
    document_id: str | None = None

    def to_domain(self) -> Perimeter:
        return Perimeter(kind=self.kind, tag_key=self.tag, document_id=self.document_id)

    @classmethod
    def from_domain(cls, perimeter: Perimeter) -> PerimeterBody:
        return cls(kind=perimeter.kind, tag=perimeter.tag_key, document_id=perimeter.document_id)


class CreateConversationRequest(_CamelModel):
    perimeter: PerimeterBody
    title: str | None = None


class UpdateConversationRequest(_CamelModel):
    title: str | None = None
    perimeter: PerimeterBody | None = None


class AskTurnRequest(_CamelModel):
    # Made by the client: sending the same one again starts nothing.
    turn_id: str
    question: str


class PerimeterSnapshotResponse(_CamelModel):
    kind: PerimeterKind
    label: str
    size: int
    preparing: int


class DocumentCandidateResponse(_CamelModel):
    label: str
    document_id: str
    analysis_id: str
    applied_sequence: int
    title: str
    filename: str
    page_count: int | None
    section_count: int
    rank: int
    score: float
    kept: bool
    reason: KeptReason | None


class SkippedDocumentResponse(_CamelModel):
    document_id: str
    title: str
    reason: SkippedReason


class SectionCandidateResponse(_CamelModel):
    label: str
    document_id: str
    ref: str
    title: str
    breadcrumb: str
    position: int
    page_start: int
    page_end: int
    est_tokens: int
    rank: int
    score: float
    snippet: str


class SectionReadResponse(_CamelModel):
    order: int
    round: int
    label: str
    document_id: str
    analysis_id: str
    ref: str
    title: str
    position: int
    page_start: int
    page_end: int
    tokens: int
    element_refs: list[str]


class CoverageResponse(_CamelModel):
    sections_read: int
    sections_total: int
    tokens_read: int
    tokens_total: int
    percent: int


class DocumentCoverageResponse(CoverageResponse):
    label: str
    document_id: str
    analysis_id: str
    unreadable_sections: int


class SourcesResponse(_CamelModel):
    totals: CoverageResponse
    by_document: list[DocumentCoverageResponse]


class TurnSummaryResponse(_CamelModel):
    documents_read: int
    sections_read: int
    sections_total: int


class TurnFailureResponse(_CamelModel):
    code: FailureCode
    message: str
    retryable: bool

    @classmethod
    def from_failure(cls, failure: TurnFailure) -> TurnFailureResponse:
        return cls(code=failure.code, message=failure.message, retryable=failure.retryable)


# --- Conversations and their turns ---------------------------------------------


class TurnResponse(_CamelModel):
    """A turn as it is now: stored, or built by the events sent so far. To
    follow one that runs, subscribe after `lastEventId`."""

    id: str
    conversation_id: str
    position: int
    status: TurnStatus
    last_event_id: int
    level: TurnLevel
    question: str
    perimeter: PerimeterSnapshotResponse
    created_at: datetime
    confidence: SelectionConfidence | None
    ranked: int
    not_shown: int
    documents: list[DocumentCandidateResponse]
    skipped: list[SkippedDocumentResponse]
    section_count: int
    unreadable_sections: int
    candidates: list[SectionCandidateResponse]
    reads: list[SectionReadResponse]
    sources: SourcesResponse | None
    found: bool | None
    summary: TurnSummaryResponse | None
    failure: TurnFailureResponse | None
    finished_at: datetime | None

    @classmethod
    def from_turn(cls, turn: ChatTurn) -> TurnResponse:
        return cls(
            id=turn.id,
            conversation_id=turn.conversation_id,
            position=turn.position,
            status=turn.status,
            level=turn.level,
            question=turn.question,
            perimeter=asdict(turn.perimeter),
            created_at=turn.created_at,
            failure=TurnFailureResponse.from_failure(turn.failure) if turn.failure else None,
            finished_at=turn.finished_at,
            **asdict(turn.view),
        )


class TurnAdmissionResponse(_CamelModel):
    turn: TurnResponse


class TurnStatusResponse(_CamelModel):
    status: TurnStatus


class ConversationResponse(_CamelModel):
    id: str
    title: str
    perimeter: PerimeterBody
    perimeter_label: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def describe(cls, conversation: Conversation, perimeter_label: str) -> dict:
        """The fields every form of a conversation carries."""
        return {
            "id": conversation.id,
            "title": conversation.title,
            "perimeter": PerimeterBody.from_domain(conversation.perimeter),
            "perimeter_label": perimeter_label,
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
        }

    @classmethod
    def from_described(cls, described: DescribedConversation) -> ConversationResponse:
        return cls(**cls.describe(described.conversation, described.perimeter_label))


class ConversationSummaryResponse(ConversationResponse):
    turn_count: int
    running_turn_id: str | None


class ConversationPageResponse(_CamelModel):
    items: list[ConversationSummaryResponse]
    # Pass it as `before` for the next page; null on the last.
    next_before: datetime | None

    @classmethod
    def from_page(cls, page: ConversationPage) -> ConversationPageResponse:
        return cls(
            items=[
                ConversationSummaryResponse(
                    **ConversationResponse.describe(
                        item.summary.conversation, item.perimeter_label
                    ),
                    turn_count=item.summary.turn_count,
                    running_turn_id=item.summary.running_turn_id,
                )
                for item in page.items
            ],
            next_before=page.next_before,
        )


class ConversationDetailResponse(ConversationResponse):
    running_turn_id: str | None
    turns: list[TurnResponse]

    @classmethod
    def from_detail(cls, detail: ConversationDetail) -> ConversationDetailResponse:
        return cls(
            **cls.describe(detail.conversation, detail.perimeter_label),
            running_turn_id=detail.running_turn_id,
            turns=[TurnResponse.from_turn(turn) for turn in detail.turns],
        )
