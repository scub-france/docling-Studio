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

The numbered mark is the server's: `⟦1⟧`, in brackets no keyboard has and
that are taken out of whatever the model writes. A `[3]` in the model's own
prose is then text, never a citation the reader could click.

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
# A reply whose head was held this long without a verdict to read is an
# answer: blank lines or asterisks without end must not hold the turn.
MAX_VERDICT_HOLD = 64

# Around the number of a citation in the answer as sent and as stored.
MARK_OPEN, MARK_CLOSE = "\u27e6", "\u27e7"
# A mark, with the space the model left before its marker.
_MARK = re.compile(rf"[ \t]*{MARK_OPEN}\d+{MARK_CLOSE}")
_MARK_CHARACTERS = str.maketrans("", "", MARK_OPEN + MARK_CLOSE)

# Each opening quote mark and what may close it: straight, curly, low,
# guillemets, double and single.
_OPEN = "\"“«„'\u2018\u201a\u2039"
_CLOSE = "\"”»“'\u2019\u2018\u203a"
# A colon, a comma or a dash (hyphen, en dash, em dash) after the handle.
_SEP = r"[:,\-\u2013\u2014]"
# [E7: "exact words"] — ends at a closing quote followed by the bracket, so
# the words may hold brackets of their own ("4.21 [3.54, 4.86]"). A full
# stop may have slipped between the two: [E7: "exact words".]
_QUOTED = re.compile(
    rf"\[\s*[Ee](\d+)\s*{_SEP}?\s*[{_OPEN}](.*?)[{_CLOSE}]\s*[.,;!?…]?\s*\]", re.DOTALL
)
# [E7: exact words] — the quote marks forgotten. The lookahead keeps a quoted
# marker still being written from being read as this one.
_UNQUOTED = re.compile(rf"\[\s*[Ee](\d+)\s*{_SEP}\s*(?![\s{_OPEN}])([^\]]+)\]")
# [E7], [E7, E9] or [E7 and E9] — elements named, no words given.
_BARE = re.compile(r"\[\s*[Ee]\d+(?:\s*(?:[,;&]|and\b)\s*[Ee]\d+)*\s*\]")
# Whatever follows a handle up to the first bracket: the last resort for a
# marker that was opened and never closed properly. The handle must be
# followed by a separator or a quote mark: "[E7 is cited]" is a sentence.
_LENIENT = re.compile(rf"\[\s*[Ee](\d+)\s*(?:{_SEP}\s*|(?=[{_OPEN}]))([^\]]*)\]")
_STARTING = re.compile(r"\[\s*(?:[Ee]\d*)?$")
_STARTED = re.compile(r"\[\s*[Ee]\d+")
# What may stand between a handle and its words.
_BEFORE_WORDS = re.compile(rf"\s*{_SEP}?\s*")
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


def format_mark(number: int) -> str:
    """The mark of citation `number`, as the answer carries it."""
    return f"{MARK_OPEN}{number}{MARK_CLOSE}"


def strip_mark_characters(text: str) -> str:
    """`text` without the two characters of a mark: applied to everything the
    model writes, so only the server can put a mark in an answer."""
    return text.translate(_MARK_CHARACTERS)


def remove_marks(text: str) -> str:
    """An answer without its marks: what a model is given back of it, since a
    mark names a citation the model no longer has."""
    return _MARK.sub("", text)


