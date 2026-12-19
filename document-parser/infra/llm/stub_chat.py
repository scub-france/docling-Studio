"""A deterministic chat model for tests (#462): `ASK_CHAT_MODEL=stub`.

Lets the whole of Ask run, stream and be asserted on without a model host:
the end-to-end suites start the backend with it. It answers by quoting the
first sentence of the first excerpt it is given, with a correct marker, and
says the excerpts do not answer when the question holds the word "nowhere",
which is how a test drives the next round and the "not found" ending.

Never a model for readers: it understands nothing.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from domain.ask_markers import (
    QUESTION_LABEL,
    VERDICT_FOUND,
    VERDICT_NOT_FOUND,
    find_handle_lines,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage

STUB_MODEL_ID = "stub"
NOT_FOUND_SENTENCE = "The sections read do not answer this question."
_NOT_FOUND_WORD = re.compile(r"\bnowhere\b", re.IGNORECASE)
_SENTENCE = re.compile(r"^(.+?[.!?])(?:\s|$)")
_MAX_QUOTE_CHARS = 200


class StubChatModel:
    """Scripted implementation of the `ChatModel` port."""

    @property
    def model_id(self) -> str:
        return STUB_MODEL_ID

    @property
    def remote_provider(self) -> str | None:
        return None

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        prompt = messages[-1].content if messages else ""
        # Word by word, as a model streams: the readers of the stream are
        # exercised on pieces, not on one block.
        for piece in re.findall(r"\S+\s*", _reply(prompt)):
            yield piece


def _reply(prompt: str) -> str:
    question = prompt.rsplit(QUESTION_LABEL, 1)[-1].strip()
    elements = find_handle_lines(prompt)
    if not elements:
        # No excerpt: asked to make a follow-up stand alone. It already does.
        return question
    if _NOT_FOUND_WORD.search(question):
        return f"{VERDICT_NOT_FOUND}\n{NOT_FOUND_SENTENCE}"
    handle, line = elements[0]
    sentence = _read_first_sentence(line)
    return f'{VERDICT_FOUND}\n{sentence} [E{handle}: "{sentence}"]'


def _read_first_sentence(line: str) -> str:
    match = _SENTENCE.match(line)
    sentence = match.group(1) if match else line
    if len(sentence) > _MAX_QUOTE_CHARS:
        sentence = sentence[:_MAX_QUOTE_CHARS].rsplit(" ", 1)[0]
    return sentence.strip()
