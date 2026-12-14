"""The models a run can use, and the arms of part C that change the contract.

Models, by name, all behind the product's `ChatModel` port:

    stub                    the product's scripted model (`infra.llm.stub_chat`):
                            the dry-run, no host
    ollama:<model>          the product's Ollama adapter, `--ollama-host`
    llamacpp:<model>        a llama.cpp server (`--llamacpp-url`), OpenAI-
                            compatible route, with a GBNF grammar (arm E only)

No hosted model is wired: calling one is a deviation (PREREGISTRATION.md §9).

The arms of part C that ask the model for another contract wrap the model:
the product's prompt goes in, its marker rule is swapped for the arm's, and
the reply is turned back into the product's marker syntax before the
product's parser reads it. What the server then does is the product's.

    PointerOnly   arm C: passages cut into units shown as [E7.2]; the model
                  writes [E7.2]; the unit named becomes [E7: "its words"]
    PostHoc       arm D: the model writes no marker; each sentence is given
                  to the ranker over the passages and cites the best
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from infra.llm.ollama_chat import OllamaChatModel
from infra.llm.stub_chat import StubChatModel

from chatbench import PARSER_DIR  # noqa: F401
from domain.ask import ChatMessage
from domain.ask_markers import VERDICT_FOUND, VERDICT_NOT_FOUND, find_handle_lines
from domain.sentences import split_units

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

_MARKER_RULE = re.compile(r"^- After each fact[^\n]*\n", re.MULTILINE)
_HANDLE_LINE = re.compile(r"^\[E(\d+)\] (.*)$", re.MULTILINE)
_UNIT_POINTER = re.compile(r"\[\s*E(\d+)\.(\d+)\s*\]")
# Any marker a model may write: [E7], [E7: "…"], [E7.2], [E7, E9].
_ANY_MARKER = re.compile(r"\s*\[\s*[Ee]\d+[^\]]*\]")
_QUOTE_CHARS = 120

POINTER_RULE = (
    "- After each fact, point at the sentence it comes from by its id, as shown before that "
    "sentence: [E7.2]. Write the id only, never the words of the passage.\n"
)
NO_MARKER_RULE = (
    "- Write no marker, handle or id of any kind: the sources are attached afterwards.\n"
)


def build_model(name: str, *, ollama_host: str, llamacpp_url: str | None = None) -> Any:
    """A `ChatModel` by its name in a run's arguments; None for "none"."""
    if name == "none":
        return None
    if name == "stub":
        return StubChatModel()
    if name.startswith("ollama:"):
        return OllamaChatModel(ollama_host, name.split(":", 1)[1])
    if name.startswith("llamacpp:"):
        if not llamacpp_url:
            raise ValueError("llamacpp:<model> needs --llamacpp-url")
        return LlamaCppGrammarModel(llamacpp_url, name.split(":", 1)[1])
    raise ValueError(f"Unknown model {name!r}: stub, ollama:<model>, llamacpp:<model>, none")


def swap_marker_rule(rules: str, rule: str) -> str:
    """The product's rules with its marker rule replaced.

    Raises:
        ValueError: the product's rules no longer hold the line the bench
            replaces: the contract changed, the arm must be looked at again.
    """
    swapped, count = _MARKER_RULE.subn(rule, rules, count=1)
    if count != 1:
        raise ValueError("The product's marker rule was not found in its rules")
    return swapped


def _clip_words(text: str) -> str:
    """Words of a unit a marker can carry: no quote or bracket, cut at a word."""
    clean = text.replace('"', " ").replace("]", " ").replace("[", " ")
    clean = " ".join(clean.split())
    if len(clean) <= _QUOTE_CHARS:
        return clean
    head = clean[:_QUOTE_CHARS]
    return head[: head.rfind(" ")] if " " in head else head


def cut_into_units(prompt: str) -> tuple[str, dict[tuple[int, int], str]]:
    """The prompt with each passage shown as its units, `[E7.1] …` one a
    line, and the text of each unit by (handle, unit)."""
    units: dict[tuple[int, int], str] = {}

    def show(match: re.Match[str]) -> str:
        handle, text = int(match.group(1)), match.group(2)
        lines = []
        for k, unit in enumerate(split_units(text, "text"), start=1):
            units[(handle, k)] = unit.text
            lines.append(f"[E{handle}.{k}] {unit.text}")
        return "\n".join(lines) or match.group(0)

    return _HANDLE_LINE.sub(show, prompt), units


def materialise_pointers(reply: str, units: dict[tuple[int, int], str]) -> tuple[str, int, int]:
    """Each `[E7.2]` of a reply as the product's `[E7: "its words"]`; an id
    that names no unit cites nothing. Returns the reply, the pointers seen,
    and those that named nothing."""
    seen = invalid = 0

    def turn(match: re.Match[str]) -> str:
        nonlocal seen, invalid
        seen += 1
        key = (int(match.group(1)), int(match.group(2)))
        if key not in units:
            invalid += 1
            return ""
        return f'[E{key[0]}: "{_clip_words(units[key])}"]'

    return _UNIT_POINTER.sub(turn, reply), seen, invalid


@dataclass
class ArmCounters:
    replies: int = 0
    pointers: int = 0
    invalid_pointers: int = 0
    attributed: int = 0
    notes: list[str] = field(default_factory=list)


