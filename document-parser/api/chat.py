"""Chat API (#487) — the conversations.

    POST   /api/chat/conversations         a conversation over a perimeter
    GET    /api/chat/conversations         the conversations, last changed first
    GET    /api/chat/conversations/{id}    one, with its turns
    PATCH  /api/chat/conversations/{id}    its title, its perimeter
    DELETE /api/chat/conversations/{id}    forget it; a turn that runs is cancelled

A refusal is `{detail, code}` (`api/errors.py`). Every route answers
`503 chat_off` where Chat does not run. The turns are in `api/chat_turns.py`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response

from api import deps  # noqa: TC001
from api.chat_schemas import (
    ConversationDetailResponse,
    ConversationPageResponse,
    ConversationResponse,
    CreateConversationRequest,
    UpdateConversationRequest,
)
from services.chat_conversation_service import PAGE_SIZE

router = APIRouter(prefix="/api/chat/conversations", tags=["chat"])


@router.post("", status_code=201, response_model=ConversationResponse)
async def create_conversation(
    body: CreateConversationRequest, service: deps.ChatServiceDep
) -> ConversationResponse:
    """Open a conversation. Without a title it takes its first question's."""
    described = await service.create(body.perimeter.to_domain(), body.title)
    return ConversationResponse.from_described(described)


@router.get("", response_model=ConversationPageResponse)
async def list_conversations(
    service: deps.ChatServiceDep,
    limit: Annotated[int, Query(ge=1, le=PAGE_SIZE)] = PAGE_SIZE,
    before: datetime | None = None,
) -> ConversationPageResponse:
    """A page of conversations. `before` is the `nextBefore` of the page before."""
    return ConversationPageResponse.from_page(await service.list_recent(limit, before))


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def read_conversation(
    conversation_id: str, service: deps.ChatServiceDep
) -> ConversationDetailResponse:
    """The conversation and its turns, oldest first. A turn that runs is
    given as its events so far have built it."""
    return ConversationDetailResponse.from_detail(await service.read(conversation_id))


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: str, body: UpdateConversationRequest, service: deps.ChatServiceDep
) -> ConversationResponse:
    """Rename it, or choose what its next question is asked over."""
    described = await service.update(
        conversation_id,
        title=body.title,
        perimeter=body.perimeter.to_domain() if body.perimeter else None,
    )
    return ConversationResponse.from_described(described)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, service: deps.ChatServiceDep) -> Response:
    await service.delete(conversation_id)
    return Response(status_code=204)
