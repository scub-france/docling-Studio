"""The units of an element (#489): what a citation shows of it.

A citation shows the document's own characters, never the model's. An
element is often a paragraph of several sentences, or a table of many rows:
too much to show under one number. It is cut into units, and a citation
shows the unit that holds what the answer relies on.

    a table           one unit per row, the ruler under its header left out
    any other text    one unit per sentence

A sentence ends at a full stop, a question or exclamation mark or an
ellipsis, with the quote or bracket that closes it, when what follows a
space is an upper-case letter, a digit or an opening quote. A line break
ends one too, unless it only wraps a hyphenated word. An abbreviation
("e.g.", "art. 3", "M.") and an initial ("J. Smith") end nothing; neither
does the point of a decimal number, which no space follows.

Every unit is a piece of the element's text, by its offsets: `text[start:end]`.
A unit longer than `UNIT_MAX_CHARS` is cut at a word.

Pure, and light on language: the rules hold for English and French.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# What a citation shows at most.
UNIT_MAX_CHARS = 400
TABLE_LABELS = frozenset({"table", "document_index"})

_CLOSERS = "\"'\u201d\u2019\u00bb)\\]"
_OPENERS = "\"'\u201c\u2018\u00ab(["
# The end of a sentence, the quote that closes it, and what opens the next.
_SENTENCE_END = re.compile(rf"[.!?\u2026]+(?:\s?[{_CLOSERS}])*(?=\s+(\S))")
_LINE_BREAK = re.compile(r"\s*\n\s*")
# The ruler between the header of a rendered table and its rows.
_TABLE_RULER = re.compile(r"\|?[\s:|-]*-[\s:|-]*\|?")
_LAST_WORD = re.compile(r"([^\W\d_]+(?:\.[^\W\d_]+)*)\.$")
_NUMBER_BEFORE = re.compile(r"\d\s?$")
# Written with a full stop that ends no sentence, in English and in French;
# and those that are abbreviations only before a number ("No. 5", "p. 12").
_ABBREVIATIONS = frozenset(
    [
        "al",
        "cf",
        "dr",
        "ed",
        "eg",
        "e.g",
        "etc",
        "ex",
        "ie",
        "i.e",
        "inc",
        "jr",
        "ltd",
        "mme",
        "mlle",
        "mr",
        "mrs",
        "ms",
        "n.b",
        "prof",
        "st",
        "vs",
    ]
)
_NUMBERED = frozenset(
    ["art", "ch", "chap", "fig", "no", "nos", "p", "pp", "par", "ref", "sec", "vol"]
)


@dataclass(frozen=True)
class TextUnit:
    """A piece of an element's text: a sentence, a table row, or a run of them."""

    text: str
    start: int

    @property
    def end(self) -> int:
        return self.start + len(self.text)


def split_units(text: str, label: str) -> tuple[TextUnit, ...]:
    """The units of an element labelled `label`, in reading order. Each is
    `text[unit.start:unit.end]`, without the spaces around it; none is empty."""
    lines = _split(text, 0, len(text), _find_line_ends(text))
    if label in TABLE_LABELS:
        pieces = [line for line in lines if not _TABLE_RULER.fullmatch(text[line[0] : line[1]])]
    else:
        pieces = [
            sentence
            for start, end in lines
            for sentence in _split(text, start, end, _find_sentence_ends(text, start, end))
        ]
    return tuple(
        TextUnit(text[start:end], start)
        for piece in pieces
        for start, end in _cut_long(text, *piece)
    )


def join_units(text: str, units: tuple[TextUnit, ...]) -> TextUnit:
    """A run of consecutive units of `text` as one, with what is between them."""
    start, end = units[0].start, units[-1].end
    return TextUnit(text[start:end], start)


def _split(text: str, start: int, end: int, cuts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """`text[start:end]` cut at each `(end of a piece, start of the next)`,
    as the offsets of its pieces, trimmed, the empty ones left out."""
    bounds = [start, *(edge for cut in cuts for edge in cut), end]
    pieces = [
        _trim(text, left, right) for left, right in zip(bounds[::2], bounds[1::2], strict=True)
    ]
    return [piece for piece in pieces if piece[0] < piece[1]]


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    piece = text[start:end]
    return start + len(piece) - len(piece.lstrip()), start + len(piece.rstrip())


def _find_line_ends(text: str) -> list[tuple[int, int]]:
    return [
        match.span()
        for match in _LINE_BREAK.finditer(text)
        if not _wraps_a_word(text, match.start(), match.end())
    ]


def _wraps_a_word(text: str, before: int, after: int) -> bool:
    """Whether a line break only wraps a hyphenated word: "infor-", "mation"."""
    return (
        before >= 2
        and text[before - 1] == "-"
        and text[before - 2].isalpha()
        and text[after : after + 1].islower()
    )


def _find_sentence_ends(text: str, start: int, end: int) -> list[tuple[int, int]]:
    return [
        (match.end(), match.end())
        for match in _SENTENCE_END.finditer(text, start, end)
        if _opens_a_sentence(match.group(1))
        and not _is_abbreviated(text[start : match.end()], match.group(1))
    ]


def _opens_a_sentence(character: str) -> bool:
    return character.isupper() or character.isdigit() or character in _OPENERS


def _is_abbreviated(sentence: str, following: str) -> bool:
    """Whether the full stop `sentence` ends on belongs to its last word: an
    abbreviation, the initial of a name, or what names the number that follows."""
    word = _LAST_WORD.search(sentence)
    if word is None:
        return False
    written = word.group(1)
    if len(written) == 1 and written.isupper():
        # After a number a capital is a unit, and ends its sentence: "7.2 A."
        return _NUMBER_BEFORE.search(sentence, 0, word.start()) is None
    known = _ABBREVIATIONS | _NUMBERED if following.isdigit() else _ABBREVIATIONS
    return written.lower() in known


def _cut_long(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """A piece as pieces of `UNIT_MAX_CHARS` at most, cut between words."""
    pieces: list[tuple[int, int]] = []
    while end - start > UNIT_MAX_CHARS:
        space = text.rfind(" ", start + 1, start + UNIT_MAX_CHARS + 1)
        cut = space if space > start else start + UNIT_MAX_CHARS
        pieces.append(_trim(text, start, cut))
        start = _trim(text, cut, end)[0]
    return [*pieces, (start, end)]