class VerdictGate:
    """Reads the verdict off the head of the model's reply, and lets the rest through.

    `found` is None until the head is long enough to tell: its first line,
    or `MAX_VERDICT_HOLD` characters of it. A reply that opens with neither
    verdict is an answer: a model that forgot the first line still wrote
    something for the reader.
    """

    _NOT_FOUND_FORMS = ("NOT FOUND", "NOT_FOUND", "NOTFOUND")
    # What may dress the verdict: Markdown before it, and after it the
    # emphasis it was opened with, a colon or a full stop, the end of its
    # line. Markdown that opens the answer on the next line is the answer's.
    _BEFORE = " \t\r\n*#_`>"
    _EMPHASIS = "*_`"
    _PUNCTUATION = ":.!"
    _DRESSED_TAIL = re.compile(r"[*_`]*[:.!]*[*_`]*[ \t\r]*(?:\n\s*)?")
    _PLAIN_TAIL = re.compile(r"[:.!]*[ \t\r]*(?:\n\s*)?")

    def __init__(self) -> None:
        self._head = ""
        # The verdict is read; what dresses it may still be arriving.
        self._tail: str | None = None
        self._dressed = False
        self.found: bool | None = None

    def feed(self, piece: str) -> str:
        """Text to hand on: nothing while the verdict is being read."""
        if self.found is None:
            self._head += piece
            return self._decide(final=False)
        return piece if self._tail is None else self._trim(piece)

    def close(self) -> str:
        """The stream ended: decide on what there is."""
        return "" if self.found is not None else self._decide(final=True)

    def _trim(self, piece: str) -> str:
        """Drop what dresses the verdict; the first character of the answer
        ends it."""
        self._tail += piece
        dressing = (self._DRESSED_TAIL if self._dressed else self._PLAIN_TAIL).match(self._tail)
        if dressing.end() == len(self._tail):
            return ""
        text, self._tail = self._tail[dressing.end() :], None
        return text

    def _pass_verdict(self, found: bool, rest: str) -> str:
        self.found, self._tail = found, ""
        return self._trim(rest)

    def _hold(self) -> str:
        """Wait for more of the head, or give up: an answer after all."""
        if len(self._head) < MAX_VERDICT_HOLD:
            return ""
        self.found = True
        return self._head

    def _decide(self, *, final: bool) -> str:
        text = self._head.lstrip(self._BEFORE)
        dressing = self._head[: len(self._head) - len(text)]
        self._dressed = any(char in self._EMPHASIS for char in dressing)
        upper = text.upper()
        for form in self._NOT_FOUND_FORMS:
            if upper.startswith(form):
                return self._pass_verdict(False, text[len(form) :])
        if not final and any(form.startswith(upper) for form in self._NOT_FOUND_FORMS):
            return self._hold()
        if upper.startswith(VERDICT_FOUND):
            rest = text[len(VERDICT_FOUND) :]
            is_verdict = self._ends_its_line(rest, final=final)
            if is_verdict is None:
                return self._hold()
            if is_verdict:
                return self._pass_verdict(True, rest)
        elif not final and VERDICT_FOUND.startswith(upper):
            return self._hold()
        return self._read_first_line(text, final=final)

    def _ends_its_line(self, rest: str, *, final: bool) -> bool | None:
        """Whether what follows `FOUND` makes it a verdict: the end of its
        line, or a colon or a full stop. "Found in section 3, …" is an
        answer. None while it cannot be told yet."""
        if self._dressed:
            rest = rest.lstrip(self._EMPHASIS)
        if rest[:1] and rest[0] in self._PUNCTUATION:
            return True
        rest = rest.lstrip(" \t\r")
        if not rest:
            return True if final else None
        return rest[0] == "\n"

    def _read_first_line(self, text: str, *, final: bool) -> str:
        """A reply that opens with no verdict. It is "not found" all the same
        when its first line says so in capitals, wherever on the line: small
        models write "Verdict: NOT FOUND". In lower case it is a sentence,
        which may well be an answer ("is not found in section 2, but …")."""
        line, newline, after = text.partition("\n")
        complete = bool(newline) or final
        if not complete and len(self._head) < MAX_VERDICT_HOLD:
            return ""
        form = next((form for form in self._NOT_FOUND_FORMS if form in line), None)
        if form is None:
            self.found = True
            return self._head
        said_after = line.split(form, 1)[1].strip(self._BEFORE + self._PUNCTUATION)
        if complete and not said_after:
            # A line that ends on the verdict is a label, dropped like a
            # first line.
            self._dressed = False
            return self._pass_verdict(False, f"{newline}{after}")
        # A sentence holding it is the model's sentence, kept whole.
        self.found = False
        return self._head


