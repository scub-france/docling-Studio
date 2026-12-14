"""One round of answering (#462): the model writes, the server checks.

The model's reply is read as it streams. Its first line is the verdict,
whether the excerpts answer, and never reaches the reader. The rest goes out
piece by piece, each citation marker replaced by a numbered mark and followed
by its citation, whose quote was looked for in the document first.

A reply that says the excerpts do not answer is dropped while more sections
can still be opened: the reader sees the next ones being read, not a "no"
that the turn is about to take back.

The model is bounded on every side: its reply is no longer read past
`ANSWER_MAX_CHARS`, an answer keeps `MAX_CITATIONS` citations, and its stream
is closed as soon as the round has what it needs, or the reader has left.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from domain.anchors import normalise_quote
from domain.ask import ANSWER_MAX_CHARS, MAX_CITATIONS, CitationEvent, DeltaEvent
from domain.ask_citations import (
    LocatedQuote,
    build_citation,
    find_marks,
    locate_cited,
    open_passage,
    quotes_itself,
)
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
from services.ask_prompt import (
    OUTLINE_MAX_ENTRIES,
    AnswerPrompt,
    RoundKind,
    assign_handles,
    build_answer_messages,
    build_outline,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.ask import AskCitation, AskEvent, AskHistoryEntry, AskMark, ChatMessage
    from domain.ask_sections import AskSection, SectionReading
    from domain.navigation import ResolvedElement
    from domain.ports import ChatModel, PageTextReader
    from domain.quote_marks import Glyph
    from services.ask_document import AskDocument
    from services.ask_prompt import CitableElement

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
    readings: list[SectionReading] = field(default_factory=list)
    next_handle: int = 1
    # The sections the model asked to open next, after a round that did not answer.
    wanted: list[str] = field(default_factory=list)
    # (element ref, quote) -> the mark it already has.
    numbers: dict[tuple[str, str], int] = field(default_factory=dict)
    # The characters of each page looked at, read once for the turn.
    glyphs: dict[int, list[Glyph]] = field(default_factory=dict)


@dataclass(frozen=True)
class AnswerRound:
    """One round to answer: the question, asked of the sections just read.
    `kind` says whether sections are left to open after it."""

    document: AskDocument
    question: str
    history: list[AskHistoryEntry]
    readings: list[SectionReading]
    kind: RoundKind


@dataclass
class _RoundState:
    """What one round reads the model's reply with: the handles it may cite,
    the verdict and the markers as they come, and what it says aside."""

    document: AskDocument
    handles: dict[int, CitableElement]
    answer: TurnAnswer
    gate: VerdictGate = field(default_factory=VerdictGate)
    parser: MarkerParser = field(default_factory=MarkerParser)
    # What follows a "not found" while sections are left: where the model
    # would look next.
    aside: str = ""


class AnswerWriter:
    def __init__(
        self,
        *,
        chat: ChatModel,
        page_text: PageTextReader | None,
        context_tokens: int | None = None,
    ) -> None:
        self._chat = chat
        self._page_text = page_text
        self._context_tokens = context_tokens

    async def write(self, request: AnswerRound, answer: TurnAnswer) -> AsyncIterator[AskEvent]:
        """Ask the model about the sections just read. `answer.found` says
        afterwards whether it answered; after the last round, a "not found"
        is the answer of the turn."""
        excerpts, handles = assign_handles(request.readings, first=answer.next_handle)
        answer.next_handle += len(handles)
        answer.readings.extend(request.readings)
        state = _RoundState(document=request.document, handles=handles, answer=answer)
        prompt = AnswerPrompt(
            question=request.question,
            outline=build_outline(request.document.outline.sections),
            excerpts=excerpts,
            kind=request.kind,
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
        if not answer.found and kind is RoundKind.MORE_TO_READ:
            answer.wanted = self._read_wanted(state.document, state.aside + held)
            return
        tail = [*state.parser.feed(held), *state.parser.close()]
        async for event in self._send(state, tail):
            yield event
        if not answer.found and not answer.text.strip():
            answer.text = NOT_FOUND_SENTENCE
            yield DeltaEvent(NOT_FOUND_SENTENCE)

    @staticmethod
    def _read_wanted(document: AskDocument, reply: str) -> list[str]:
        """The refs of the sections a "not found" reply asks to open next."""
        sections = document.outline.sections[:OUTLINE_MAX_ENTRIES]
        return [sections[n - 1].ref for n in read_wanted(reply, sections=len(sections))]

    async def _send(
        self, state: _RoundState, pieces: list[str | Marker]
    ) -> AsyncIterator[AskEvent]:
        answer = state.answer
        for piece in pieces:
            if isinstance(piece, str):
                answer.text += piece
                yield DeltaEvent(piece)
                continue
            cited = state.handles.get(piece.handle)
            # A handle the model made up names nothing; and a reply that says
            # the excerpts do not answer has nothing to cite.
            if cited is None or state.gate.found is False:
                continue
            key = (cited.element.ref, normalise_quote(piece.quote))
            number = answer.numbers.get(key)
            citation = None
            if number is None:
                citation = await self._cite_new(state, cited, piece.quote)
                if citation is None:
                    continue
                number = citation.n
                answer.numbers[key] = number
                answer.citations.append(citation)
            mark = format_mark(number)
            answer.text += mark
            yield DeltaEvent(mark)
            if citation is not None:
                yield CitationEvent(citation)

    async def _cite_new(
        self, state: _RoundState, cited: CitableElement, quote: str
    ) -> AskCitation | None:
        """The next citation, or None when there is to be none."""
        answer = state.answer
        # An answer is a few sentences: past the cap a marker is a model that
        # cites without end, and leaves no mark.
        if len(answer.citations) >= MAX_CITATIONS:
            return None
        citation = await self._cite(state, len(answer.citations) + 1, cited, quote)
        # Words the document does not hold and the answer does: the model
        # quoted itself. Nothing is cited.
        if not citation.verified and quotes_itself(answer.text, citation.quote):
            return None
        return citation

    async def _cite(
        self, state: _RoundState, number: int, cited: CitableElement, quote: str
    ) -> AskCitation:
        # A handle given without words cites the passage itself: its opening
        # words stand for it, and they are in it by construction.
        quote = quote.strip() or open_passage(cited.element.text)
        own = cited.reading.section
        others = [r.section for r in state.answer.readings if r.section is not own]
        # Looking for the words in the document, then on the page, is CPU
        # work and pdfium: one trip off the event loop for both.
        located = await asyncio.to_thread(self._locate, state, cited.element, quote, [own, *others])
        return build_citation(n=number, quote=quote.strip(), located=located)

    def _locate(
        self,
        state: _RoundState,
        cited: ResolvedElement,
        quote: str,
        sections: list[AskSection],
    ) -> LocatedQuote:
        """Where the document holds the quote, and its lines on the page: in
        the section it was read in, the first of `sections`, else in another
        one read. Blocking: run in a thread."""
        document = state.document
        element, elsewhere, verified = locate_cited(document.index, cited, quote, sections)
        marks = self._find_marks(document, element, quote, state.answer) if verified else ()
        return LocatedQuote(
            element=element, section=elsewhere or sections[0], verified=verified, marks=marks
        )

    def _find_marks(
        self, document: AskDocument, element: ResolvedElement, quote: str, answer: TurnAnswer
    ) -> tuple[AskMark, ...]:
        """Best effort: a page that cannot be read leaves the citation shown
        by its block."""
        reader, path = self._page_text, document.storage_path
        if reader is None or not path:
            return ()

        def read_glyphs(page: int) -> list[Glyph]:
            if page not in answer.glyphs:
                try:
                    answer.glyphs[page] = reader.read_glyphs(path, page=page)
                except Exception:
                    logger.warning("No text layer for page %s of %s", page, path)
                    answer.glyphs[page] = []
            return answer.glyphs[page]

        return find_marks(document.index, element, quote, read_glyphs)


def _names_next_sections(aside: str) -> bool:
    """Whether a "not found" has said enough: once the line naming the
    sections has ended, or it runs too long."""
    named = aside.partition(READ_WORD)[2]
    return len(aside) >= WANTED_MAX_CHARS or "\n" in named.lstrip("\n")
