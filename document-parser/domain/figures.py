"""The figures check (#490): every number an answer states must be in what it cites.

Link 2 of the proof of a citation has a part no model is needed for. A
sentence that says "30 days" and cites a passage that only says "60 days" is
wrong whatever the passage is about, and a relevance score cannot see it.
So each number of a cited sentence is looked for in the text of the elements
that sentence cites.

The check only ever raises a doubt, it never certifies; and a false alarm
costs as much trust as a miss. Hence two different readings of a number:

    in the sentence   strict: only what is plainly a figure is checked. A
                      number written in words, the number of a page or of a
                      section, an identifier ("D1", "F-200", "4.2.1") and a
                      list marker are left alone.
    in a passage      generous: every value the text can be read to hold.
                      "1,200" holds 1200 and 1.2; "sixty" holds 60, "third"
                      3 and "12 May" 5; a date holds its day, month and
                      year. A word as often something else ("may", "une",
                      "second" alone) holds no value, and only excuses one.

Numbers are compared by value: "1 200,50", "1,200.50" and "1200.5" are one
figure, a percent sign, a currency or a unit is dropped, "2 million" is
2000000. English and French.

    none        the sentence states no figure
    match       every figure is in the elements the sentence cites
    mismatch    a figure is in none of them
    unchecked   a figure is not in them as written, and may still be right:
                it is in what the sentence before or after cites, a word of
                the passage that may not be a number would be it, it rounds
                a figure of the passage, or the sentence says it is a total
                or a difference and two figures of the passage give it

Not handled, and read as `mismatch`: a count the model made itself ("the 2
documents"), a converted unit (months for years, a fraction for a percent),
a value computed otherwise than a sum or a difference of two figures. The
same number in another role (30 days for 30 %) reads `match`.

Pure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from typing import TYPE_CHECKING, Literal

from domain.number_words import MAGNITUDES, spell_out

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

FiguresCheck = Literal["none", "match", "mismatch", "unchecked"]

_GROUP_GAPS = " \u00a0\u202f'\u2019"
# "1 200", "12 300 000,5": groups of three after a space or an apostrophe.
_SPACED = rf"\d{{1,3}}(?:[{_GROUP_GAPS}]\d{{3}})+(?!\d)(?:[.,]\d+)?"
_NUMBER = re.compile(rf"(?P<spaced>{_SPACED})|\d+(?:[.,]\d+)*")
_MAGNITUDE = re.compile(rf"[ \u00a0]?({'|'.join(MAGNITUDES)})\b|(k)(?![^\W\d_])", re.IGNORECASE)
# What a number names when it is not a quantity: a place in a document.
_PLACES = (
    "pages? pp? sections? articles? art chapters? chapitres? clauses? paragraphs? paragraphes? "
    "annex annexes? appendix tables? tableaux? tableau figures? fig steps? \u00e9tapes? items? "
    "points? notes? documents? versions? lines? lignes? rows?"
)
_PLACE_BEFORE = re.compile(
    rf"(?:\b(?:{'|'.join(_PLACES.split())})\.?|[\u00a7#]|\bn[\u00b0\u00ba])\s*$", re.IGNORECASE
)
# Between two numbers that name the same kind of thing: "pages 4 and 5".
_SAME_AGAIN = re.compile(
    r"\s*(?:[-\u2013,/&]\s*(?:and|et|ou|or)?|and|et|to|\u00e0|ou|or)\s*", re.IGNORECASE
)
_LIST_MARKER = re.compile(r"\s*\(?\d{1,2}[.)]\s")
_COMPUTED = re.compile(
    r"\b(?:total\w*|sum|altogether|combined|overall|in all|difference|au total|en tout|somme|"
    r"cumul\w*|ensemble|soit|\u00e9cart|diff\u00e9rence)\b",
    re.IGNORECASE,
)
# Figures of a passage tried two by two for a total or a difference.
_MAX_COMPUTED_FROM = 40


@dataclass(frozen=True)
class Figure:
    """A number as a sentence writes it, and the values it may stand for:
    each reading is the values that must all be there for it to hold."""

    written: str
    readings: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class FiguresVerdict:
    status: FiguresCheck
    # The figures that are not in the cited elements as written: those that
    # make a mismatch, or those left unchecked.
    missing: tuple[str, ...] = ()


def check_figures(
    sentence: str, cited: Sequence[str], nearby: Sequence[str] = ()
) -> FiguresVerdict:
    """Whether the figures `sentence` states are in the texts of the
    elements it cites. `nearby` are the texts cited by the sentence before
    and the one after: a figure found there is not called a mismatch."""
    figures = extract_figures(sentence)
    if not figures:
        return FiguresVerdict("none")
    held = read_values(cited)
    missing = [figure for figure in figures if not _holds(held, figure)]
    if not missing:
        return FiguresVerdict("match")
    around = read_values(nearby) | read_doubtful(cited) | _derive(held, sentence)
    wrong = [figure for figure in missing if not _excuses(held, around, figure)]
    return FiguresVerdict(
        "mismatch" if wrong else "unchecked",
        tuple(dict.fromkeys(figure.written for figure in wrong or missing)),
    )


def extract_figures(sentence: str) -> tuple[Figure, ...]:
    """The figures a sentence states, in the order written: what is checked."""
    return tuple(found.figure for found in _scan(sentence) if found.stated)


def read_values(texts: Iterable[str]) -> frozenset[str]:
    """Every value these texts can be read to hold: in digits, under each
    reading of an ambiguous number, and written in words."""
    values: set[str] = set()
    for text in texts:
        for found in _scan(text):
            values.update(found.values)
        values.update(spell_out(text).sure)
    return frozenset(values)


def read_doubtful(texts: Iterable[str]) -> frozenset[str]:
    """What words these texts hold that may not be numbers would be: "may",
    "une", "second" alone. Enough to leave a figure unchecked, never to
    find it."""
    return frozenset(value for text in texts for value in spell_out(text).doubtful)


@dataclass(frozen=True)
class _Found:
    """A number met in a text."""

    figure: Figure
    # Stated as a quantity: neither a place, a name nor a list marker.
    stated: bool
    # Every value it can be read as, whatever it is.
    values: frozenset[str]


@dataclass(frozen=True)
class _Reading:
    """What the digits of a number say, before what stands around them."""

    readings: tuple[tuple[str, ...], ...]
    # A name made of numbers ("4.2.1"), not a quantity.
    is_name: bool = False


def _scan(text: str) -> Iterator[_Found]:
    marker = _LIST_MARKER.match(text)
    named_until = marker.end() if marker else -1
    for match in _NUMBER.finditer(text):
        start, end = match.span()
        read = _read_spaced(match.group()) if match.group("spaced") else _read_plain(match.group())
        values = {value for reading in read.readings for value in reading}
        readings = read.readings
        scale = _MAGNITUDE.match(text, end)
        if scale and not read.is_name:
            factor = MAGNITUDES.get((scale.group(1) or "").lower(), 10**3)
            readings = (tuple(_canon(Decimal(value) * factor) for value in readings[0]),)
            values.update(readings[0])
        named = (
            read.is_name
            or start < named_until
            or _is_name_tail(text, start)
            or _PLACE_BEFORE.search(text, 0, start) is not None
            or (named_until >= 0 and _SAME_AGAIN.fullmatch(text, named_until, start) is not None)
        )
        if named:
            named_until = end
        yield _Found(Figure(match.group(), readings), not named, frozenset(values))


def _is_name_tail(text: str, start: int) -> bool:
    """Whether the number at `start` ends a name: "D1", "F-200"."""
    before = text[max(start - 2, 0) : start]
    return before[-1:].isalpha() or (before[-1:] in ("-", "_") and before[:1].isalpha())


def _read_spaced(written: str) -> _Reading:
    """ "1 200,50": one number in groups of three, or the numbers side by side."""
    groups = [group.replace(",", ".") for group in re.split(f"[{_GROUP_GAPS}]", written)]
    joined = _canon(Decimal("".join(groups)))
    return _Reading(((joined,), tuple(_canon(Decimal(group)) for group in groups)))


def _read_plain(written: str) -> _Reading:
    """Digits with full stops or commas: a whole number, a decimal, groups
    of three, a date, or a name made of numbers."""
    pieces, gaps = re.split("[.,]", written), re.findall("[.,]", written)
    if not gaps:
        return _Reading(((_canon(Decimal(written)),),))
    if len(gaps) == 1:
        decimal = (_canon(Decimal(".".join(pieces))),)
        if _is_grouped(pieces) and pieces[0] != "0":
            # "1,200": twelve hundred, or one and two tenths.
            return _Reading(((_canon(Decimal("".join(pieces))),), decimal))
        return _Reading((decimal,))
    if _is_grouped(pieces) and len(set(gaps)) == 1:
        return _Reading(((_canon(Decimal("".join(pieces))),),))
    if _is_grouped(pieces[:-1]) and len(set(gaps[:-1])) == 1 and gaps[-1] != gaps[0]:
        # "1,200,000.50", "1.200.000,50".
        return _Reading(((_canon(Decimal(f"{''.join(pieces[:-1])}.{pieces[-1]}")),),))
    parts = tuple(_canon(Decimal(piece)) for piece in pieces)
    return _Reading((parts,), is_name=not _is_date(pieces, gaps))


def _is_grouped(pieces: list[str]) -> bool:
    return 1 <= len(pieces[0]) <= 3 and all(len(piece) == 3 for piece in pieces[1:])


def _is_date(pieces: list[str], gaps: list[str]) -> bool:
    """12.05.2024: a day, a month and a year between full stops."""
    return (
        len(pieces) == 3
        and set(gaps) == {"."}
        and all(1 <= len(piece) <= 2 for piece in pieces[:2])
        and len(pieces[2]) in (2, 4)
    )


def _canon(value: Decimal) -> str:
    """One spelling for a value: no sign, no leading or trailing zero."""
    text = format(abs(value), "f")
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return text.lstrip("0") or "0" if "." not in text else text


def _holds(held: frozenset[str], figure: Figure) -> bool:
    return any(all(value in held for value in reading) for reading in figure.readings)


def _excuses(held: frozenset[str], around: frozenset[str], figure: Figure) -> bool:
    """Whether a figure the passage does not hold as written may still be
    right: held nearby or computed, or a figure of the passage rounded."""
    if _holds(around, figure):
        return True
    return any(
        len(reading) == 1 and _rounds_one_of(held, Decimal(reading[0]))
        for reading in figure.readings
    )


def _rounds_one_of(held: frozenset[str], stated: Decimal) -> bool:
    places = max(-int(stated.as_tuple().exponent), 0)
    return any(
        round(Decimal(value), places) == stated
        for value in held
        if "." in value and Decimal(value) != stated
    )


def _derive(held: frozenset[str], sentence: str) -> frozenset[str]:
    """The totals and the differences of two figures of the passage, for a
    sentence that says it states one."""
    if not _COMPUTED.search(sentence) or len(held) > _MAX_COMPUTED_FROM:
        return frozenset()
    pairs = combinations([Decimal(value) for value in held], 2)
    return frozenset(_canon(result) for a, b in pairs for result in (a + b, a - b))
