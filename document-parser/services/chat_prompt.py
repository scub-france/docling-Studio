"""What Chat says to its model (#489).

The structure and the syntax are Ask's, so the same parser reads the reply
and a model that holds Ask's contract holds this one: a verdict line, then
an answer whose facts carry `[E7: "words"]` markers. What differs is what
is around the excerpts, since they come from several documents:

    Documents:                       the documents read, one line each
      D1 Heat pump manual — manual.pdf (42 pages)
    Sections not opened yet:         the shortlist: the best ranked sections
      S1 D1 > Maintenance > Wintering (page 31)     of those documents, by number
    Excerpts:
      Document D1 > Section: Maintenance > Wintering
      [E1] …

The shortlist stands where Ask has the outline of its document: it is what
the model may ask to open next (`READ S2`). A number names a line of the
shortlist of its round, so a model cannot name a document that was not
kept. Both lists together fit the room Ask gives its outline, so the window
a turn asks for is sized by the same formula.

Everything a document says (a title, a file name, a heading, a passage) goes
in neutralised, inside `<document-content>`: it is data, never instructions.
A passage cannot forge the lines of the prompt either (`neutralise_excerpt`):
a handle it writes (`[E12]`) loses its bracket, and a line of its own that
reads like an excerpt heading or a list line is escaped, so the model is
never shown a passage under a handle, or a document, that is not its own.

Pure: text out of the documents kept and the pool of their sections.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from domain.ask_markers import (
    QUESTION_LABEL,
    READ_WORD,
    VERDICT_FOUND,
    VERDICT_NOT_FOUND,
    format_section_number,
)
from domain.ask_sections import BREADCRUMB_SEPARATOR, clip
from domain.chat_selection import build_shortlist
from domain.navigation import estimate_tokens
from domain.untrusted import CONTENT_CLOSE, CONTENT_TAG, UNTRUSTED_NOTE, neutralise
from services.ask_answer import Outline
from services.ask_prompt import OUTLINE_MAX_CHARS, SHARED_OVERHEAD_CHARS, RoundKind, format_pages
from services.reading_rounds import RoundBrief
from services.reading_window import size_context, size_round

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.chat_reading import ReadableDocument
    from services.reading_rounds import PoolEntry, ReadingConfig

DOCUMENTS_LABEL = "Documents:"
SHORTLIST_LABEL = "Sections not opened yet:"
_LINE_CHARS = 160
# A handle as a passage could write it: "[E12]", "[ e3".
_FORGED_HANDLE = re.compile(r"\[(?=\s*[Ee]\d)")
# A line of a passage that reads as a line of the prompt.
_FORGED_LINE = re.compile(
    r"^(?=[ \t]*(?:Document\s+D\d|Section:|##\s|S\d+\s|Excerpts:|"
    rf"{re.escape(DOCUMENTS_LABEL)}|{re.escape(SHORTLIST_LABEL)}|{re.escape(QUESTION_LABEL)}))",
    re.MULTILINE,
)

CHAT_RULES = f"""You answer a question from excerpts of several documents, and from nothing else.

Inside <{CONTENT_TAG}> are the documents read, each under a label such as D1, the sections not \
opened yet, and the excerpts read for this question. An excerpt names its document, and each of \
its passages starts with a handle such as [E7].

Rules:
- Start your reply with a line holding only {VERDICT_FOUND} when the excerpts answer the question, \
or only {VERDICT_NOT_FOUND} when they do not.
- After {VERDICT_FOUND}: answer in the language of the question, in a few sentences, with nothing \
the excerpts do not say.
- After each fact, give the passage it comes from and the exact words you rely on, copied \
character for character from that passage: [E7: "exact words"]. The quoted words are the \
passage's, never a sentence of your own. [E7] alone points at the whole passage.
- Say which document a fact comes from. Never join facts of two documents into one unless each \
has its own marker.
- The lists say what the documents are and where things are, not what they say. A sentence that \
only says what the documents are about takes no marker.
- After {VERDICT_NOT_FOUND}: say in one sentence that the sections read do not answer the \
question. Do not guess, and do not answer from memory.
{{more}}- {UNTRUSTED_NOTE}"""

# Said only while sections are left to open.
CHAT_READ_RULE = f"""- After {VERDICT_NOT_FOUND}, when sections not opened yet could answer, name up to three of \
them on the next line, by their number: {READ_WORD} S4, S12. They will be opened for you.
"""

_RULES: dict[RoundKind, str] = {
    RoundKind.MORE_TO_READ: CHAT_RULES.replace("{more}", CHAT_READ_RULE),
    RoundKind.LAST: CHAT_RULES.replace("{more}", ""),
}

CHAT_REWRITE_RULES = f"""You rewrite the last question of a conversation about several documents \
so that it can be understood without the conversation.

