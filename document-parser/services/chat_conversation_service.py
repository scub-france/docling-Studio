"""The chat conversations (#483): created, listed, read, renamed, given a
perimeter, deleted, and asked a question.

Asking is where a turn begins, and where everything that can refuse a
question does so, before any turn exists: a question that is not one, a
conversation that is gone, a perimeter with nothing to read. Past that the
turn is the runner's (`ChatTurnRunner`): stored, run, ended.

Asking twice with the same turn id is asking once: the second call gets the
turn of the first, as it is by then.

A conversation is read with its citations as they stand now (#493): each
says whether its document was edited, analysed again or deleted since, at
the cost of a few queries and of no document; `recheck` is where a reader
asks for a passage to be looked for again.
"""

from __future__ import annotations

from contextlib import aclosing
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from domain.chat import (
    Admission,
    ChatOffError,
    ChatTurn,
    Conversation,
    ConversationNotFoundError,
    TurnNotFoundError,
    TurnRunningError,
    check_question,
    check_title,
    check_turn_id,
)
from domain.chat_selection import list_previous_documents
from services.ask_answer import NOT_FOUND_SENTENCE
from services.ask_prompt import HISTORY_TURNS
from services.chat_documents import TurnPlan

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Mapping
    from datetime import datetime

    from domain.ask import AskHistoryEntry
    from domain.chat import ChatLevel, ConversationSummary
    from domain.chat_events import ProgressEvent, TurnCompleted
    from domain.chat_standing import StandingTurn
    from domain.perimeter import Perimeter, PerimeterMenu, PerimeterScope
    from domain.ports import ChatTurnRepository, ConversationRepository
    from domain.proof import AnchorCheck
    from services.chat_anchor_service import ChatAnchorService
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
    # Where the next page starts: the time and the id of the last listed;
    # None on the last page.
    next_before: datetime | None
    next_before_id: str | None = None


@dataclass(frozen=True)
class ConversationDetail:
    conversation: Conversation
    perimeter_label: str
    running_turn_id: str | None
    # Oldest first; the one that runs is as its events so far have made it.
    # Each as it reads now: a citation whose passage is gone or changed is
    # uncertain, whatever it was when its turn ended.
    turns: tuple[ChatTurn, ...]
    # Where each citation stands against its document now: by the id of its
    # turn, then by its number.
    anchors: Mapping[str, Mapping[int, AnchorCheck]]


