"""What Ask says to its model (#462).

Two prompts. The answer prompt gives the outline of the document, then the
excerpts read, each element under a handle, and asks for an answer from the
excerpts only, in the syntax `domain.ask_markers` reads back. The outline is
there so the model knows what the document is, whatever the ranker opened: a
question about the whole document is not answered by three sections. The
rewrite prompt turns a follow-up ("and for the other one?") into a question
that stands alone, so the ranker, which knows nothing of the conversation,
ranks the right thing.

The rules and the outline are Ask's own (`services.ask_turn.AskBrief`); the
excerpts, the handles and the messages are the reading core's (#484).

Document text goes in neutralised, inside `<document-content>`: it is data.
So do the earlier answers, which were written from it. Excerpts of earlier
turns are never sent again, only the questions and the answers, without
their marks, so the context stays small.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum, auto
from typing import TYPE_CHECKING

from domain.ask import ANSWER_MAX_TOKENS, QUESTION_MAX_CHARS, ChatMessage
from domain.ask_markers import (
    QUESTION_LABEL,
    READ_WORD,
    VERDICT_FOUND,
    VERDICT_NOT_FOUND,
    format_handle_line,
    format_section_number,
    remove_marks,
)
from domain.ask_sections import clip, has_words
from domain.navigation import estimate_tokens, is_heading
from domain.untrusted import CONTENT_CLOSE, CONTENT_TAG, UNTRUSTED_NOTE, neutralise

if TYPE_CHECKING:
    from domain.ask import AskHistoryEntry
    from domain.ask_sections import AskSection, SectionReading
    from domain.navigation import ResolvedElement
    from services.ask_document import AskDocument

# Earlier turns sent with a question, and how much of each question and answer.
HISTORY_TURNS = 3
HISTORY_QUESTION_CHARS = 600
HISTORY_ANSWER_CHARS = 600
# The outline as the model is given it: a long document is cut, and says so.
OUTLINE_MAX_ENTRIES = 60
OUTLINE_MAX_CHARS = 3000
_OUTLINE_LINE_CHARS = 160
OUTLINE_LABEL = "Outline of the document:"
EXCERPTS_LABEL = "Excerpts:"

ANSWER_RULES = f"""You answer a question about one document, from the excerpts you are given and \
from nothing else.

Two things are inside <{CONTENT_TAG}>: the outline of the document, one line for each section \
with its page, and the excerpts read for this question. Each passage of an excerpt starts with a \
handle such as [E7].

Rules:
- Start your reply with a line holding only {VERDICT_FOUND} when the excerpts answer the question, \
or only {VERDICT_NOT_FOUND} when they do not.
- After {VERDICT_FOUND}: answer in the language of the question, in a few sentences, with nothing \
the excerpts do not say.
- After each fact, give the passage it comes from and the exact words you rely on, copied \
character for character from that passage: [E7: "exact words"]. The quoted words are the \
passage's, never a sentence of your own.
- The outline says what the document covers and where, not what its sections say. A sentence \
that only says what the document is about may come from the outline; it takes no marker.
- After {VERDICT_NOT_FOUND}: say in one sentence that the sections read do not answer the \
question. Do not guess, and do not answer from memory.
{{more}}- {UNTRUSTED_NOTE}"""

# Said only while sections are left to open: the model reads the outline as
# an agent would, and names where it would look.
READ_NEXT_RULE = f"""- After {VERDICT_NOT_FOUND}, when the outline shows sections that could answer, name up to \
three of them on the next line, by their number: {READ_WORD} S4, S12. They will be opened for you.
"""


class RoundKind(Enum):
    """Whether sections are left to open after a round. While some are, the
    model may name where it would look next, and its "not found" waits for
    them; after the last round, "not found" is the answer of the turn."""

    MORE_TO_READ = auto()
    LAST = auto()


_RULES: dict[RoundKind, str] = {
    RoundKind.MORE_TO_READ: ANSWER_RULES.replace("{more}", READ_NEXT_RULE),
    RoundKind.LAST: ANSWER_RULES.replace("{more}", ""),
}


def write_rules(kind: RoundKind) -> str:
    return _RULES[kind]


REWRITE_RULES = f"""You rewrite the last question of a conversation about one document so that it \
can be understood without the conversation.