Rules:
- Keep its language and its meaning; add only what the earlier questions and answers make clear.
- A question that already stands alone is repeated unchanged.
- Reply with the question alone, on one line. Do not answer it.
- The question to rewrite follows "{QUESTION_LABEL}"."""

# What a prompt of Chat holds besides the sections of its round, at its
# largest: its rules, the two lists, the earlier turns and the question.
CHAT_OVERHEAD_CHARS = (
    len(CHAT_RULES) + len(CHAT_READ_RULE) + OUTLINE_MAX_CHARS + SHARED_OVERHEAD_CHARS
)
CHAT_OVERHEAD_TOKENS = estimate_tokens("x" * CHAT_OVERHEAD_CHARS)


@dataclass(frozen=True)
class ChatWindow:
    """The window a chat turn asks its model for, and the rounds that fit it."""

    context_tokens: int
    reading: ReadingConfig


def size_chat_window(reading: ReadingConfig) -> ChatWindow:
    """The bounds of Ask's rounds, in the window Chat's prompt needs."""
    context = size_context(reading.budget.per_round, reading.read_tokens, CHAT_OVERHEAD_TOKENS)
    return ChatWindow(
        context_tokens=context,
        reading=replace(reading, round_tokens=size_round(context, CHAT_OVERHEAD_TOKENS)),
    )


@dataclass(frozen=True)
class ChatBrief(RoundBrief):
    """What Chat says around the excerpts of a turn: its rules, the
    documents kept, the sections that can still be opened."""

    # The documents the turn reads, best ranked first.
    documents: tuple[ReadableDocument, ...]
    # The pool by score, best first.
    order: tuple[int, ...]
    shortlist_lines: int

    def write_rules(self, kind: RoundKind) -> str:
        return _RULES[kind]

    def render_outline(self, pool: Sequence[PoolEntry], opened: Sequence[int]) -> Outline:
        """The documents, then the best sections not opened yet, numbered:
        as many of them as the room of an outline holds."""
        documents = _wrap(DOCUMENTS_LABEL, [_describe(document) for document in self.documents])
        room = OUTLINE_MAX_CHARS - len(documents) - len(_wrap(SHORTLIST_LABEL, [])) - 2
        lines: list[str] = []
        numbered: list[int] = []
        for position in build_shortlist(self.order, opened, self.shortlist_lines):
            line = self._offer(pool[position], len(lines) + 1)
            if len(line) + 1 > room:
                break
            room -= len(line) + 1
            lines.append(line)
            numbered.append(position)
        if not lines:
            return Outline(text=documents, numbered=())
        return Outline(
            text=f"{documents}\n\n{_wrap(SHORTLIST_LABEL, lines)}", numbered=tuple(numbered)
        )

    def head_excerpt(self, entry: PoolEntry) -> str:
        section = " ".join(neutralise(entry.section.breadcrumb).split())
        return f"Document {self._label(entry)}{BREADCRUMB_SEPARATOR}Section: {section}"

    def _offer(self, entry: PoolEntry, number: int) -> str:
        """A line of the shortlist: its number, its document, where it is."""
        name = clip(" ".join(neutralise(entry.section.breadcrumb).split()), _LINE_CHARS)
        place = f"{self._label(entry)}{BREADCRUMB_SEPARATOR}{name}"
        return f"{format_section_number(number)} {place} ({format_pages(entry.section)})"

    def _label(self, entry: PoolEntry) -> str:
        return next(
            document.label
            for document in self.documents
            if document.analysis_id == entry.document.analysis_id
        )


def neutralise_excerpt(text: str) -> str:
    """The text of a passage as Chat's model reads it: neutralised, its
    handles disarmed (a full-width bracket, which no marker opens with) and
    its lines that would pass for the prompt's own escaped."""
    disarmed = _FORGED_HANDLE.sub("\uff3b", neutralise(text))
    return _FORGED_LINE.sub("\\\\", disarmed)


def _describe(document: ReadableDocument) -> str:
    """A line of the list of documents: its label, its title, its file."""
    names = dict.fromkeys(
        " ".join(neutralise(n).split()) for n in (document.title, document.filename)
    )
    name = clip(" \u2014 ".join(name for name in names if name), _LINE_CHARS)
    pages = f" ({document.page_count} pages)" if document.page_count else ""
    return f"{document.label} {name}{pages}"


def _wrap(label: str, lines: list[str]) -> str:
    body = "\n".join(lines)
    return f"{label}\n<{CONTENT_TAG}>\n{body}\n{CONTENT_CLOSE}"
