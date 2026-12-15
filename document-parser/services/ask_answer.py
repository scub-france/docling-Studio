"""One round of answering (#462): the model writes, the server checks.

The model's reply is read as it streams. Its first line is the verdict,
whether the excerpts answer, and never reaches the reader. The rest goes out
piece by piece, each citation marker replaced by a numbered mark and followed
by its citation, whose quote was looked for in the document first.

A reply that says the excerpts do not answer is dropped while more sections
can still be opened: the reader sees the next ones being read, not a "no"
that the turn is about to take back.

The model is bounded on every side: its reply is no longer read past
`ANSWER_MAX_CHARS`, an answer keeps as many citations as its use case allows
(`CitationRules`), and its stream is closed as soon as the round has what it
needs, or the reader has left.

The writer is part of the reading core (#484): it knows the sections a round
opened, each with its document, and nothing of who asks. The rules and the
outline of a round are given to it, written by the use case's brief.
"""

from __future__ import annotations

import logging
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from domain.anchors import normalise_quote
from domain.ask import ANSWER_MAX_CHARS
from domain.ask_events import CitationEvent, DeltaEvent
from domain.ask_markers import (
    READ_WORD,
    WANTED_MAX_CHARS,
    Marker,
    MarkerParser,
    VerdictGate,
    format_mark,
    read_wanted,
    strip_mark_characters,
)
from domain.untrusted import neutralise
from services.ask_prompt import AnswerPrompt, RoundKind, assign_handles, build_answer_messages

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from domain.ask import AskCitation, AskHistoryEntry, ChatMessage
    from domain.ask_events import AskEvent
    from domain.ports import ChatModel
    from domain.quote_marks import Glyph
    from services.ask_cite import CitationBuilder
    from services.ask_prompt import CitableElement, OpenedSection

logger = logging.getLogger(__name__)

# Said for a model that gave its verdict and no sentence with it.
NOT_FOUND_SENTENCE = "The sections read do not answer this question."


@dataclass
class TurnAnswer:
    """What the rounds of one turn build up: the answer as sent, its
    citations, and the next free handle."""

    found: bool = False
    text: str = ""
    citations: list[AskCitation] = field(default_factory=list)
    readings: list[OpenedSection] = field(default_factory=list)
    next_handle: int = 1
    # Where the model asked to read next, after a round that did not answer:
    # positions in the pool of the turn.
    wanted: list[int] = field(default_factory=list)
    # (analysis, element ref, quote) -> the mark it already has.
    numbers: dict[tuple[str, str, str], int] = field(default_factory=dict)
    # The characters of each page looked at, by stored file and page number,
    # read once for the turn.
    glyphs: dict[tuple[str, int], list[Glyph]] = field(default_factory=dict)
    # Markers whose handle named no element read: they cite nothing.
    dropped_markers: int = 0
    # The verdict of the reply being read: None until its head tells.
    verdict: bool | None = None


@dataclass(frozen=True)
class Outline:
    """What a round shows of what can be read, besides the excerpts.

    `numbered` says what the model names when it writes `READ S4`: the
    position in the pool of the line numbered 4, or None when that line is
    shown and is not open to this question."""

    text: str
    numbered: tuple[int | None, ...]


@dataclass(frozen=True)
class AnswerRound:
    """One round to answer: the question, asked of the sections just read.
    `kind` says whether sections are left to open after it; `rules` and
    `outline` are what the use case says around the excerpts."""

    question: str
    history: list[AskHistoryEntry]
    readings: list[OpenedSection]
    kind: RoundKind
    rules: str
    outline: Outline


@dataclass
class _RoundState:
    """What one round reads the model's reply with: the handles it may cite,
    the verdict and the markers as they come, and what it says aside."""

    handles: dict[int, CitableElement]
    outline: Outline
    answer: TurnAnswer
    parser: MarkerParser
    gate: VerdictGate = field(default_factory=VerdictGate)
    # What follows a "not found" while sections are left: where the model
    # would look next.
    aside: str = ""