class ChatConversationService:
    def __init__(
        self,
        *,
        conversations: ConversationRepository,
        turns: ChatTurnRepository,
        perimeters: PerimeterService,
        pipeline: ChatTurnService,
        runner: ChatTurnRunner,
        anchors: ChatAnchorService,
        now: Callable[[], datetime],
        new_id: Callable[[], str],
    ) -> None:
        self._conversations = conversations
        self._turns = turns
        self._perimeters = perimeters
        self._pipeline = pipeline
        self._runner = runner
        self._anchors = anchors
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

    async def list_recent(
        self, limit: int, before: datetime | None, before_id: str | None = None
    ) -> ConversationPage:
        """A page of the conversations, the last changed first: after the
        one `before` and `before_id` name, the last of the page before."""
        size = max(1, min(limit, PAGE_SIZE))
        found = await self._conversations.list_recent(size + 1, before, before_id)
        page = found[:size]
        labels = await self._perimeters.label([s.conversation.perimeter for s in page])
        last = page[-1].conversation if len(found) > size else None
        return ConversationPage(
            items=tuple(
                ListedConversation(summary, labels[summary.conversation.perimeter])
                for summary in page
            ),
            next_before=last.updated_at if last else None,
            next_before_id=last.id if last else None,
        )

    async def read(self, conversation_id: str) -> ConversationDetail:
        conversation = await self._require(conversation_id)
        await self._release_running(conversation.id)
        stored = await self._turns.list_for_conversation(conversation.id)
        turns = tuple(self._peek(turn) for turn in stored)
        described = await self._describe(conversation)
        standing = await self._anchors.stand(turns)
        return ConversationDetail(
            conversation=conversation,
            perimeter_label=described.perimeter_label,
            running_turn_id=next((turn.id for turn in turns if not turn.is_over), None),
            turns=tuple(read.turn for read in standing),
            anchors={read.turn.id: read.anchors for read in standing},
        )

    def _peek(self, stored: ChatTurn) -> ChatTurn:
        """The turn as this process holds it while it runs it, which is
        ahead of its row; with the re-checks of the row, which are only there."""
        live = self._runner.peek(stored.id)
        return replace(live, rechecks=stored.rechecks) if live else stored

    async def recheck(self, turn_id: str) -> StandingTurn:
        """Look for the passages a turn cites again, in its documents as
        they are now, and return the turn as it then reads.

        Raises:
            TurnNotFoundError: no such turn.
            TurnRunningError: the turn runs: what it cites was read just now.
        """
        # The turn as stored: it is over there once it is over, and it is
        # there that its re-checks are kept.
        turn = await self._turns.find(turn_id)
        if turn is None:
            raise TurnNotFoundError(f"Turn not found: {turn_id}")
        if not turn.is_over and await self._runner.release(turn.id):
            turn = await self._turns.find(turn_id) or turn
        if not turn.is_over:
            raise TurnRunningError(turn.id)
        return await self._anchors.recheck(turn)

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
            running = await self._release_running(conversation.id)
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
        await self._release_running(conversation.id)
        scope = await self._perimeters.resolve(conversation.perimeter)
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
            ranker_id=self._pipeline.ranker_id,
        )
        return await self._runner.start(
            turn, conversation, lambda: self._run(conversation.id, question, scope)
        )

    async def _run(
        self, conversation_id: str, question: str, scope: PerimeterScope
    ) -> AsyncIterator[ProgressEvent | TurnCompleted]:
        """The pipeline of a turn admitted: what it carries of its
        conversation is read once it is the conversation's running turn, so
        a turn that ended just before it is part of it (its labels above all)."""
        plan = await self._plan(conversation_id, question, scope)
        async with aclosing(self._pipeline.run(plan)) as events:
            async for event in events:
                yield event

    async def _plan(self, conversation_id: str, question: str, scope: PerimeterScope) -> TurnPlan:
        """What the turn of a question reads: the perimeter as it is now,
        and what the conversation carries from its turns so far."""
        conversation = await self._require(conversation_id)
        last = await self._turns.find_last_completed(conversation_id)
        return TurnPlan(
            question=question,
            scope=scope,
            labels=dict(conversation.labels),
            previous=list_previous_documents(last.view) if last else (),
            history=tuple(
                _said(entry)
                for entry in await self._turns.list_history(conversation_id, HISTORY_TURNS)
            ),
        )

    async def search_perimeters(self, text: str) -> PerimeterMenu:
        """What a conversation can be asked over, for the text typed."""
        return await self._perimeters.search(text)

    async def _release_running(self, conversation_id: str) -> str | None:
        """The turn of the conversation that runs, once one that is over,
        or that nothing runs any more, no longer holds it (#487)."""
        running = await self._turns.find_running_id(conversation_id)
        if running is not None and await self._runner.release(running):
            return None
        return running

    async def _require(self, conversation_id: str) -> Conversation:
        conversation = await self._conversations.find(conversation_id)
        if conversation is None:
            raise ConversationNotFoundError(f"Conversation not found: {conversation_id}")
        return conversation

    async def _describe(self, conversation: Conversation) -> DescribedConversation:
        labels = await self._perimeters.label([conversation.perimeter])
        return DescribedConversation(conversation, labels[conversation.perimeter])


def _said(entry: AskHistoryEntry) -> AskHistoryEntry:
    """A turn of the history as the model is given it back: one that found
    nothing showed no words, and is given back as saying so."""
    if entry.role == "assistant" and not entry.content.strip():
        return replace(entry, content=NOT_FOUND_SENTENCE)
    return entry
