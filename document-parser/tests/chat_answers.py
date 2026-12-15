"""What the tests of an answered chat turn share (#489): a model that points
where the test says, and what a turn sent and stored."""

from __future__ import annotations

import asyncio
import json
import re
from typing import TYPE_CHECKING

from api.chat_event_schemas import encode_record
from api.chat_schemas import TurnResponse
from domain.ask_markers import find_handle_lines
from domain.element_reader import resolve
from domain.parse_index import build_index
from infra.docling_tree import DoclingTreeReader
from infra.llm.stub_chat import StubChatModel
from persistence.analysis_repo import SqliteAnalysisRepository
from tests.chat_helpers import TURN_1, ChatRig, read_events

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from domain.ask import ChatMessage
    from domain.chat import ChatTurn
    from domain.perimeter import Perimeter

# A line of the shortlist as a prompt shows it: its number, the label of
# its document, where it is.
SHORTLIST_LINE = re.compile(r"^S(\d+) (D\d+) \u203a (.+) \(pages? [\d-]+\)$", re.MULTILINE)


class PointingChat:
    """A chat model whose replies a test writes from the prompt it is given:
    a passage is pointed at by its words, whatever handle the turn gave it.

    A reply is a text, an error to raise, or a function of the prompt."""

    def __init__(
        self, *replies: str | Exception | Callable[[str], str], remote: str | None = None
    ) -> None:
        self._replies = list(replies)
        self._remote = remote
        self.prompts: list[list[ChatMessage]] = []
        self.contexts: list[int | None] = []

    @property
    def model_id(self) -> str:
        return "pointing"

    @property
    def remote_provider(self) -> str | None:
        return self._remote

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        self.prompts.append(messages)
        self.contexts.append(context_tokens)
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text = reply(messages[-1].content) if callable(reply) else reply
        for piece in re.findall(r"\S+\s*", text):
            yield piece


class HeldChat:
    """The stub chat model, held once its reply holds `until`: a turn stays
    where the test wants it, in the middle of its answer."""

    def __init__(self, until: str) -> None:
        self._model = StubChatModel()
        self._until = until
        self.gate = asyncio.Event()

    @property
    def model_id(self) -> str:
        return self._model.model_id

    @property
    def remote_provider(self) -> str | None:
        return self._model.remote_provider

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        written = ""
        async for piece in self._model.stream(messages, context_tokens=context_tokens):
            yield piece
            written += piece
            if written.endswith(self._until):
                # Bounded, so that a test that fails never leaves a turn waiting.
                await asyncio.wait_for(self.gate.wait(), 30)


def find_handle(prompt: str, words: str) -> int:
    """The handle a prompt gives the passage that holds `words`."""
    return next(handle for handle, line in find_handle_lines(prompt) if words in line)


def cite(prompt: str, under: str, quote: str | None = None) -> str:
    """A marker under the handle of the passage that holds `under`."""
    handle = find_handle(prompt, under)
    return f"[E{handle}]" if quote is None else f'[E{handle}: "{quote}"]'


async def ask(rig: ChatRig, perimeter: Perimeter, question: str, turn_id: str = TURN_1) -> str:
    """Ask in a new conversation, wait for the end of the turn: the
    conversation's id."""
    conversation_id = (await rig.service.create(perimeter, None)).conversation.id
    await ask_again(rig, conversation_id, question, turn_id)
    return conversation_id


async def ask_again(rig: ChatRig, conversation_id: str, question: str, turn_id: str) -> ChatTurn:
    await rig.service.ask(conversation_id, turn_id, question)
    await rig.runner.settle(turn_id)
    return await rig.turns.find(turn_id)


async def read_wire(rig: ChatRig, turn_id: str = TURN_1) -> str:
    """Everything a client is sent of a turn: its event stream, then the
    turn as its conversation returns it."""
    stream = "".join(encode_record(record) for record in await read_events(rig, turn_id))
    stored = await rig.turns.find(turn_id)
    return stream + TurnResponse.from_turn(stored).model_dump_json(by_alias=True)


async def read_element_text(analysis_id: str, ref: str) -> str:
    """The text of an element as the analysis stores it."""
    job = await SqliteAnalysisRepository().find_by_id(analysis_id)
    index = build_index(json.loads(job.document_json), DoclingTreeReader())
    return resolve(index, ref).text