async def _collect(model: Any, messages: list[ChatMessage], context_tokens: int | None) -> str:
    return "".join([piece async for piece in model.stream(messages, context_tokens=context_tokens)])


class PointerOnlyModel:
    """Arm C: sentence ids in the context, a pointer only in the reply."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.counters = ArmCounters()

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    @property
    def remote_provider(self) -> str | None:
        return self._inner.remote_provider

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        if not find_handle_lines(messages[-1].content):
            # Not an answer (a rewrite): the product's contract, untouched.
            async for piece in self._inner.stream(messages, context_tokens=context_tokens):
                yield piece
            return
        prompt, units = cut_into_units(messages[-1].content)
        asked = [
            ChatMessage(messages[0].role, swap_marker_rule(messages[0].content, POINTER_RULE)),
            *messages[1:-1],
            ChatMessage(messages[-1].role, prompt),
        ]
        reply = await _collect(self._inner, asked, context_tokens)
        turned, seen, invalid = materialise_pointers(reply, units)
        self.counters.replies += 1
        self.counters.pointers += seen
        self.counters.invalid_pointers += invalid
        yield turned


def attribute_post_hoc(reply: str, passages: dict[int, str], ranker: Any) -> tuple[str, int]:
    """Arm D: the reply with any marker removed, then each sentence after the
    verdict line given the handle of the passage the ranker puts first."""
    head, _, body = reply.partition("\n")
    if head.strip() != VERDICT_FOUND or not passages:
        return reply, 0
    body = _ANY_MARKER.sub("", body)
    handles = sorted(passages)
    texts = [passages[h] for h in handles]
    pieces, attributed, last = [], 0, 0
    for unit in split_units(body, "text"):
        scores = ranker.rank(unit.text, texts).scores
        best = handles[max(range(len(scores)), key=scores.__getitem__)]
        pieces.append(body[last : unit.end] + f" [E{best}]")
        last = unit.end
        attributed += 1
    pieces.append(body[last:])
    return f"{head}\n{''.join(pieces)}", attributed


class PostHocModel:
    """Arm D: no marker from the model; the server attributes afterwards."""

    def __init__(self, inner: Any, ranker: Any) -> None:
        self._inner = inner
        self._ranker = ranker
        self.counters = ArmCounters()

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    @property
    def remote_provider(self) -> str | None:
        return self._inner.remote_provider

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        handles = dict(find_handle_lines(messages[-1].content))
        if not handles:
            async for piece in self._inner.stream(messages, context_tokens=context_tokens):
                yield piece
            return
        asked = [
            ChatMessage(messages[0].role, swap_marker_rule(messages[0].content, NO_MARKER_RULE)),
            *messages[1:],
        ]
        reply = await _collect(self._inner, asked, context_tokens)
        attributed_reply, attributed = await asyncio.to_thread(
            attribute_post_hoc, reply, handles, self._ranker
        )
        self.counters.replies += 1
        self.counters.attributed += attributed
        yield attributed_reply


class PointerStub:
    """The dry run's model for arm C: the product's stub knows only `[E7]`
    lines, so this one answers in the arm's contract, with the first unit
    of the prompt: `FOUND`, its text, `[E1.1]`. Never a model for readers."""

    model_id = "stub-pointer"
    remote_provider = None

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        first = re.search(r"^\[E(\d+)\.(\d+)\] (.*)$", messages[-1].content, re.MULTILINE)
        if first is None:
            yield messages[-1].content.rsplit("Question:", 1)[-1].strip()
            return
        yield f"{VERDICT_FOUND}\n{first.group(3)} [E{first.group(1)}.{first.group(2)}]"


def build_grammar(handles: list[int]) -> str:
    """A GBNF that lets only well-formed markers naming existing handles be
    written, after a verdict line (arm E)."""
    handle = " | ".join(f'"{h}"' for h in sorted(set(handles))) or '"1"'
    return "\n".join(
        [
            "root ::= found | notfound",
            f'found ::= "{VERDICT_FOUND}\\n" piece+',
            "piece ::= text | marker",
            r"text ::= [^\[]+",
            r'marker ::= "[E" handle ( ": \"" words "\"" )? "]"',
            r'words ::= [^"\]\n]+',
            f"handle ::= {handle}",
            rf'notfound ::= "{VERDICT_NOT_FOUND}\n" [^\[]*',
        ]
    )


class LlamaCppGrammarModel:
    """Arm E: a llama.cpp server, OpenAI-compatible route, the reply under a
    grammar built from the handles of the prompt. Not streamed: the reply
    comes whole."""

    def __init__(self, base_url: str, model_id: str, *, max_tokens: int = 700) -> None:
        self._url = base_url.rstrip("/") + "/v1/chat/completions"
        self._model_id = model_id
        self._max_tokens = max_tokens

    @property
    def model_id(self) -> str:
        return f"llamacpp:{self._model_id}"

    @property
    def remote_provider(self) -> str | None:
        return None

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        import httpx

        handles = [h for h, _ in find_handle_lines(messages[-1].content)]
        body: dict[str, Any] = {
            "model": self._model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "stream": False,
        }
        if handles:
            body["grammar"] = build_grammar(handles)
        async with httpx.AsyncClient(timeout=300) as client:
            response = await client.post(self._url, content=json.dumps(body))
            response.raise_for_status()
        yield response.json()["choices"][0]["message"]["content"]