class AnswerWriter:
    def __init__(
        self,
        *,
        chat: ChatModel,
        citations: CitationBuilder,
        context_tokens: int | None = None,
        drop_unclosed_markers: bool = False,
        excerpt_text: Callable[[str], str] = neutralise,
    ) -> None:
        self._chat = chat
        self._context_tokens = context_tokens
        self._citations = citations
        # A marker the reply ends inside is dropped, not shown (Chat).
        self._drop_unclosed = drop_unclosed_markers
        # What makes the text of an element safe to show the model.
        self._excerpt_text = excerpt_text

    async def write(self, request: AnswerRound, answer: TurnAnswer) -> AsyncIterator[AskEvent]:
        """Ask the model about the sections just read. `answer.found` says
        afterwards whether it answered; after the last round, a "not found"
        is the answer of the turn."""
        answer.verdict = None
        excerpts, handles = assign_handles(
            request.readings, first=answer.next_handle, text_of=self._excerpt_text
        )
        answer.next_handle += len(handles)
        answer.readings.extend(request.readings)
        state = _RoundState(
            handles=handles,
            outline=request.outline,
            answer=answer,
            parser=MarkerParser(drop_unclosed=self._drop_unclosed),
        )
        prompt = AnswerPrompt(
            question=request.question,
            rules=request.rules,
            outline=request.outline.text,
            excerpts=excerpts,
        )
        messages = build_answer_messages(prompt, request.history)
        async with aclosing(self._read_reply(messages, state, request.kind)) as events:
            async for event in events:
                yield event
        async with aclosing(self._close_round(state, request.kind)) as events:
            async for event in events:
                yield event

    async def _read_reply(
        self, messages: list[ChatMessage], state: _RoundState, kind: RoundKind
    ) -> AsyncIterator[AskEvent]:
        """The reply as it streams. Closed on the way out, whatever the way:
        the model stops writing when the round has its verdict, when the
        reply runs too long, and when the reader has gone."""
        received = 0
        async with aclosing(
            self._chat.stream(messages, context_tokens=self._context_tokens)
        ) as stream:
            async for piece in stream:
                # A mark is the server's: the model cannot write one.
                piece = strip_mark_characters(piece)
                received += len(piece)
                text = state.gate.feed(piece)
                state.answer.verdict = state.gate.found
                if state.gate.found is False and kind is RoundKind.MORE_TO_READ:
                    state.aside += text
                    if _names_next_sections(state.aside):
                        break
                    continue
                async for event in self._send(state, state.parser.feed(text)):
                    yield event
                if received > ANSWER_MAX_CHARS:
                    logger.warning(
                        "The reply of %s passed %d characters and was cut there",
                        self._chat.model_id,
                        ANSWER_MAX_CHARS,
                    )
                    break

    async def _close_round(self, state: _RoundState, kind: RoundKind) -> AsyncIterator[AskEvent]:
        """A reply that ended before its verdict could be told is decided now."""
        answer = state.answer
        held = state.gate.close()
        answer.found = bool(state.gate.found)
        answer.verdict = answer.found
        if not answer.found and kind is RoundKind.MORE_TO_READ:
            answer.wanted = _read_wanted(state.outline, state.aside + held)
            return
        tail = [*state.parser.feed(held), *state.parser.close()]
        answer.dropped_markers += state.parser.unclosed
        async for event in self._send(state, tail):
            yield event
        if not answer.found and not answer.text.strip():
            answer.text = NOT_FOUND_SENTENCE
            yield DeltaEvent(NOT_FOUND_SENTENCE)

    async def _send(
        self, state: _RoundState, pieces: list[str | Marker]
    ) -> AsyncIterator[AskEvent]:
        answer = state.answer
        for piece in pieces:
            if isinstance(piece, str):
                answer.text += piece
                yield DeltaEvent(piece)
                continue
            # A reply that says the excerpts do not answer has nothing to cite.
            if state.gate.found is False:
                continue
            cited = state.handles.get(piece.handle)
            if cited is None:
                # A handle the model made up names nothing.
                answer.dropped_markers += 1
                continue
            key = (cited.document.analysis_id, cited.element.ref, normalise_quote(piece.quote))
            number = answer.numbers.get(key)
            new = None
            if number is None:
                new = await self._citations.cite(answer, cited, piece.quote)
                if new is None:
                    continue
                number = new.citation.n
                answer.numbers[key] = number
                answer.citations.append(new.citation)
            mark = format_mark(number)
            answer.text += mark
            yield DeltaEvent(mark)
            if new is not None:
                yield CitationEvent(new.citation, cited.document.analysis_id, new.passage)


def _read_wanted(outline: Outline, reply: str) -> list[int]:
    """The pool positions of the sections a "not found" reply asks to open
    next, by their number in the outline it was shown."""
    numbers = read_wanted(reply, sections=len(outline.numbered))
    named = (outline.numbered[number - 1] for number in numbers)
    return [position for position in named if position is not None]


def _names_next_sections(aside: str) -> bool:
    """Whether a "not found" has said enough: once the line naming the
    sections has ended, or it runs too long."""
    named = aside.partition(READ_WORD)[2]
    return len(aside) >= WANTED_MAX_CHARS or "\n" in named.lstrip("\n")
