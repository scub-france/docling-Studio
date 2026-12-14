"""The reading core (#484): what Ask and Chat share, and Ask unchanged by it.

Ask's rounds and its ranking were moved out of `AskService` so that Chat can
run them over several documents. The move must change nothing for Ask: the
transcripts in `fixtures/ask_transcripts/` were captured before it, at
0.7.5, and every scenario is still compared with them byte for byte: the
events as sent, the prompts each model call received, the thread as stored.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from api.ask import encode_event
from api.schemas import AskThreadResponse
from infra.llm.stub_chat import StubChatModel
from infra.rankers.lexical import LexicalRanker
from persistence import database
from tests.ask_helpers import (
    ANALYSIS,
    BY_RELEVANCE,
    FixedRanker,
    PrintedPages,
    ScriptedChat,
    build_manual,
    seed,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage
    from services.ask_service import AskService

TRANSCRIPTS = Path(__file__).parent / "fixtures" / "ask_transcripts"
# Set to write the transcripts instead of comparing with them. Only for a
# change that is meant to alter what Ask sends: the diff of the files is
# then what the change does, and is reviewed as such.
RECORD = os.environ.get("ASK_TRANSCRIPTS") == "record"

FILTER_QUESTION = "How often should the water filter be replaced?"


class RecordingChat:
    """A chat model as given, keeping what each call was asked."""

    def __init__(self, model: Any) -> None:
        self._model = model
        self.calls: list[dict[str, Any]] = []

    @property
    def model_id(self) -> str:
        return self._model.model_id

    @property
    def remote_provider(self) -> str | None:
        return self._model.remote_provider

    def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        self.calls.append(
            {
                "contextTokens": context_tokens,
                "messages": [{"role": m.role, "content": m.content} for m in messages],
            }
        )
        return self._model.stream(messages, context_tokens=context_tokens)


@pytest.fixture
async def manual(tmp_path, monkeypatch):
    """The manual of the Ask tests, seven sections and a table, with a clock
    that does not move and ids that count: a turn is the same every time."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "reading-core.db"))
    wired = await seed(build_manual(7, with_table=True))
    ids = iter(range(1, 1000))
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID(int=next(ids)))
    monkeypatch.setattr(time, "perf_counter", lambda: 0.0)
    return wired


async def _run_turns(service: AskService, turns: list[dict[str, Any]]) -> str:
    """The frames of each turn as the API sends them, one turn after the
    other. Comment lines tell the turns apart and end the file on one line."""
    frames: list[str] = []
    for number, options in enumerate(turns, start=1):
        frames.append(f": turn {number}\n\n")
        turn = await service.prepare(ANALYSIS, **options)
        frames.extend([encode_event(event) async for event in service.run(turn)])
    return "".join(frames) + ": end\n"


async def _read_stored(service: AskService) -> str:
    thread = AskThreadResponse.from_thread(await service.read_thread(ANALYSIS))
    stored = thread.model_dump(by_alias=True)
    for message in stored["messages"]:
        del message["createdAt"]
    return _to_json(stored)


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def _check(scenario: str, produced: dict[str, str]) -> None:
    for suffix, content in produced.items():
        path = TRANSCRIPTS / f"{scenario}.{suffix}"
        if RECORD:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())
        assert content.encode() == path.read_bytes(), f"{path.name} is no longer what Ask sends"


async def test_ask_with_the_stub_model_sends_what_it_sent_before_the_extraction(manual):
    # An answer with its quote placed on the page, a follow-up (rewritten,
    # ranked twice), a question nothing answers (round after round), then a
    # question inside one section with another one opened by hand.
    chat = RecordingChat(StubChatModel())
    service = manual.service(
        ranker=LexicalRanker(), chat=chat, page_text=PrintedPages(manual.document)
    )

    sent = await _run_turns(
        service,
        [
            {"question": FILTER_QUESTION},
            {"question": "And the compressor?"},
            {"question": "Is the price of the unit said nowhere?"},
            {
                "question": "How long is the compressor covered?",
                "scope_ref": "#/texts/6",
                "also_read": ["#/texts/8"],
            },
        ],
    )

    _check(
        "stub_model",
        {
            "sse": sent,
            "prompts.json": _to_json(chat.calls),
            "thread.json": await _read_stored(service),
        },
    )


async def test_ask_with_a_model_that_strays_sends_what_it_sent_before_the_extraction(manual):
    # What a small model does, scripted: it names where to read next (one
    # section out of the outline's numbers), then quotes words under the
    # wrong handle, a table row, a handle without words, the same quote
    # twice, one word, words the document does not hold, its own sentence
    # and a handle that names nothing.
    chat = RecordingChat(
        ScriptedChat(
            "NOT FOUND\nREAD S6, S99, S5\nThe sections read do not say.",
            "FOUND\n"
            'Before opening it [E6: "Disconnect the power supply"]. '
            'Every six months [E5: "Replace the water filter every six months."], '
            'as the table says [E5: "Water filter | 6 months"]. '
            "It goes to a recycling centre [E5]. "
            'Again [E6: "Disconnect the power supply"], the power [E6: "power"]. '
            'It costs little [E5: "The unit costs nine hundred euros."]. '
            'The unit is handed over somewhere [E5: "The unit is handed over somewhere"]. '
            'Nothing else [E42: "Fix the unit"].',
            "And what about the fins?",
            'FOUND\nWith a brush [E1: "Clean the fins with a brush."].',
        )
    )
    service = manual.service(
        ranker=FixedRanker(BY_RELEVANCE), chat=chat, page_text=PrintedPages(manual.document)
    )

    sent = await _run_turns(service, [{"question": FILTER_QUESTION}, {"question": "And the fins?"}])

    _check(
        "straying_model",
        {
            "sse": sent,
            "prompts.json": _to_json(chat.calls),
            "thread.json": await _read_stored(service),
        },
    )


async def test_ask_without_a_model_sends_what_it_sent_before_the_extraction(manual):
    service = manual.service(ranker=LexicalRanker())

    sent = await _run_turns(
        service,
        [
            {"question": FILTER_QUESTION},
            {"question": "Which parts are covered?", "scope_ref": "#/texts/6"},
        ],
    )

    _check("no_model", {"sse": sent, "thread.json": await _read_stored(service)})
