"""Citing what a marker points at (#462, #489): looked for in the document,
then placed on the page.

A marker names an element by its handle and may give the words relied on.
The evidence is looked for in the document of that handle and in no other:
in the element, then in the section it was read in, then in the other
sections the turn has read of the same document. A turn that reads several
documents (#484) never finds a quote of one in another, whatever the words.

What the evidence of a marker is, and what its citation shows, is a rule the
use case gives the builder with its `CitationRules`: Ask shows the words the
model quoted, Chat the document's own (`domain.evidence`).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask_citations import LocatedQuote, build_citation, find_marks
from domain.evidence import Pointer

if TYPE_CHECKING:
    from domain.ask import AskCitation, AskMark
    from domain.ask_sections import AskSection
    from domain.evidence import EvidenceLocator, PassageProof, PointedEvidence
    from domain.navigation import ResolvedElement
    from domain.ports import PageTextReader
    from domain.quote_marks import Glyph
    from services.ask_answer import TurnAnswer
    from services.ask_document import AskDocument
    from services.ask_prompt import CitableElement

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CitationRules:
    """How a use case has its markers cited."""

    # What a marker's evidence is in the document of its handle.
    locate: EvidenceLocator
    # Citations kept in one answer; a marker past them leaves no mark.
    max_citations: int


@dataclass(frozen=True)
class Cited:
    """A citation, and how its passage was obtained."""

    citation: AskCitation
    passage: PassageProof


class CitationBuilder:
    def __init__(self, *, page_text: PageTextReader | None, rules: CitationRules) -> None:
        self._page_text = page_text
        self._rules = rules

    async def cite(self, answer: TurnAnswer, cited: CitableElement, quote: str) -> Cited | None:
        """The next citation of `answer`, for a marker that gave `quote`
        under the handle of `cited`; None when there is to be none."""
        # An answer is a few sentences: past the cap a marker is a model that
        # cites without end, and leaves no mark.
        if len(answer.citations) >= self._rules.max_citations:
            return None
        own = cited.reading.section
        others = [
            opened.reading.section
            for opened in answer.readings
            if opened.document is cited.document and opened.reading.section is not own
        ]
        pointer = Pointer(element=cited.element, quote=quote, answer=answer.text)
        # Looking for the words in the document, then on the page, is CPU
        # work and pdfium: one trip off the event loop for both.
        located = await asyncio.to_thread(self._locate, answer, cited, pointer, [own, *others])
        if located is None:
            return None
        evidence, marks = located
        citation = build_citation(
            n=len(answer.citations) + 1,
            quote=evidence.shown,
            located=LocatedQuote(
                element=evidence.element,
                section=evidence.section,
                verified=evidence.anchoring != "mismatch",
                marks=marks,
            ),
        )
        return Cited(citation, evidence.prove(on_page=bool(marks)))

    def _locate(
        self,
        answer: TurnAnswer,
        cited: CitableElement,
        pointer: Pointer,
        sections: list[AskSection],
    ) -> tuple[PointedEvidence, tuple[AskMark, ...]] | None:
        """The evidence of the marker in its document, the section it was
        read in first of `sections`, and the lines of what is shown on the
        page. Blocking: run in a thread."""
        document = cited.document
        evidence = self._rules.locate(document.index, pointer, sections)
        if evidence is None:
            return None
        if not evidence.highlight:
            return evidence, ()
        return evidence, self._find_marks(document, evidence.element, evidence.highlight, answer)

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
