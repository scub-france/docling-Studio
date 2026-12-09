"""One round of answering (#462): the model writes, the server checks.

The model's reply is read as it streams. Its first line is the verdict,
whether the excerpts answer, and never reaches the reader. The rest goes out
piece by piece, each citation marker replaced by a numbered mark and followed
by its citation, whose quote was looked for in the document first.

A reply that says the excerpts do not answer is dropped while more sections
can still be opened: the reader sees the next ones being read, not a "no"
that the turn is about to take back.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from domain.anchors import normalise_quote
from domain.ask import CitationEvent, DeltaEvent
from domain.ask_citations import build_citation, find_marks, locate_cited, open_passage
from domain.ask_markers import Marker, MarkerParser, VerdictGate
from services.ask_prompt import assign_handles, build_answer_messages

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.ask import AskCitation, AskEvent, AskMark, AskMessage
    from domain.ask_sections import SectionReading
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
    # (element ref, quote) -> the mark it already has.
    numbers: dict[tuple[str, str], int] = field(default_factory=dict)
    # The characters of each page looked at, read once for the turn.
    glyphs: dict[int, list[Glyph]] = field(default_factory=dict)


class AnswerWriter:
    def __init__(self, *, chat: ChatModel, page_text: PageTextReader | None) -> None:
        self._chat = chat
        self._page_text = page_text

    async def write(
        self,
        document: AskDocument,
        question: str,
        readings: list[SectionReading],
        history: list[AskMessage],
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
        stream = self._chat.stream(build_answer_messages(question, excerpts, history))
        try:
            async for piece in stream:
                text = gate.feed(piece)
                if gate.found is False and not last:
                    break
                async for event in self._send(document, parser.feed(text), handles, gate, answer):
                    yield event
        finally:
            close = getattr(stream, "aclose", None)
            if close is not None:
                await close()
        # A reply that ended before its verdict could be told is decided now.
        held = gate.close()
        answer.found = bool(gate.found)
        if not answer.found and not last:
            return
        tail = [*parser.feed(held), *parser.close()]
        async for event in self._send(document, tail, handles, gate, answer):
            yield event
        if not answer.found and not answer.text.strip():
            answer.text = NOT_FOUND_SENTENCE
            yield DeltaEvent(NOT_FOUND_SENTENCE)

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
                number = len(answer.citations) + 1
                answer.numbers[key] = number
                citation = await self._cite(document, number, cited, piece.quote, answer)
                answer.citations.append(citation)
            mark = f"[{number}]"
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
        element, elsewhere, verified = locate_cited(
            document.index, cited.element, quote, [own, *others]
        )
        marks = await self._find_marks(document, element, quote, answer) if verified else ()
        return build_citation(
            n=number,
            element=element,
            section=elsewhere or own,
            quote=quote.strip(),
            verified=verified,
            marks=marks,
        )

    async def _find_marks(
        self, document: AskDocument, element: ResolvedElement, quote: str, answer: TurnAnswer
    ) -> tuple[AskMark, ...]:
        """Best effort, off the event loop (pdfium blocks): a page that cannot
        be read leaves the citation shown by its block."""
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

        return await asyncio.to_thread(find_marks, document.index, element, quote, read_glyphs)
