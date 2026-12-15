"""The perimeter of a chat conversation (#483): which documents a question
may be answered from.

One choice of three: the whole library, the documents carrying one tag, or
one document. A conversation keeps the perimeter of its next question; each
turn keeps a snapshot of the one it was asked over, as the reader saw it
then: a tag renamed or a document deleted since does not change what an old
turn says it read.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from domain.document_card import DocumentCard
    from domain.tags import Tag

PerimeterKind = Literal["library", "tag", "document"]


class PerimeterError(ValueError):
    """The values do not make a perimeter: a kind without what it names, or
    with what another kind names."""


@dataclass(frozen=True)
class Perimeter:
    kind: PerimeterKind
    # The key of the tag (`domain.tags.Tag.key`), for the kind "tag" only.
    tag_key: str | None = None
    # For the kind "document" only.
    document_id: str | None = None

    def __post_init__(self) -> None:
        named = {"library": None, "tag": self.tag_key, "document": self.document_id}
        if self.kind not in named:
            raise PerimeterError(f"Unknown perimeter kind: {self.kind}")
        others = [value for kind, value in named.items() if kind != self.kind]
        if any(value is not None for value in others):
            raise PerimeterError(f"A {self.kind} perimeter names nothing else")
        if self.kind != "library" and not named[self.kind]:
            raise PerimeterError(f"A {self.kind} perimeter names its {self.kind}")


@dataclass(frozen=True)
class PerimeterSnapshot:
    """A perimeter as one turn was asked over it."""

    kind: PerimeterKind
    # The tag's label or the document's name at that turn; empty for the library.
    label: str
    # Documents of the perimeter that could be read at that turn.
    size: int
    # Documents of the perimeter that could not be offered yet.
    preparing: int = 0


@dataclass(frozen=True)
class PerimeterDocument:
    """A document of a perimeter that a turn can read: its current analysis."""

    document_id: str
    analysis_id: str
    # The title of its card; the name of its file until it has one.
    title: str
    filename: str
    page_count: int | None
    # What it is chosen by among the documents of a library or of a tag.
    # None only for the one document of its perimeter, read without a card.
    card: DocumentCard | None = None


@dataclass(frozen=True)
class PerimeterScope:
    """A perimeter resolved for one question: what the turn keeps of it, and
    the documents it may read."""

    snapshot: PerimeterSnapshot
    documents: tuple[PerimeterDocument, ...]


@dataclass(frozen=True)
class TagChoice:
    """A tag a conversation can be asked over, and how many documents
    carrying it can be read."""

    tag: Tag
    size: int


@dataclass(frozen=True)
class PerimeterMenu:
    """What a reader may choose a perimeter from, for the text typed."""

    library: PerimeterSnapshot
    tags: tuple[TagChoice, ...]
    documents: tuple[PerimeterDocument, ...]
