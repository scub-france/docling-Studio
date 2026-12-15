"""Docling documents the bench builds itself: a Qasper row as a one-document
library (part C, S), and the documents of the dry-run fixture.

A document is a title, then sections: a heading and its paragraphs. Each
item is placed on a page, top to bottom, so that the product's index, cards
and citation marks have positions to work with. The ref of each paragraph is
returned, in order: that is how a handle `[E3]` of a row is mapped to the
element the product cites.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, Size
from docling_core.types.doc.document import ProvenanceItem

from chatbench import PARSER_DIR  # noqa: F401

PAGE = Size(width=600, height=800)
_LEFT, _RIGHT, _TOP, _BOTTOM = 60.0, 540.0, 60.0, 760.0
_LINE_CHARS = 90
_LINE_HEIGHT = 12.0


@dataclass(frozen=True)
class Section:
    heading: str
    paragraphs: tuple[str, ...]
    # Start this section on a new page.
    new_page: bool = False


@dataclass
class BuiltDocument:
    document: DoclingDocument
    # The ref of each paragraph, in the order given, section after section.
    paragraph_refs: list[str] = field(default_factory=list)
    # The page of each paragraph, in the same order.
    paragraph_pages: list[int] = field(default_factory=list)
    page_count: int = 1


class _Cursor:
    """Where the next item goes: a page and a height on it."""

    def __init__(self, document: DoclingDocument) -> None:
        self.document = document
        self.page = 1
        self.y = _TOP
        document.add_page(page_no=1, size=PAGE)

    def new_page(self) -> None:
        self.page += 1
        self.y = _TOP
        self.document.add_page(page_no=self.page, size=PAGE)

    def place(self, text: str) -> ProvenanceItem:
        lines = max(1, -(-len(text) // _LINE_CHARS))
        height = lines * _LINE_HEIGHT
        if self.y + height > _BOTTOM and self.y > _TOP:
            self.new_page()
        box = BoundingBox(
            l=_LEFT, t=self.y, r=_RIGHT, b=self.y + height, coord_origin=CoordOrigin.TOPLEFT
        )
        self.y += height + 8
        return ProvenanceItem(page_no=self.page, bbox=box, charspan=(0, len(text)))


def build_document(name: str, title: str, sections: list[Section]) -> BuiltDocument:
    document = DoclingDocument(name=name)
    cursor = _Cursor(document)
    built = BuiltDocument(document)
    document.add_title(text=title, prov=cursor.place(title))
    for section in sections:
        if section.new_page and cursor.y > _TOP:
            cursor.new_page()
        document.add_heading(text=section.heading, level=1, prov=cursor.place(section.heading))
        for paragraph in section.paragraphs:
            item = document.add_text(
                label=DocItemLabel.TEXT, text=paragraph, prov=cursor.place(paragraph)
            )
            built.paragraph_refs.append(item.self_ref)
            built.paragraph_pages.append(cursor.page)
    built.page_count = cursor.page
    return built
