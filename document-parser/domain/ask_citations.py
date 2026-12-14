"""Checking what the model quotes, and placing it on the page (#462).

The model names an element and gives the words it relies on. The server
looks for those words itself: a quote is "verified" only when the document
holds it, never because the model says so. This is the MCP rule, "verify
before publishing", applied by the server instead of asked of the model.

A small model often has the right words under the wrong handle, so the
search widens from the element named to the section it was read in, then to
the other sections read. Words found nowhere stay with the element named,
flagged.

Pure: the page's characters come in through a callable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.anchors import normalise_quote
from domain.ask import AskCitation, AskMark
from domain.element_reader import list_section_refs, resolve
from domain.page_regions import collect_regions
from domain.quote_location import locate_quote
from domain.quote_marks import find_quote_marks

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from domain.ask_sections import AskSection
    from domain.navigation import BoundingBox, ResolvedElement
    from domain.parse_index import DocumentIndex
    from domain.quote_marks import Glyph

# Below this, a quote is looked for in the element named only: a few
# characters ("42", "yes") are somewhere in any section.
MIN_SEARCH_CHARS = 10
_TRAILING = " .…,;:"
# A hundred-thousandth of a page: far under a pixel at any zoom.
_MARK_DECIMALS = 5


# How much of a passage stands for it when the model named it without words.
PASSAGE_QUOTE_CHARS = 240
_MIN_SENTENCE_CHARS = 60


def open_passage(text: str) -> str:
    """The opening words of a passage: its first sentences, an exact piece of
    it. What a citation quotes when the model gave the passage and no words."""
    text = text.strip()
    if len(text) <= PASSAGE_QUOTE_CHARS:
        return text
    head = text[:PASSAGE_QUOTE_CHARS]
    sentence_end = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    if sentence_end >= _MIN_SENTENCE_CHARS:
        return head[: sentence_end + 1]
    word_end = head.rfind(" ")
    return head[:word_end] if word_end > 0 else head


# Shorter than this, words shared by an answer and a "quote" prove nothing.
SELF_QUOTE_MIN_CHARS = 20


def quotes_itself(answer: str, quote: str) -> bool:
    """Whether a "quote" is the answer's own sentence given back as the
    document's: what a small model does when asked to cite a summary. Such a
    marker cites nothing, and is dropped rather than shown as not found."""
    claimed = normalise_quote(quote)
    return len(claimed) >= SELF_QUOTE_MIN_CHARS and claimed in normalise_quote(answer)


def locate_cited(
    index: DocumentIndex,
    element: ResolvedElement,
    quote: str,
    sections: Sequence[AskSection],
) -> tuple[ResolvedElement, AskSection | None, bool]:
    """Where the document holds `quote`: the element, the section it was found
    in when that is not the one the model named, and whether it was found.

    `sections` are the sections read, the one `element` belongs to first.
    """
    claimed = normalise_quote(quote)
    if not claimed:
        return element, None, False
    found = locate_quote(index, element.ref, element, claimed)
    if len(claimed) < MIN_SEARCH_CHARS:
        # A few characters are inside many longer words and numbers ("20" in
        # "2023"): they count only where they stand on their own.
        held = found if found is not None else element
        return held, None, _stands_alone(held.text, claimed)
    if found is not None:
        return found, None, True
    if _holds_loosely(element.text, claimed):
        return element, None, True
    for position, section in enumerate(sections):
        anchor = resolve(index, section.ref)
        found = locate_quote(index, section.ref, anchor, claimed) if anchor else None
        if found is not None:
            return found, section if position else None, True
    return element, None, False


def holds(text: str, claimed: str) -> bool:
    """Whether `text` holds the normalised quote `claimed`, by the rule its
    length calls for: a few characters on their own, longer words loosely."""
    if len(claimed) < MIN_SEARCH_CHARS:
        return _stands_alone(text, claimed)
    return _holds_loosely(text, claimed)


def find_held(text: str, claimed: str) -> tuple[int, int] | None:
    """Where `text` holds the normalised quote `claimed`, by the rule of
    `holds`: the place of its first character in `text`, and one past its
    last. What stands between the two is the document's own writing of the
    quote, whatever the model changed of it.

    None when `text` does not hold it, and when the place cannot be told
    character for character (a text whose normal form joins or reorders
    characters): what is returned always reads as the quote."""
    needle = _loosen(claimed.rstrip(_TRAILING))
    if not needle:
        return None
    folded, origins = _loosen_in_place(text)
    if len(claimed) < MIN_SEARCH_CHARS:
        match = _whole(needle).search(folded)
        at = match.start() if match else -1
    else:
        at = folded.find(needle)
    if at < 0:
        return None
    start, end = origins[at], origins[at + len(needle) - 1] + 1
    return (start, end) if _loosen(normalise_quote(text[start:end])) == needle else None


def _loosen(value: str) -> str:
    return " ".join(value.replace("|", " ").casefold().split())


def _loosen_in_place(text: str) -> tuple[str, list[int]]:
    """`text` as quotes are compared, character by character, and for each
    character of that form the place in `text` of the one it comes from."""
    folded: list[str] = []
    origins: list[int] = []
    for place, character in enumerate(text):
        form = " " if character.isspace() else _loosen(normalise_quote(character)) or " "
        for piece in form:
            if piece == " " and (not folded or folded[-1] == " "):
                continue
            folded.append(piece)
            origins.append(place)
    return "".join(folded), origins


def _whole(needle: str) -> re.Pattern[str]:
    """Finds `needle` as whole words or a whole number: not a piece of a
    longer word, nor of a longer number ("1" in "1.5")."""
    return re.compile(rf"(?<!\w)(?<!\d[.,]){re.escape(needle)}(?!\w)(?![.,]\d)")


def _stands_alone(text: str, claimed: str) -> bool:
    """Whether a short quote is in `text` as whole words or a whole number."""
    needle = _loosen(claimed.rstrip(_TRAILING))
    if not needle:
        return False
    return _whole(needle).search(_loosen(normalise_quote(text))) is not None


def _holds_loosely(text: str, claimed: str) -> bool:
    """The quote, but for what a model changes without meaning to: case, the
    bars of a table row, a full stop or an ellipsis it added at the end."""

    needle = _loosen(claimed.rstrip(_TRAILING))
    return bool(needle) and needle in _loosen(normalise_quote(text))


def find_marks(
    index: DocumentIndex,
    element: ResolvedElement,
    quote: str,
    read_glyphs: Callable[[int], list[Glyph]],
) -> tuple[AskMark, ...]:
    """The lines of the quote on the first page of the element that has them.

    Empty when the PDF's text layer does not hold the words (a scan), and the
    citation is then shown by its block.
    """
    regions = collect_regions(index, list_section_refs(index, element.ref) or [element.ref])
    pages = sorted({region.page for region in regions})
    if not pages and element.page is not None:
        pages = [element.page]
    for page in pages:
        within = [region for region in regions if region.page == page]
        marks = find_quote_marks(read_glyphs(page), quote, page=page, within=within)
        if marks:
            return tuple(
                AskMark(
                    page=m.page,
                    rect=tuple(
                        round(v, _MARK_DECIMALS) for v in (m.left, m.top, m.right, m.bottom)
                    ),
                )
                for m in marks
            )
    return ()


@dataclass(frozen=True)
class LocatedQuote:
    """Where the document holds a quote: the element and the section it is
    in, whether the words were found there, and their lines on the page."""

    element: ResolvedElement
    section: AskSection
    verified: bool
    marks: tuple[AskMark, ...] = ()


def build_citation(*, n: int, quote: str, located: LocatedQuote) -> AskCitation:
    element, section = located.element, located.section
    return AskCitation(
        n=n,
        ref=element.ref,
        label=element.label,
        section_ref=section.ref,
        section_title=section.title,
        page=element.page,
        bbox=to_top_left_points(element.bbox) if element.bbox else None,
        quote=quote,
        verified=located.verified,
        marks=located.marks,
    )


def to_top_left_points(box: BoundingBox) -> tuple[float, float, float, float] | None:
    """`(left, top, right, bottom)` in page points from the top-left corner.

    Docling measures a PDF's boxes from the bottom-left; a viewer draws from
    the top. None when the page's height is unknown, since the flip needs it.
    """
    if box.coord_origin.upper() == "BOTTOMLEFT":
        if not box.page_height:
            return None
        top, bottom = box.page_height - box.top, box.page_height - box.bottom
    else:
        top, bottom = box.top, box.bottom
    left, right = sorted((box.left, box.right))
    top, bottom = sorted((top, bottom))
    return (round(left, 2), round(top, 2), round(right, 2), round(bottom, 2))
