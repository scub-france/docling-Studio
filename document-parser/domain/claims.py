"""The sentences of an answer (#489, #490): what each citation is given for.

An answer is cut into its sentences, its claims. A marker backs the sentence
it is written in or right after, so each claim knows the citations given for
it. A claim with none is the model's own wording: nothing backs it, and the
reader is told (it is "unsourced"), which is not an error: a sentence may
say what the documents are about.

The claims are the unit the proof of an answer works on (`domain.proof`): the
figures a claim states are looked for in what it cites.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from domain.ask_markers import MARK_CLOSE, MARK_OPEN, remove_marks
from domain.sentences import split_units

# A mark of the answer, with the space the model left before it.
_MARK = re.compile(rf"[ \t]*{MARK_OPEN}(\d+){MARK_CLOSE}")
# The space a blanked mark leaves before a full stop or a comma.
_TIDY = re.compile(r" ([.,])")
# What opens an item of a list and says nothing: it goes with what follows.
_LIST_MARKER = re.compile(r"\(?\d{1,2}[.)]|[-*\u2022\u2013]")


@dataclass(frozen=True)
class Claim:
    """One sentence of an answer."""

    # Its place among the claims of the answer, from 0.
    index: int
    # The sentence, without its marks.
    text: str
    # Where it is in the answer as stored, its marks included.
    start: int
    end: int
    # The numbers of the citations given for it; none: the model's own wording.
    cites: tuple[int, ...]


def read_open_claim(answer: str) -> str:
    """The sentence a marker written now would back: the last one of the
    answer so far, without its marks. Empty before the first word."""
    sentences = split_units(remove_marks(answer), "text")
    return sentences[-1].text if sentences else ""


def split_claims(answer: str) -> tuple[Claim, ...]:
    """The sentences of an answer as stored, each with the citations whose
    marks it carries. A mark written after the full stop of a sentence is
    that sentence's."""
    marks = [(match.start(), match.end(), int(match.group(1))) for match in _MARK.finditer(answer)]
    # Each mark blanked in place: the offsets stay those of the answer.
    plain = _MARK.sub(lambda match: " " * len(match.group()), answer)
    spans = _merge_list_markers(
        plain, [(unit.start, unit.end) for unit in split_units(plain, "text")]
    )
    claims: list[Claim] = []
    for index, (start, end) in enumerate(spans):
        until = spans[index + 1][0] if index + 1 < len(spans) else len(answer)
        own = [mark for mark in marks if (start if index else 0) <= mark[0] < until]
        claims.append(
            Claim(
                index=index,
                text=_TIDY.sub(r"\1", " ".join(plain[start:end].split())),
                start=start,
                end=max([end, *(mark[1] for mark in own)]),
                cites=tuple(dict.fromkeys(mark[2] for mark in own)),
            )
        )
    return tuple(claims)


def _merge_list_markers(text: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """A sentence that is only the marker of a list item ("1.", "-") is the
    start of the sentence after it."""
    merged: list[tuple[int, int]] = []
    opening: int | None = None
    for start, end in spans:
        if _LIST_MARKER.fullmatch(text[start:end]):
            opening = start if opening is None else opening
            continue
        merged.append((start if opening is None else opening, end))
        opening = None
    return merged
