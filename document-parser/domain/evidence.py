"""Pointed evidence (#489): the model points, the server shows the document.

A marker of the answer names an element by its handle and may give a few
words: `[E7: "the words relied on"]`, or `[E7]`. It is a pointer, not a
quotation. What a citation shows is always the document's own characters,
found by the server; the model's string is never put on screen as a quote.

    the model wrote                          the server shows            anchoring
    a handle, words the element holds        the sentences holding them  exact
    a handle, words another passage read     that passage instead        relocated
      of the same document holds
    a handle, no words                       the sentence of the element selected
                                             closest to the one cited
    a handle, words the document does        the same selection; the     mismatch
      not hold                               words are kept aside, and
                                             never shown

`anchoring` says how the passage was obtained, so a reader and the next
links of the proof (`PassageProof`) know what the citation stands on.

How a marker becomes evidence is a rule a use case chooses, an
`EvidenceLocator`: Chat points (`resolve_pointed`); Ask still quotes the
model's words and says whether the document holds them (`locate_as_quoted`).

Pure: string work over one document's index. Nothing here can find a
passage in another document than the one of the handle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from domain.anchors import hash_quote, normalise_quote
from domain.ask_citations import (
    find_held,
    holds,
    locate_cited,
    open_passage,
    quotes_itself,
)
from domain.claims import read_open_claim
from domain.element_reader import list_section_refs
from domain.sentences import UNIT_MAX_CHARS, join_units, split_units

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from domain.ask_sections import AskSection
    from domain.navigation import ResolvedElement
    from domain.parse_index import DocumentIndex
    from domain.sentences import TextUnit

Anchoring = Literal["exact", "relocated", "selected", "mismatch"]

# Sentences a quote may run over and still be shown whole.
MAX_RUN_UNITS = 4
# A word of a sentence, or a number with its separators ("1,200", "3.5").
_WORD = re.compile(r"[^\W_]+(?:[.,]\d+)*")
_MIN_WORD_CHARS = 4
# Words of four letters and more that say nothing of what a sentence is
# about, in English and in French.
_SAY_NOTHING = (
    "about after also avec been cette comme dans does elle each être from have into leur "
    "mais more must nous only pour sont such than that their them then there these they this "
    "tout très vous were what when which will with your"
)
_EMPTY_WORDS = frozenset(_SAY_NOTHING.split())


@dataclass(frozen=True)
class PassageProof:
    """Link 1 of the proof of a citation: how its passage was obtained."""

    anchoring: Anchoring
    # Of the whole text of the cited element, as the turn read it.
    passage_hash: str
    # The words shown were found in the text layer of the page.
    on_page: bool
    # The model's words, when the document does not hold them. Kept for the
    # audit of a turn; never shown as a quote, never sent to a client.
    claimed: str = ""
    # Where, in the text shown, the words the model pointed with stand: the
    # place of the first character, and one past the last. None when it gave
    # no words, or words the document does not hold. Only ever places in the
    # document's own text.
    pointed: tuple[int, int] | None = None


@dataclass(frozen=True)
class Pointer:
    """What a marker says: the element of its handle, the words given with
    it, and the answer as written up to the marker."""

    element: ResolvedElement
    quote: str
    answer: str


@dataclass(frozen=True)
class PointedEvidence:
    """What a citation stands on: the element, the section it was read in,
    and the text shown for it."""

    element: ResolvedElement
    section: AskSection
    shown: str
    # What is looked for in the characters of the page; empty: nothing is.
    highlight: str
    anchoring: Anchoring
    claimed: str = ""

    def prove(self, *, on_page: bool) -> PassageProof:
        return PassageProof(
            anchoring=self.anchoring,
            passage_hash=hash_quote(self.element.text),
            on_page=on_page,
            claimed=self.claimed,
            pointed=self._find_pointed(),
        )

    def _find_pointed(self) -> tuple[int, int] | None:
        """Where the words of the model stand in the text shown, when the
        document holds them: `highlight` is then those words."""
        if self.anchoring not in ("exact", "relocated"):
            return None
        return find_held(self.shown, normalise_quote(self.highlight))


# The evidence of a marker in the document of its handle, or None when the
# marker cites nothing. The sections are those read of that document, the
# one the element was read in first.
type EvidenceLocator = Callable[
    [DocumentIndex, Pointer, Sequence[AskSection]], PointedEvidence | None
]


def resolve_pointed(
    index: DocumentIndex, pointer: Pointer, sections: Sequence[AskSection]
) -> PointedEvidence:
    """The passage a marker points at, in the document's own characters."""
    cited, words = pointer.element, pointer.quote.strip()
    if words:
        element, elsewhere, found = locate_cited(index, cited, words, sections)
        if found:
            moved = elsewhere is not None or not _is_same_passage(index, cited, element)
            return PointedEvidence(
                element=element,
                section=elsewhere or sections[0],
                shown=_show_holding(element, words),
                highlight=words,
                anchoring="relocated" if moved else "exact",
            )
    selected = select_unit(split_units(cited.text, cited.label), read_open_claim(pointer.answer))
    shown = selected.text if selected else open_passage(cited.text)
    return PointedEvidence(
        element=cited,
        section=sections[0],
        shown=shown,
        highlight=shown,
        anchoring="mismatch" if words else "selected",
        claimed=words,
    )


