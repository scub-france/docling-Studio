"""The chat conversations (#483): created, listed, read, renamed, given a
perimeter, deleted, and asked a question.

Asking is where a turn begins, and where everything that can refuse a
question does so, before any turn exists: a question that is not one, a
conversation that is gone, a perimeter with nothing to read. Past that the
turn is the runner's (`ChatTurnRunner`): stored, run, ended.

Asking twice with the same turn id is asking once: the second call gets the
turn of the first, as it is by then.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.chat import (
    Admission,
    ChatOffError,
    ChatTurn,
    Conversation,
    ConversationNotFoundError,
    check_question,
    check_title,
    check_turn_id,
)
from domain.chat_selection import list_previous_documents
from services.ask_prompt import HISTORY_TURNS
from services.chat_documents import TurnPlan

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from domain.chat import ChatLevel, ConversationSummary
    from domain.perimeter import Perimeter, PerimeterMenu, PerimeterScope
    from domain.ports import ChatTurnRepository, ConversationRepository
    from services.chat_turn_runner import ChatTurnRunner
    from services.chat_turn_service import ChatTurnService
    from services.perimeter_service import PerimeterService

# Conversations a page of the list holds, at most.
PAGE_SIZE = 50


@dataclass(frozen=True)
class DescribedConversation:
    """A conversation, and what its perimeter is called now."""

    conversation: Conversation
    perimeter_label: str


@dataclass(frozen=True)
class ListedConversation:
    summary: ConversationSummary
    perimeter_label: str


@dataclass(frozen=True)
class ConversationPage:
    items: tuple[ListedConversation, ...]
    # Where the next page starts; None on the last.
    next_before: datetime | None


@dataclass(frozen=True)
class ConversationDetail:
    conversation: Conversation
    perimeter_label: str
    running_turn_id: str | None
    # Oldest first; the one that runs is as its events so far have made it.
    turns: tuple[ChatTurn, ...]


class ChatConversationService:
    def __init__(
        self,
        *,
        conversations: ConversationRepository,
        turns: ChatTurnRepository,
        perimeters: PerimeterService,
        pipeline: ChatTurnService,
        runner: ChatTurnRunner,
        now: Callable[[], datetime],
        new_id: Callable[[], str],
    ) -> None:
        self._conversations = conversations
        self._turns = turns
        self._perimeters = perimeters
        self._pipeline = pipeline
        self._runner = runner
        self._now = now
        self._new_id = new_id

    @property
    def level(self) -> ChatLevel:
        return self._pipeline.level

    async def create(self, perimeter: Perimeter, title: str | None) -> DescribedConversation:
        at = self._now()
        conversation = Conversation(
            id=self._new_id(),
            perimeter=perimeter,
            created_at=at,
            updated_at=at,
            title=check_title(title) if title is not None else "",
        )
        await self._conversations.create(conversation)
        return await self._describe(conversation)

    async def list_recent(self, limit: int, before: datetime | None) -> ConversationPage:
        """A page of the conversations, the last changed first."""
        size = max(1, min(limit, PAGE_SIZE))
        found = await self._conversations.list_recent(size + 1, before)
        page = found[:size]
        labels = await self._perimeters.label([s.conversation.perimeter for s in page])
        return ConversationPage(
            items=tuple(
                ListedConversation(summary, labels[summary.conversation.perimeter])
                for summary in page
            ),
            next_before=page[-1].conversation.updated_at if len(found) > size else None,
        )

    async def read(self, conversation_id: str) -> ConversationDetail:
        conversation = await self._require(conversation_id)
        stored = await self._turns.list_for_conversation(conversation.id)
        turns = tuple(self._runner.peek(turn.id) or turn for turn in stored)
        described = await self._describe(conversation)
        return ConversationDetail(
            conversation=conversation,
            perimeter_label=described.perimeter_label,
            running_turn_id=next((turn.id for turn in turns if not turn.is_over), None),
            turns=turns,
        )

    async def update(
        self, conversation_id: str, *, title: str | None, perimeter: Perimeter | None
    ) -> DescribedConversation:
        """Rename the conversation, choose what its next question is asked
        over, or both. The perimeter does not change while a turn runs."""
        conversation = await self._require(conversation_id)
        at = self._now()
        if title is not None:
            conversation.rename(title, at)
        if perimeter is not None:
            running = await self._turns.find_running_id(conversation.id)
            conversation.set_perimeter(perimeter, at, running_turn_id=running)
        await self._conversations.save(conversation)
        return await self._describe(conversation)

    async def delete(self, conversation_id: str) -> None:
        """The conversation and its turns; one that runs is cancelled first."""
        conversation = await self._require(conversation_id)
        running = await self._turns.find_running_id(conversation.id)
        if running is not None:
            await self._runner.cancel(running)
            await self._runner.settle(running)
        await self._conversations.delete(conversation.id)

    async def ask(self, conversation_id: str, turn_id: str, question: str) -> Admission:
        """Accept a question as the turn `turn_id`, or say why it cannot be one.

        Raises:
            QuestionInvalidError, ConversationNotFoundError, PerimeterEmptyError,
            TurnRunningError, ConversationFullError, ChatOffError.
        """
        turn_id, question = check_turn_id(turn_id), check_question(question)
        level = self._pipeline.level
        if level == "off":
            raise ChatOffError("Chat is off: no section ranker could be built")
        conversation = await self._require(conversation_id)
        asked = self._runner.peek(turn_id) or await self._turns.find(turn_id)
        if asked is not None and asked.conversation_id == conversation.id:
            return Admission(asked, created=False)
        scope = await self._perimeters.resolve(conversation.perimeter)
        plan = await self._plan(conversation, question, scope)
        at = self._now()
        conversation.record_question(question, at)
        turn = ChatTurn(
            id=turn_id,
            conversation_id=conversation.id,
            question=question,
            level=level,
            perimeter=scope.snapshot,
            created_at=at,
            model_id=self._pipeline.model_id,
            remote_provider=self._pipeline.remote_provider,
        )
        return await self._runner.start(turn, conversation, lambda: self._pipeline.run(plan))

    async def _plan(
        self, conversation: Conversation, question: str, scope: PerimeterScope
    ) -> TurnPlan:
        """What the turn of a question reads: the perimeter as it is now,
        and what the conversation carries from its turns so far."""
        last = await self._turns.find_last_completed(conversation.id)
        return TurnPlan(
            question=question,
            scope=scope,
            labels=dict(conversation.labels),
            previous=list_previous_documents(last.view) if last else (),
            history=tuple(await self._turns.list_history(conversation.id, HISTORY_TURNS)),
        )

    async def search_perimeters(self, text: str) -> PerimeterMenu:
        """What a conversation can be asked over, for the text typed."""
        return await self._perimeters.search(text)

    async def _require(self, conversation_id: str) -> Conversation:
        conversation = await self._conversations.find(conversation_id)
        if conversation is None:
            raise ConversationNotFoundError(f"Conversation not found: {conversation_id}")
        return conversation

    async def _describe(self, conversation: Conversation) -> DescribedConversation:
        labels = await self._perimeters.label([conversation.perimeter])
        return DescribedConversation(conversation, labels[conversation.perimeter])
