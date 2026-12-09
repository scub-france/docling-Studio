"""The syntax Ask and its model speak (#462).

The model is given excerpts whose elements carry a handle (`[E7]`), and is
asked for two things in plain text, so the answer can be shown word by word:

- a first line saying whether the excerpts answer, `FOUND` or `NOT FOUND`;
- after each fact, the element it comes from and the exact words relied on:
  `[E7: "exact words"]`.

Both are read out of the stream as it arrives. The verdict never reaches the
reader; a marker becomes a numbered mark, and its quote is checked in the
document by the server. A small model does not always hold a syntax, so the
readers are lenient on form (a missing quote mark, a bare handle) and strict
on nothing: what cannot be read as a marker is text.

The prompt (`services/ask_prompt.py`) and the test model
(`infra/llm/stub_chat.py`) write this syntax; they share it from here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

VERDICT_FOUND = "FOUND"
VERDICT_NOT_FOUND = "NOT FOUND"
# What introduces the reader's question in a prompt.
QUESTION_LABEL = "Question:"

# A marker held back longer than this is not one: a quote is a few lines.
MAX_MARKER_CHARS = 700

_OPEN, _CLOSE = '"“«', '"”»'
# A colon, a comma or a dash (hyphen, en dash, em dash) after the handle.
_SEP = r"[:,\-\u2013\u2014]"
# [E7: "exact words"] — ends at a closing quote followed by the bracket, so
# the words may hold brackets of their own ("4.21 [3.54, 4.86]").
_QUOTED = re.compile(rf"\[\s*[Ee](\d+)\s*{_SEP}?\s*[{_OPEN}](.*?)[{_CLOSE}]\s*\]", re.DOTALL)
# [E7: exact words] — the quote marks forgotten. The lookahead keeps a quoted
# marker still being written from being read as this one.
_UNQUOTED = re.compile(rf"\[\s*[Ee](\d+)\s*{_SEP}\s*(?![\s{_OPEN}])([^\]]+)\]")
# [E7] or [E7, E9] — an element named, no words given.
_BARE = re.compile(r"\[\s*[Ee]\d+(?:\s*[,;]\s*[Ee]\d+)*\s*\]")
# Whatever follows a handle up to the first bracket: the last resort for a
# marker that was opened and never closed properly.
_LENIENT = re.compile(rf"\[\s*[Ee](\d+)\s*{_SEP}?\s*([^\]]*)\]")
_STARTING = re.compile(r"\[\s*(?:[Ee]\d*)?$")
_STARTED = re.compile(r"\[\s*[Ee]\d+")
_HANDLE_LINE = re.compile(r"^\[E(\d+)\] (.*)$", re.MULTILINE)


@dataclass(frozen=True)
class Marker:
    """A citation the model wrote: the element's handle, and the words quoted
    from it (empty when it gave none)."""

    handle: int
    quote: str


def format_handle_line(handle: int, text: str) -> str:
    """One element of an excerpt, as the model reads it."""
    return f"[E{handle}] {text}"


def find_handle_lines(text: str) -> list[tuple[int, str]]:
    """The `(handle, first line of text)` of every element in a prompt."""
    return [(int(number), line.strip()) for number, line in _HANDLE_LINE.findall(text)]


class VerdictGate:
    """Reads the verdict off the head of the model's reply, and lets the rest through.

    `found` is None until the head is long enough to tell. A reply that opens
    with neither verdict is an answer: a model that forgot the first line
    still wrote something for the reader.
    """

    _NOT_FOUND_FORMS = ("NOT FOUND", "NOT_FOUND", "NOTFOUND")
    # What may dress the verdict: Markdown emphasis before it, the end of its
    # line after it.
    _BEFORE = " \t\r\n*#_`>"
    _AFTER = " \t\r\n*_`:.!"

    def __init__(self) -> None:
        self._head = ""
        # The verdict is read, what dresses it may still be arriving.
        self._trimming = False
        self.found: bool | None = None

    def feed(self, piece: str) -> str:
        """Text to hand on: nothing while the verdict is being read."""
        if self.found is None:
            self._head += piece
            return self._decide(final=False)
        return self._trim(piece) if self._trimming else piece

    def close(self) -> str:
        """The stream ended: decide on what there is."""
        return "" if self.found is not None else self._decide(final=True)

    def _trim(self, text: str) -> str:
        text = text.lstrip(self._AFTER)
        self._trimming = not text
        return text

    def _decide(self, *, final: bool) -> str:
        text = self._head.lstrip(self._BEFORE)
        upper = text.upper()
        for form in self._NOT_FOUND_FORMS:
            if upper.startswith(form):
                self.found = False
                return self._trim(text[len(form) :])
        if upper.startswith(VERDICT_FOUND):
            rest = text[len(VERDICT_FOUND) :]
            if not rest and not final:
                return ""  # "FOUND" or the start of "Foundations": one more character tells
            if not rest[:1].isalnum():
                self.found = True
                return self._trim(rest)
        elif not final and any(
            form.startswith(upper) for form in (*self._NOT_FOUND_FORMS, "FOUND")
        ):
            return ""
        self.found = True
        return self._head


class MarkerParser:
    """Splits the model's text into what is shown and the markers it holds.

    Text goes through as it arrives, except from a `[` that may open a
    marker: that is held until the marker closes, or proves not to be one.
    """

    def __init__(self) -> None:
        self._held = ""

    def feed(self, piece: str) -> list[str | Marker]:
        self._held += piece
        return self._drain(final=False)

    def close(self) -> list[str | Marker]:
        """The stream ended: whatever is held is read as it stands."""
        return self._drain(final=True)

    def _drain(self, *, final: bool) -> list[str | Marker]:
        out: list[str | Marker] = []
        while self._held:
            start = self._held.find("[")
            if start < 0:
                out.append(self._held)
                self._held = ""
                break
            if start:
                out.append(self._held[:start])
                self._held = self._held[start:]
            markers, length = _read_marker(self._held)
            if length:
                out.extend(markers)
                self._held = self._held[length:]
                continue
            if not final and _may_become_marker(self._held):
                break
            markers, length = _read_marker(self._held, lenient=True)
            if length:
                out.extend(markers)
                self._held = self._held[length:]
                continue
            out.append("[")
            self._held = self._held[1:]
        return _join_text(out)


def _read_marker(text: str, *, lenient: bool = False) -> tuple[list[Marker], int]:
    """The markers `text` opens with, and how many characters they took."""
    match = _BARE.match(text)
    if match:
        handles = re.findall(r"\d+", match.group(0))
        return [Marker(int(handle), "") for handle in handles], match.end()
    for pattern in (_QUOTED, _UNQUOTED, _LENIENT) if lenient else (_QUOTED, _UNQUOTED):
        match = pattern.match(text)
        if match:
            quote = match.group(2).strip().strip(_OPEN + _CLOSE).strip()
            return [Marker(int(match.group(1)), quote)], match.end()
    return [], 0


def _may_become_marker(text: str) -> bool:
    if len(text) > MAX_MARKER_CHARS:
        return False
    return bool(_STARTING.fullmatch(text) or _STARTED.match(text))


def _join_text(pieces: list[str | Marker]) -> list[str | Marker]:
    """Neighbouring pieces of text as one."""
    out: list[str | Marker] = []
    for piece in pieces:
        if isinstance(piece, str) and out and isinstance(out[-1], str):
            out[-1] += piece
        elif piece != "":
            out.append(piece)
    return out
