"""What Ask says to its model (#462).

Two prompts. The answer prompt gives the excerpts read, each element under a
handle, and asks for an answer from them only, in the syntax
`domain.ask_markers` reads back. The rewrite prompt turns a follow-up ("and
for the other one?") into a question that stands alone, so the ranker, which
knows nothing of the conversation, ranks the right thing.

Document text goes in neutralised, inside `<document-content>`: it is data.
Excerpts of earlier turns are never sent again, only the questions and the
answers, so the context stays small.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask import ChatMessage
from domain.ask_markers import (
    QUESTION_LABEL,
    VERDICT_FOUND,
    VERDICT_NOT_FOUND,
    format_handle_line,
)
from domain.navigation import is_heading
from domain.untrusted import CONTENT_CLOSE, CONTENT_TAG, UNTRUSTED_NOTE, neutralise

if TYPE_CHECKING:
    from domain.ask import AskMessage
    from domain.ask_sections import SectionReading
    from domain.navigation import ResolvedElement

# Earlier turns sent with a question, and how much of each answer.
HISTORY_TURNS = 3
HISTORY_ANSWER_CHARS = 600

ANSWER_RULES = f"""You answer a question about one document, from the excerpts you are given and \
from nothing else.

The excerpts are inside <{CONTENT_TAG}>. Each passage starts with a handle such as [E7].

Rules:
- Start your reply with a line holding only {VERDICT_FOUND} when the excerpts answer the question, \
or only {VERDICT_NOT_FOUND} when they do not.
- After {VERDICT_FOUND}: answer in the language of the question, in a few sentences, with nothing \
the excerpts do not say.
- After each fact, give the passage it comes from and the exact words you rely on, copied \
character for character from that passage: [E7: "exact words"].
- After {VERDICT_NOT_FOUND}: say in one sentence that the sections read do not answer the \
question. Do not guess, and do not answer from memory.
- {UNTRUSTED_NOTE}"""

REWRITE_RULES = f"""You rewrite the last question of a conversation about one document so that it \
can be understood without the conversation.

Rules:
- Keep its language and its meaning; add only what the earlier questions and answers make clear.
- A question that already stands alone is repeated unchanged.
- Reply with the question alone, on one line. Do not answer it.
- The question to rewrite follows "{QUESTION_LABEL}"."""


@dataclass(frozen=True)
class CitableElement:
    """An element the model may cite, and the section it was read in."""

    element: ResolvedElement
    reading: SectionReading


def assign_handles(
    readings: list[SectionReading], *, first: int
) -> tuple[str, dict[int, CitableElement]]:
    """The excerpts of a round as the model reads them, and what each handle
    names. Handles go on from `first`, so one is never given twice in a turn.

    A heading gets no handle: it says where a passage is, it is not a passage
    to quote.
    """
    handles: dict[int, CitableElement] = {}
    blocks: list[str] = []
    number = first
    for reading in readings:
        lines = [f"Section: {neutralise(reading.section.breadcrumb)}"]
        for position, element in enumerate(reading.elements):
            text = neutralise(element.text.strip())
            if is_heading(element.label):
                # The section's own heading is its breadcrumb, already given.
                if position:
                    lines.append(f"## {text}")
                continue
            lines.append(format_handle_line(number, text))
            handles[number] = CitableElement(element=element, reading=reading)
            number += 1
        blocks.append("\n".join(lines))
    body = "\n\n".join(blocks)
    return f"<{CONTENT_TAG}>\n{body}\n{CONTENT_CLOSE}", handles


def build_answer_messages(
    question: str, excerpts: str, history: list[AskMessage]
) -> list[ChatMessage]:
    return [
        ChatMessage("system", ANSWER_RULES),
        *_replay(history),
        ChatMessage("user", f"{excerpts}\n\n{QUESTION_LABEL} {question}"),
    ]


def build_rewrite_messages(question: str, history: list[AskMessage]) -> list[ChatMessage]:
    lines = [
        f"{'Q' if message.role == 'user' else 'A'}: {_clip(message.content)}"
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
    return first[:2000] if first else question


def _replay(history: list[AskMessage]) -> list[ChatMessage]:
    """Earlier questions and answers as turns of the conversation. A turn no
    model answered (level "find") has no answer to replay, and is left out."""
    recent = _keep_recent(history)
    replayed: list[ChatMessage] = []
    for message, reply in zip(recent[::2], recent[1::2], strict=False):
        if message.role == "user" and reply.role == "assistant" and reply.content.strip():
            replayed.append(ChatMessage("user", message.content))
            replayed.append(ChatMessage("assistant", _clip(reply.content)))
    return replayed


def _keep_recent(history: list[AskMessage]) -> list[AskMessage]:
    return history[-2 * HISTORY_TURNS :]


def _clip(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= HISTORY_ANSWER_CHARS:
        return text
    return text[:HISTORY_ANSWER_CHARS].rstrip() + "…"
