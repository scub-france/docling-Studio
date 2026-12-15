"""A deterministic chat model for tests (#462, #489): `ASK_CHAT_MODEL=stub`.

Lets the whole of Ask and of Chat run, stream and be asserted on without a
model host: the end-to-end suites start the backend with it. It answers by
quoting the first sentence of the first excerpt it is given, with a correct
marker. Given excerpts of several documents (Chat), it writes one sentence
for each: the first quoted word for word, the others pointed at by their
handle alone, the two ways a model cites.

A word of the question drives the rest, which is how a test gets what a
real model does from time to time:

    nowhere    the excerpts do not answer: the next round, then "not found".
               With a section named too ("nowhere, try S2"), it asks for
               that section while it may: `READ S2`
    bare       every marker is a handle without words
    misquote   every marker gives words no passage holds
    doubtful   an answer to doubt three ways: its first marker gives words
               no passage holds, a second sentence states a figure the
               passage does not hold, a third cites nothing
    unplugged  the model fails after its first sentence
    slowly     each piece of an answer waits `SLOW_PIECE_SECONDS` first: a
               turn that lasts long enough to be stopped by hand

Never a model for readers: it understands nothing.
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING

from domain.ask import ChatModelError
from domain.ask_markers import (
    QUESTION_LABEL,
    READ_WORD,
    VERDICT_FOUND,
    VERDICT_NOT_FOUND,
    format_section_number,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage

STUB_MODEL_ID = "stub"
NOT_FOUND_SENTENCE = "The sections read do not answer this question."
# What "misquote" gives as the words relied on.
MISQUOTED = "These words are in none of the passages."
UNPLUGGED = "The model stub stopped answering."
# What "doubtful" adds after the first sentence: a figure of its own under
# the same handle, then a sentence of its own.
MISCOUNTED = "It says so 30 times."
UNSOURCED = "Nothing else is said."
_NOT_FOUND_WORD = re.compile(r"\bnowhere\b", re.IGNORECASE)
_BARE_WORD = re.compile(r"\bbare\b", re.IGNORECASE)
_MISQUOTE_WORD = re.compile(r"\bmisquote\b", re.IGNORECASE)
_UNPLUGGED_WORD = re.compile(r"\bunplugged\b", re.IGNORECASE)
_DOUBTFUL_WORD = re.compile(r"\bdoubtful\b", re.IGNORECASE)
_SLOW_WORD = re.compile(r"\bslowly\b", re.IGNORECASE)
# How long "slowly" waits before each piece of an answer.
SLOW_PIECE_SECONDS = 0.5
_SECTION_NAMED = re.compile(r"\bS(\d{1,3})\b")
_SENTENCE = re.compile(r"^(.+?[.!?])(?:\s|$)")
# An element under its handle, or the line that says which document an
# excerpt of Chat is from (`services/chat_prompt.py`). Ask's excerpts name none.
_EXCERPT_LINE = re.compile(r"^(?:\[E(\d+)\] (.*)|Document (D\d+)\b.*)$", re.MULTILINE)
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
        rules = messages[0].content if messages else ""
        prompt = messages[-1].content if messages else ""
        question = prompt.rsplit(QUESTION_LABEL, 1)[-1].strip()
        # Word by word, as a model streams: the readers of the stream are
        # exercised on pieces, not on one block.
        slow = bool(_SLOW_WORD.search(question)) and bool(_find_cited(prompt))
        for piece in re.findall(r"\S+\s*", _reply(rules, prompt, question)):
            if slow:
                await asyncio.sleep(SLOW_PIECE_SECONDS)
            yield piece
        if _UNPLUGGED_WORD.search(question) and _find_cited(prompt):
            raise ChatModelError(UNPLUGGED)


def _reply(rules: str, prompt: str, question: str) -> str:
    cited = _find_cited(prompt)
    if not cited:
        # No excerpt: asked to make a follow-up stand alone. It already does.
        return question
    if _NOT_FOUND_WORD.search(question):
        return f"{VERDICT_NOT_FOUND}\n{_look_elsewhere(rules, question)}"
    if _DOUBTFUL_WORD.search(question):
        handle, sentence = cited[0]
        return (
            f'{VERDICT_FOUND}\n{sentence} [E{handle}: "{MISQUOTED}"] '
            f"{MISCOUNTED} [E{handle}] {UNSOURCED}"
        )
    if _UNPLUGGED_WORD.search(question):
        cited = cited[:1]
    sentences = [
        f"{sentence} {_mark(handle, sentence, question, first=position == 0)}"
        for position, (handle, sentence) in enumerate(cited)
    ]
    return f"{VERDICT_FOUND}\n{' '.join(sentences)}"


def _find_cited(prompt: str) -> list[tuple[int, str]]:
    """The `(handle, first sentence)` of the first element of each document
    the excerpts are from; of the first element when they name none."""
    cited: dict[str, tuple[int, str]] = {}
    document = ""
    for handle, line, label in _EXCERPT_LINE.findall(prompt):
        if label:
            document = label
        elif document not in cited:
            cited[document] = (int(handle), _read_first_sentence(line.strip()))
    return list(cited.values())


def _mark(handle: int, sentence: str, question: str, *, first: bool) -> str:
    if _MISQUOTE_WORD.search(question):
        return f'[E{handle}: "{MISQUOTED}"]'
    if _BARE_WORD.search(question) or not first:
        return f"[E{handle}]"
    return f'[E{handle}: "{sentence}"]'


def _look_elsewhere(rules: str, question: str) -> str:
    """What follows "not found": the section the question names, asked for
    while the rules offer to open one; else the sentence saying so."""
    named = _SECTION_NAMED.search(question)
    if named and READ_WORD in rules:
        return f"{READ_WORD} {format_section_number(int(named.group(1)))}"
    return NOT_FOUND_SENTENCE


def _read_first_sentence(line: str) -> str:
    match = _SENTENCE.match(line)
    sentence = match.group(1) if match else line
    if len(sentence) > _MAX_QUOTE_CHARS:
        sentence = sentence[:_MAX_QUOTE_CHARS].rsplit(" ", 1)[0]
    return sentence.strip()
