"""Looking for a cited passage again (#493): is it still what the document says?

A citation keeps what finds its passage again: the element it was read in
(`ref`), the hash of that element's text, and the text it showed, which is
the document's own. Asked to re-check, the server reads the document as it
is now and says one of three things:

    unchanged   the same analysis still holds, at `ref`, the same text, or
                a text edited around the words shown and still holding them
    moved       the words shown are found elsewhere: under another element
                of the analysis, or in the analysis that replaced it
    changed     the document no longer holds these words

A citation is never repointed: `moved` says where the words are now, and the
citation keeps showing what its turn read.

Pure: string work over the index of one document.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.anchors import hash_quote, normalise_quote
from domain.element_reader import resolve
from domain.quote_location import locate_quote

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.ask_sections import AskSection
    from domain.navigation import ResolvedElement
    from domain.parse_index import DocumentIndex
    from domain.proof import Recheck


@dataclass(frozen=True)
class CitedPassage:
    """What a citation keeps of its passage."""

    ref: str
    passage_hash: str
    # The text the citation shows: the document's own, as its turn read it.
    quote: str


@dataclass(frozen=True)
class Found:
    """What a re-check found; `ref` and `page` say where when it moved."""

    result: Recheck
    ref: str | None = None
    page: int | None = None


UNCHANGED = Found("unchanged")
CHANGED = Found("changed")


def find_again(
    index: DocumentIndex,
    sections: Sequence[AskSection],
    cited: CitedPassage,
    *,
    same_analysis: bool,
) -> Found:
    """The passage of a citation in the document as it is now: `index`, cut
    into `sections`. `same_analysis`: it is the analysis the citation read,
    whatever was edited since; in another one a ref names another element."""
    words = normalise_quote(cited.quote)
    if same_analysis and _holds_at(index, cited, words):
        return UNCHANGED
    held = _find_holding(index, sections, words) if words else None
    return Found("moved", held.ref, held.page) if held is not None else CHANGED


def _holds_at(index: DocumentIndex, cited: CitedPassage, words: str) -> bool:
    """Whether the element the citation read still says what it showed."""
    element = resolve(index, cited.ref)
    if element is None:
        return False
    if hash_quote(element.text) == cited.passage_hash:
        return True
    return bool(words) and words in normalise_quote(element.text)


def _find_holding(
    index: DocumentIndex, sections: Sequence[AskSection], words: str
) -> ResolvedElement | None:
    """The first element, or run of elements, of the document that holds
    `words`, section by section in reading order."""
    for section in sections:
        anchor = resolve(index, section.ref)
        held = locate_quote(index, section.ref, anchor, words) if anchor else None
        if held is not None:
            return held
    return None
