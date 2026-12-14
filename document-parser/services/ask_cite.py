"""Citing what the model quotes (#462): looked for in the document, then
placed on the page.

A marker names an element by its handle and gives the words relied on. The
words are looked for in the document of that handle and in no other: first
in the element, then in the section it was read in, then in the other
sections the turn has read of the same document. A turn that reads several
documents (#484) never finds a quote of one in another, whatever the words.

How the words are looked for is a rule given to the builder: `EvidenceLocator`.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from domain.ask_citations import LocatedQuote, build_citation, find_marks, open_passage

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from domain.ask import AskCitation, AskMark
    from domain.ask_sections import AskSection
    from domain.navigation import ResolvedElement
    from domain.parse_index import DocumentIndex
    from domain.ports import PageTextReader
    from domain.quote_marks import Glyph
    from services.ask_answer import TurnAnswer
    from services.ask_document import AskDocument
    from services.ask_prompt import CitableElement

logger = logging.getLogger(__name__)

# Where a document holds a quote: the element, the section it was found in
# when that is not the first of the sections given, and whether it was found
# at all. `domain.ask_citations.locate_cited` is one.
type EvidenceLocator = Callable[
    [DocumentIndex, ResolvedElement, str, Sequence[AskSection]],
    tuple[ResolvedElement, AskSection | None, bool],
]


class CitationBuilder:
    def __init__(self, *, page_text: PageTextReader | None, locate: EvidenceLocator) -> None:
        self._page_text = page_text
        self._locate_quote = locate

    async def cite(self, answer: TurnAnswer, cited: CitableElement, quote: str) -> AskCitation:
        """The next citation of `answer`: `quote`, as the model gave it under
        the handle of `cited`."""
        # A handle given without words cites the passage itself: its opening
        # words stand for it, and they are in it by construction.
        quote = quote.strip() or open_passage(cited.element.text)
        own = cited.reading.section
        others = [
            opened.reading.section
            for opened in answer.readings
            if opened.document is cited.document and opened.reading.section is not own
        ]
        # Looking for the words in the document, then on the page, is CPU
        # work and pdfium: one trip off the event loop for both.
        located = await asyncio.to_thread(self._locate, answer, cited, quote, [own, *others])
        return build_citation(n=len(answer.citations) + 1, quote=quote.strip(), located=located)

    def _locate(
        self, answer: TurnAnswer, cited: CitableElement, quote: str, sections: list[AskSection]
    ) -> LocatedQuote:
        """Where the document holds the quote, and its lines on the page: in
        the section it was read in, the first of `sections`, else in another
        one read. Blocking: run in a thread."""
        document = cited.document
        element, elsewhere, verified = self._locate_quote(
            document.index, cited.element, quote, sections
        )
        marks = self._find_marks(document, element, quote, answer) if verified else ()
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
            if (path, page) not in answer.glyphs:
                try:
                    answer.glyphs[path, page] = reader.read_glyphs(path, page=page)
                except Exception:
                    logger.warning("No text layer for page %s of %s", page, path)
                    answer.glyphs[path, page] = []
            return answer.glyphs[path, page]

        return find_marks(document.index, element, quote, read_glyphs)