class MarkerParser:
    """Splits the model's text into what is shown and the markers it holds.

    Text goes through as it arrives, except from a `[` that may open a
    marker: that is held until the marker closes, or proves not to be one.

    With `drop_unclosed`, a marker the stream ends inside (`[E7: "words…`,
    the model stopped or cut) is dropped rather than shown as text: its
    words may be anything, and only a passage of the document may be shown
    as one. `unclosed` counts them. Ask shows them as text (#462).
    """

    def __init__(self, *, drop_unclosed: bool = False) -> None:
        self._held = ""
        self._drop_unclosed = drop_unclosed
        self.unclosed = 0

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
            markers, length = _read_marker_leniently(self._held)
            if length:
                out.extend(markers)
                self._held = self._held[length:]
                continue
            if final and self._drop_unclosed and _is_unclosed(self._held):
                self.unclosed += 1
                self._held = ""
                break
            out.append("[")
            self._held = self._held[1:]
        return _join_text(out)


def _read_marker(text: str) -> tuple[list[Marker], int]:
    """The markers `text` opens with, and how many characters they took."""
    return _match_marker(text, (_UNQUOTED,))


def _read_marker_leniently(text: str) -> tuple[list[Marker], int]:
    """The same, with the last resort: once no more text can make a proper
    marker of what is held, whatever follows a handle up to a bracket."""
    return _match_marker(text, (_UNQUOTED, _LENIENT))


def _match_marker(text: str, unquoted: tuple[re.Pattern[str], ...]) -> tuple[list[Marker], int]:
    match = _BARE.match(text)
    if match:
        handles = re.findall(r"\d+", match.group(0))
        return [Marker(int(handle), "") for handle in handles], match.end()
    match = _QUOTED.match(text)
    if match:
        return [Marker(int(match.group(1)), match.group(2).strip())], match.end()
    for pattern in unquoted:
        match = pattern.match(text)
        if match:
            # Quote marks left on one side only are not part of the words.
            quote = match.group(2).strip().strip(_OPEN + _CLOSE).strip()
            return [Marker(int(match.group(1)), quote)], match.end()
    return [], 0


def _may_become_marker(text: str) -> bool:
    """Whether more text could still make a marker of what is held."""
    if len(text) > MAX_MARKER_CHARS:
        return False
    if _STARTING.fullmatch(text):
        return True
    handle = _STARTED.match(text)
    if handle is None:
        return False
    rest = text[handle.end() :]
    # A handle followed by a letter is a word: "[e2e tests]".
    if rest[:1].isalpha():
        return False
    words = rest[_BEFORE_WORDS.match(rest).end() :]
    if words[:1] and words[0] in _OPEN:
        # Quoted words may hold a bracket of their own: wait for the quote
        # to close.
        return True
    # Without a quote mark the first bracket closes the marker: once it is
    # there, what is held is a marker or it is not.
    return "]" not in rest


def _is_unclosed(text: str) -> bool:
    """A handle opened and never closed: "[E7", "[E7: \"words"."""
    return _STARTED.match(text) is not None and "]" not in text


def _join_text(pieces: list[str | Marker]) -> list[str | Marker]:
    """Neighbouring pieces of text as one."""
    out: list[str | Marker] = []
    for piece in pieces:
        if isinstance(piece, str) and out and isinstance(out[-1], str):
            out[-1] += piece
        elif piece != "":
            out.append(piece)
    return out


# --- Where to read next ------------------------------------------------------------

# After "not found", the model may name sections of the outline to open next.
READ_WORD = "READ"
# How much of a "not found" reply is read for it, and how many sections count.
WANTED_MAX_CHARS = 240
WANTED_MAX_SECTIONS = 3
_SECTION_NUMBER = re.compile(r"\bS\s?(\d{1,3})\b")


def format_section_number(number: int) -> str:
    """A section of the outline, as the model names it."""
    return f"S{number}"


def read_wanted(reply: str, *, sections: int) -> list[int]:
    """The outline numbers (from 1) a "not found" reply asks to read next: the
    first few it names after READ, each once, unknown numbers left out."""
    _, found, after = reply.partition(READ_WORD)
    if not found:
        return []
    wanted: list[int] = []
    for match in _SECTION_NUMBER.finditer(after.splitlines()[0] if after.strip() else ""):
        number = int(match.group(1))
        if 1 <= number <= sections and number not in wanted:
            wanted.append(number)
    return wanted[:WANTED_MAX_SECTIONS]
