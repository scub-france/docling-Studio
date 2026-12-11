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
    assign_handles,
    build_answer_messages,
    build_outline,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.ask import AskCitation, AskEvent, AskHistoryEntry, AskMark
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

    async def write(
        self,
        document: AskDocument,
        question: str,
        readings: list[SectionReading],
        history: list[AskHistoryEntry],
        answer: TurnAnswer,
        *,
        last: bool,
    ) -> AsyncIterator[AskEvent]:
        """Ask the model about the sections just read. `answer.found` says
        afterwards whether it answered; `last` means no section is left to
        open, so a "not found" is the answer of the turn."""
        excerpts, handles = assign_handles(readings, first=answer.next_handle)
        answer.next_handle += len(handles)
        answer.readings.extend(readings)
        gate, parser = VerdictGate(), MarkerParser()
        messages = build_answer_messages(
            question,
            build_outline(document.outline.sections),
            excerpts,
            history,
            more_to_read=not last,
        )
        received = 0
        # What follows a "not found" while sections are left: where the model
        # would look next.
        aside = ""
        # Closed on the way out, whatever the way: the model stops writing
        # when the round has its verdict, when the reply runs too long, and
        # when the reader has gone.
        async with aclosing(
            self._chat.stream(messages, context_tokens=self._context_tokens)
        ) as stream:
            async for piece in stream:
                # A mark is the server's: the model cannot write one.
                piece = strip_mark_characters(piece)
                received += len(piece)
                text = gate.feed(piece)
                if gate.found is False and not last:
                    aside += text
                    # Enough once the line naming the sections has ended.
                    named = aside.partition(READ_WORD)[2]
                    if len(aside) >= WANTED_MAX_CHARS or "\n" in named.lstrip("\n"):
                        break
                    continue
                async for event in self._send(document, parser.feed(text), handles, gate, answer):
                    yield event
                if received > ANSWER_MAX_CHARS:
                    logger.warning(
                        "The reply of %s passed %d characters and was cut there",
                        self._chat.model_id,
                        ANSWER_MAX_CHARS,
                    )
                    break
        # A reply that ended before its verdict could be told is decided now.
        held = gate.close()
        answer.found = bool(gate.found)
        if not answer.found and not last:
            answer.wanted = self._read_wanted(document, aside + held)
            return
        tail = [*parser.feed(held), *parser.close()]
        async for event in self._send(document, tail, handles, gate, answer):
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
        self,
        document: AskDocument,
        pieces: list[str | Marker],
        handles: dict[int, CitableElement],
        gate: VerdictGate,
        answer: TurnAnswer,
    ) -> AsyncIterator[AskEvent]:
        for piece in pieces:
            if isinstance(piece, str):
                answer.text += piece
                yield DeltaEvent(piece)
                continue
            cited = handles.get(piece.handle)
            # A handle the model made up names nothing; and a reply that says
            # the excerpts do not answer has nothing to cite.
            if cited is None or gate.found is False:
                continue
            key = (cited.element.ref, normalise_quote(piece.quote))
            number = answer.numbers.get(key)
            citation = None
            if number is None:
                # An answer is a few sentences: past the cap a marker is a
                # model that cites without end, and leaves no mark.
                if len(answer.citations) >= MAX_CITATIONS:
                    continue
                number = len(answer.citations) + 1
                citation = await self._cite(document, number, cited, piece.quote, answer)
                # Words the document does not hold and the answer does: the
                # model quoted itself. Nothing is cited.
                if not citation.verified and quotes_itself(answer.text, citation.quote):
                    continue
                answer.numbers[key] = number
                answer.citations.append(citation)
            mark = format_mark(number)
            answer.text += mark
            yield DeltaEvent(mark)
            if citation is not None:
                yield CitationEvent(citation)

    async def _cite(
        self,
        document: AskDocument,
        number: int,
        cited: CitableElement,
        quote: str,
        answer: TurnAnswer,
    ) -> AskCitation:
        # A handle given without words cites the passage itself: its opening
        # words stand for it, and they are in it by construction.
        quote = quote.strip() or open_passage(cited.element.text)
        own = cited.reading.section
        others = [r.section for r in answer.readings if r.section is not own]
        # Looking for the words in the document, then on the page, is CPU
        # work and pdfium: one trip off the event loop for both.
        element, elsewhere, verified, marks = await asyncio.to_thread(
            self._locate, document, cited.element, quote, [own, *others], answer
        )
        return build_citation(
            n=number,
            element=element,
            section=elsewhere or own,
            quote=quote.strip(),
            verified=verified,
            marks=marks,
        )

    def _locate(
        self,
        document: AskDocument,
        cited: ResolvedElement,
        quote: str,
        sections: list[AskSection],
        answer: TurnAnswer,
    ) -> tuple[ResolvedElement, AskSection | None, bool, tuple[AskMark, ...]]:
        """Where the document holds the quote, and its lines on the page.
        Blocking: run in a thread."""
        element, elsewhere, verified = locate_cited(document.index, cited, quote, sections)
        marks = self._find_marks(document, element, quote, answer) if verified else ()
        return element, elsewhere, verified, marks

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
