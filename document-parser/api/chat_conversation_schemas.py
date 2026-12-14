"""Wire models of the conversations of the Chat API (#487,
docs/design/chat-tab.md §9.3): created, listed, read, renamed. A
conversation read whole carries its turns as `api/chat_schemas.py` writes
them.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from api.chat_schemas import TurnResponse
from api.schemas import _CamelModel
from domain.perimeter import Perimeter

if TYPE_CHECKING:
    from domain.chat import Conversation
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
    # Pass them as `before` and `beforeId` for the next page; null on the last.
    next_before: datetime | None
    next_before_id: str | None = None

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
            next_before_id=page.next_before_id,
        )


class ConversationDetailResponse(ConversationResponse):
    running_turn_id: str | None
    turns: list[TurnResponse]

    @classmethod
    def from_detail(cls, detail: ConversationDetail) -> ConversationDetailResponse:
        return cls(
            **cls.describe(detail.conversation, detail.perimeter_label),
            running_turn_id=detail.running_turn_id,
            turns=[
                TurnResponse.from_turn(turn, detail.anchors.get(turn.id)) for turn in detail.turns
            ],
        )