def locate_as_quoted(
    index: DocumentIndex, pointer: Pointer, sections: Sequence[AskSection]
) -> PointedEvidence | None:
    """Ask's rule (#462): the citation shows the words the model gave, and
    says whether the document holds them. A handle without words quotes the
    opening of its passage. Words the document does not hold and the answer
    does are the model quoting itself: they cite nothing."""
    given = pointer.quote.strip()
    quote = given or open_passage(pointer.element.text)
    element, elsewhere, verified = locate_cited(index, pointer.element, quote, sections)
    if not verified and quotes_itself(pointer.answer, quote):
        return None
    moved = elsewhere is not None or not _is_same_passage(index, pointer.element, element)
    return PointedEvidence(
        element=element,
        section=elsewhere or sections[0],
        shown=quote.strip(),
        highlight=quote if verified else "",
        anchoring=_name_quoted(given, verified=verified, moved=moved),
    )


def _name_quoted(given: str, *, verified: bool, moved: bool) -> Anchoring:
    if not verified:
        return "mismatch"
    if not given:
        return "selected"
    return "relocated" if moved else "exact"


def select_unit(units: Sequence[TextUnit], claim: str) -> TextUnit | None:
    """The unit closest to `claim`: the one sharing most of its words, a
    number counting twice, the first of those that tie. None when no unit
    shares a word with it."""
    wanted = _weigh_words(claim)
    scores = [
        sum(weight for word, weight in wanted.items() if word in _weigh_words(unit.text))
        for unit in units
    ]
    best = max(scores, default=0)
    return units[scores.index(best)] if best else None


def _weigh_words(text: str) -> dict[str, int]:
    """The words a sentence is about, and what each counts for."""
    weights: dict[str, int] = {}
    for match in _WORD.finditer(normalise_quote(text)):
        word = match.group().casefold()
        if any(character.isdigit() for character in word):
            weights[word] = 2
        elif len(word) >= _MIN_WORD_CHARS and word not in _EMPTY_WORDS:
            weights[word] = 1
    return weights


def _show_holding(element: ResolvedElement, words: str) -> str:
    """The sentences of `element` that hold `words`: the shortest run of
    them, or the opening of the element when the words run over more than
    `MAX_RUN_UNITS`."""
    text, claimed = element.text, normalise_quote(words)
    units = split_units(text, element.label)
    for size in range(1, min(MAX_RUN_UNITS, len(units)) + 1):
        for first in range(len(units) - size + 1):
            run = join_units(text, units[first : first + size])
            if holds(run.text, claimed):
                return _clip(run.text)
    return _clip(text.strip())


def _clip(text: str) -> str:
    """`text` within what a citation shows, cut between two words."""
    if len(text) <= UNIT_MAX_CHARS:
        return text
    head = text[:UNIT_MAX_CHARS]
    return head[: head.rfind(" ")] if " " in head else head


def _is_same_passage(index: DocumentIndex, cited: ResolvedElement, found: ResolvedElement) -> bool:
    """Whether the element found is the one named, a part of it, or a run of
    elements it is in."""
    if found.ref == cited.ref:
        return True
    return found.ref in list_section_refs(index, cited.ref) or cited.ref in list_section_refs(
        index, found.ref
    )
