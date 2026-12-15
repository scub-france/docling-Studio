"""The card of an analysed document (#486): what Chat ranks to choose which
documents to read.

A card is built from the structure of the parse alone, with no model and no
embedding: the title of the document, its file name, its headings in reading
order and the opening of its text. That is one passage for the same ranker
that orders sections, short enough to be read whole next to the question.

A card describes one analysis at one saved-edit sequence. It is stored raw:
like any text of a document, it is neutralised where it enters a prompt
(`domain.untrusted`), not here.

Pure: everything is read from the `DocumentIndex` and the outline given.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask_readability import is_unreadable
from domain.navigation import is_heading
from domain.parse_index import get_heading_level, get_label, get_title

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from domain.ask_sections import AskOutline, AskSection
    from domain.parse_index import DocumentIndex

# Raised whenever the rule below changes what a card holds: the cards built
# by an older rule are then built again.
CARD_BUILDER_VERSION = 1
# The ranker cuts a question and its passage at 512 tokens: a card has to
# fit, question included.
PASSAGE_MAX_CHARS = 800
# Room the headings leave to the opening of the text, when there is one.
OPENING_CHARS = 240
_HEADING_SEPARATOR = "; "


@dataclass(frozen=True)
class CardSource:
    """Which analysis a card is built for, and at which saved-edit sequence."""

    analysis_id: str
    document_id: str
    applied_sequence: int
    filename: str


@dataclass(frozen=True)
class DocumentCard:
    """One analysed document as the ranker sees it, and its size."""

    analysis_id: str
    document_id: str
    applied_sequence: int
    builder_version: int
    title: str
    # What the ranker reads.
    passage: str
    page_count: int | None
    # Sections a question can be about; none when nothing can be read.
    section_count: int
    est_tokens: int
    # Sections left out because their text layer cannot be read.
    unreadable_sections: int

    def __post_init__(self) -> None:
        if len(self.passage) > PASSAGE_MAX_CHARS:
            raise ValueError(f"A card passage holds at most {PASSAGE_MAX_CHARS} characters")


def build_card(source: CardSource, index: DocumentIndex, outline: AskOutline) -> DocumentCard:
    """The card of the analysis `source` names, from its indexed document."""
    named = _find_title(index)
    head = f"{named} ({source.filename})" if named else source.filename
    return DocumentCard(
        analysis_id=source.analysis_id,
        document_id=source.document_id,
        applied_sequence=source.applied_sequence,
        builder_version=CARD_BUILDER_VERSION,
        title=named or _strip_extension(source.filename),
        passage=_build_passage(head, _list_headings(index), outline.sections),
        page_count=index.page_count or None,
        section_count=len(outline.sections),
        est_tokens=outline.total_tokens,
        unreadable_sections=outline.unreadable_sections,
    )


def _find_title(index: DocumentIndex) -> str:
    """The title the document gives itself, empty when it has none a reader
    could read."""
    for ref in index.order:
        item = index.by_ref[ref]
        if get_label(item) == "title":
            title = get_title(item, index.inline_meta)
            return "" if is_unreadable(title) else title
    return ""


def _strip_extension(filename: str) -> str:
    stem, _, _extension = filename.rpartition(".")
    return stem or filename


def _list_headings(index: DocumentIndex) -> Iterator[str]:
    """The headings under the title, in reading order, each wording once."""
    seen: set[str] = set()
    for ref in index.order:
        item = index.by_ref[ref]
        if not is_heading(get_label(item)) or get_heading_level(item) == 0:
            continue
        heading = get_title(item, index.inline_meta)
        if heading not in seen and not is_unreadable(heading):
            seen.add(heading)
            yield heading


def _build_passage(head: str, headings: Iterable[str], sections: tuple[AskSection, ...]) -> str:
    """`head: headings. opening`, within `PASSAGE_MAX_CHARS`.

    The headings come first, whole, as many as fit while the opening keeps
    `OPENING_CHARS`; the opening then takes the room that is left, so a
    document with few headings, or none, is told by its text.
    """
    room = PASSAGE_MAX_CHARS - len(head) - len(": ")
    opening = _take_opening(sections, room)
    listed = _fit_headings(headings, room - min(len(opening), OPENING_CHARS) - len(". "))
    if listed:
        opening = opening[: room - len(listed) - len(". ")].rstrip()
    body = ". ".join(part for part in (listed, opening) if part)
    return (f"{head}: {body}" if body else head)[:PASSAGE_MAX_CHARS].rstrip()


def _take_opening(sections: tuple[AskSection, ...], room: int) -> str:
    """The first words of the document's text: the openings of its sections,
    in reading order, until `room` characters are filled."""
    taken: list[str] = []
    length = 0
    for section in sections:
        if length >= room:
            break
        taken.append(section.snippet)
        length += len(section.snippet) + 1
    return " ".join(taken)[: max(room, 0)].rstrip()


def _fit_headings(headings: Iterable[str], room: int) -> str:
    """As many headings as fit in `room` characters, none cut short."""
    listed = ""
    for heading in headings:
        longer = f"{listed}{_HEADING_SEPARATOR}{heading}" if listed else heading
        if len(longer) > room:
            break
        listed = longer
    return listed
