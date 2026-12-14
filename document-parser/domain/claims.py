"""The sentences of an answer (#489): what a citation is given for.

A marker backs the sentence it is written after. That sentence is what the
server reads to choose which part of the cited element to show
(`domain.evidence`).
"""

from __future__ import annotations

from domain.ask_markers import remove_marks
from domain.sentences import split_units


def read_open_claim(answer: str) -> str:
    """The sentence a marker written now would back: the last one of the
    answer so far, without its marks. Empty before the first word."""
    sentences = split_units(remove_marks(answer), "text")
    return sentences[-1].text if sentences else ""
