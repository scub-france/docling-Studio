"""Tags on documents (#485).

A tag is a plain label a reader puts on documents. Two labels that differ
only by case, accents or spacing are the same tag: they share a key, and the
tag is shown under the label first typed for it. A tag exists as long as a
document carries it.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

TAG_MAX_LENGTH = 40


class TagError(ValueError):
    """The text cannot be a tag: empty, or longer than `TAG_MAX_LENGTH`."""


@dataclass(frozen=True)
class Tag:
    key: str
    """What tells two tags apart: the label, case- and accent-folded."""
    label: str
    """As typed, between 1 and `TAG_MAX_LENGTH` characters."""


@dataclass(frozen=True)
class TagCount:
    """A tag and how many documents carry it."""

    tag: Tag
    count: int


def normalise_tag(text: str) -> Tag:
    """The tag a typed text names.

    The label keeps the case and accents typed; spaces around it go, and
    spaces inside it collapse to one.
    """
    label = " ".join(unicodedata.normalize("NFKC", text).split())
    if not label:
        raise TagError("A tag cannot be empty")
    if len(label) > TAG_MAX_LENGTH:
        raise TagError(f"A tag is at most {TAG_MAX_LENGTH} characters long")
    return Tag(key=_fold(label), label=label)


def _fold(label: str) -> str:
    """Case-fold the label and drop its accents."""
    decomposed = unicodedata.normalize("NFKD", label.casefold())
    bare = "".join(char for char in decomposed if not unicodedata.combining(char))
    return unicodedata.normalize("NFKC", bare)
