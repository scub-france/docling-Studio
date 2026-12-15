"""Chat API (#487, #488) — the conversations, and what they are asked over.

    GET    /api/chat/perimeters?q=         the perimeters to choose from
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
from api.chat_conversation_schemas import (
    ConversationDetailResponse,
    ConversationPageResponse,
    ConversationResponse,
    CreateConversationRequest,
    UpdateConversationRequest,
)
from api.chat_perimeter_schemas import PerimeterMenuResponse
from services.chat_conversation_service import PAGE_SIZE

router = APIRouter(prefix="/api/chat", tags=["chat"])
# What is typed in the perimeter menu: a few words of a title or of a tag.
PERIMETER_SEARCH_MAX_CHARS = 120


@router.get("/perimeters", response_model=PerimeterMenuResponse)
async def search_perimeters(
    service: deps.ChatServiceDep,
    q: Annotated[str, Query(max_length=PERIMETER_SEARCH_MAX_CHARS)] = "",
) -> PerimeterMenuResponse:
    """The library, the tags whose label holds `q` and the documents whose
    title or file name holds it, 8 of each at most. Only what can be read is
    counted and offered."""
    return PerimeterMenuResponse.from_menu(await service.search_perimeters(q))


@router.post("/conversations", status_code=201, response_model=ConversationResponse)
async def create_conversation(
    body: CreateConversationRequest, service: deps.ChatServiceDep
) -> ConversationResponse:
    """Open a conversation. Without a title it takes its first question's."""
    described = await service.create(body.perimeter.to_domain(), body.title)
    return ConversationResponse.from_described(described)


@router.get("/conversations", response_model=ConversationPageResponse)
async def list_conversations(
    service: deps.ChatServiceDep,
    limit: Annotated[int, Query(ge=1, le=PAGE_SIZE)] = PAGE_SIZE,
    before: datetime | None = None,
    before_id: Annotated[str | None, Query(alias="beforeId", max_length=64)] = None,
) -> ConversationPageResponse:
    """A page of conversations. `before` and `beforeId` are the `nextBefore`
    and the `nextBeforeId` of the page before."""
    page = await service.list_recent(limit, before, before_id)
    return ConversationPageResponse.from_page(page)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
async def read_conversation(
    conversation_id: str, service: deps.ChatServiceDep
) -> ConversationDetailResponse:
    """The conversation and its turns, oldest first. A turn that runs is
    given as its events so far have built it."""
    return ConversationDetailResponse.from_detail(await service.read(conversation_id))


@router.patch("/conversations/{conversation_id}", response_model=ConversationResponse)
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


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, service: deps.ChatServiceDep) -> Response:
    await service.delete(conversation_id)
    return Response(status_code=204)