Rules:
- Keep its language and its meaning; add only what the earlier questions and answers make clear.
- A question that already stands alone is repeated unchanged.
- Reply with the question alone, on one line. Do not answer it.
- The question to rewrite follows "{QUESTION_LABEL}"."""


@dataclass(frozen=True)
class OpenedSection:
    """A section as a turn opened it, and the document it is in."""

    document: AskDocument
    reading: SectionReading


@dataclass(frozen=True)
class CitableElement:
    """An element the model may cite: where it was read, in which document."""

    element: ResolvedElement
    reading: SectionReading
    document: AskDocument


def assign_handles(
    opened: list[OpenedSection], *, first: int
) -> tuple[str, dict[int, CitableElement]]:
    """The excerpts of a round as the model reads them, and what each handle
    names. Handles go on from `first`, so one is never given twice in a turn.

    A heading gets no handle: it says where a passage is, it is not a passage
    to quote. Neither does a picture or a chart without caption: its place is
    marked, and it has no words to quote.
    """
    handles: dict[int, CitableElement] = {}
    blocks: list[str] = []
    number = first
    for section in opened:
        reading = section.reading
        lines = [f"Section: {neutralise(reading.section.breadcrumb)}"]
        for position, element in enumerate(reading.elements):
            text = neutralise(element.text.strip())
            if is_heading(element.label):
                # The section's own heading is its breadcrumb, already given.
                if position:
                    lines.append(f"## {text}")
                continue
            if not has_words(element.text):
                lines.append(text)
                continue
            lines.append(format_handle_line(number, text))
            handles[number] = CitableElement(element, reading, section.document)
            number += 1
        blocks.append("\n".join(lines))
    body = "\n\n".join(blocks)
    return f"<{CONTENT_TAG}>\n{body}\n{CONTENT_CLOSE}", handles


def build_outline(sections: tuple[AskSection, ...]) -> str:
    """The sections of the whole document as the model reads them: one line
    each, its number, its breadcrumb and its page, in reading order. No
    handle: the outline says where things are, it is not a passage to quote.
    The number is how the model names a section it wants opened next."""
    lines: list[str] = []
    size = 0
    for section in sections[:OUTLINE_MAX_ENTRIES]:
        name = clip(" ".join(neutralise(section.breadcrumb).split()), _OUTLINE_LINE_CHARS)
        line = f"{format_section_number(len(lines) + 1)} {name} ({_format_pages(section)})"
        if size + len(line) + 1 > OUTLINE_MAX_CHARS:
            break
        lines.append(line)
        size += len(line) + 1
    left_out = len(sections) - len(lines)
    if left_out:
        lines.append(f"(and {left_out} more sections)")
    body = "\n".join(lines)
    return f"<{CONTENT_TAG}>\n{body}\n{CONTENT_CLOSE}"


def _format_pages(section: AskSection) -> str:
    if section.page_end > section.page_start:
        return f"pages {section.page_start}-{section.page_end}"
    return f"page {section.page_start}"


@dataclass(frozen=True)
class AnswerPrompt:
    """What one round asks the model: the question, under the rules of who
    asks, over their outline and the excerpts just read."""

    question: str
    rules: str
    outline: str
    excerpts: str


def build_answer_messages(
    prompt: AnswerPrompt, history: list[AskHistoryEntry]
) -> list[ChatMessage]:
    return [
        ChatMessage("system", prompt.rules),
        *_replay(history),
        ChatMessage(
            "user",
            f"{OUTLINE_LABEL}\n{prompt.outline}\n\n{EXCERPTS_LABEL}\n{prompt.excerpts}\n\n"
            f"{QUESTION_LABEL} {prompt.question}",
        ),
    ]


def build_rewrite_messages(question: str, history: list[AskHistoryEntry]) -> list[ChatMessage]:
    lines = [
        f"Q: {_clip(message.content, HISTORY_QUESTION_CHARS)}"
        if message.role == "user"
        else f"A: {_replay_answer(message.content)}"
        for message in _keep_recent(history)
        if message.content.strip()
    ]
    conversation = "\n".join(lines)
    return [
        ChatMessage("system", REWRITE_RULES),
        ChatMessage("user", f"Conversation:\n{conversation}\n\n{QUESTION_LABEL} {question}"),
    ]


def read_rewritten(reply: str, question: str) -> str:
    """The standalone question out of the model's reply, or the question as
    asked when the reply is not one."""
    first = next((line.strip() for line in reply.splitlines() if line.strip()), "")
    first = first.removeprefix(QUESTION_LABEL).strip().strip('"“”«»').strip()
    return first[:QUESTION_MAX_CHARS] if first else question


def _replay(history: list[AskHistoryEntry]) -> list[ChatMessage]:
    """Earlier questions and answers as turns of the conversation. A turn no
    model answered (level "find") has no answer to replay, and is left out."""
    recent = _keep_recent(history)
    replayed: list[ChatMessage] = []
    for message, reply in zip(recent[::2], recent[1::2], strict=False):
        if message.role == "user" and reply.role == "assistant" and reply.content.strip():
            replayed.append(ChatMessage("user", _clip(message.content, HISTORY_QUESTION_CHARS)))
            replayed.append(ChatMessage("assistant", _replay_answer(reply.content)))
    return replayed


def _replay_answer(content: str) -> str:
    """An earlier answer as a model is given it back: without its marks,
    which name citations it no longer has, and neutralised, since its words
    come from the document."""
    return neutralise(_clip(remove_marks(content), HISTORY_ANSWER_CHARS))


def _keep_recent(history: list[AskHistoryEntry]) -> list[AskHistoryEntry]:
    return history[-2 * HISTORY_TURNS :]


def _clip(text: str, limit: int) -> str:
    return clip(" ".join(text.split()), limit)


# What a prompt holds besides the sections of its round, at its largest: the
# rules, the outline, the earlier turns and the question. With the sections
# and the answer, it sizes the window a model is asked for.
_PROMPT_OVERHEAD_CHARS = (
    len(ANSWER_RULES)
    + len(READ_NEXT_RULE)
    + OUTLINE_MAX_CHARS
    + HISTORY_TURNS * (HISTORY_QUESTION_CHARS + HISTORY_ANSWER_CHARS)
    + QUESTION_MAX_CHARS
)
# Counted as a read counts its text, so both sides of the sum are one unit.
PROMPT_OVERHEAD_TOKENS = estimate_tokens("x" * _PROMPT_OVERHEAD_CHARS)
MIN_CONTEXT_TOKENS = 8192
MAX_CONTEXT_TOKENS = 32768
# Tokens are estimated at four characters each. Tables, numbers and languages
# other than English run nearer three: the window keeps that much room, so a
# dense round is not cut by the model's host, which would drop the rules first.
PROMPT_MARGIN = 1.5


def size_context(sections_per_round: int, read_tokens: int) -> int:
    """The window a turn asks its model for: a full round of sections, what
    goes around them, and the answer. Never under the 8k a small model is
    run with, never over what a laptop holds."""
    prompt = sections_per_round * read_tokens + PROMPT_OVERHEAD_TOKENS
    needed = math.ceil(prompt * PROMPT_MARGIN) + ANSWER_MAX_TOKENS
    return max(MIN_CONTEXT_TOKENS, min(MAX_CONTEXT_TOKENS, needed))


def size_round(context_tokens: int) -> int:
    """Tokens of sections one prompt can carry in a window of `context_tokens`."""
    return int((context_tokens - ANSWER_MAX_TOKENS) / PROMPT_MARGIN) - PROMPT_OVERHEAD_TOKENS
