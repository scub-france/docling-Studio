"""Chat (#487 to #490): the golden event streams, the contract the client is
built against (docs/design/chat-tab.md §12.2).

`fixtures/chat_sse/<scenario>.sse` is the body of `GET …/events` for one
turn, byte for byte; `<scenario>.view.json` is the turn those events build,
as `GET /api/chat/conversations/{id}` returns it. The pipeline runs over the
manual of the e2e suites with the lexical ranker, a clock that moves 250 ms
each time it is read, and ids that count: it writes the same bytes every time.
`find_library` is asked over a library of eleven readable documents, of
which a turn keeps three (`CHAT_DOCUMENTS_PER_TURN=3`).

The scenarios a model answers are written by the stub chat model
(`infra/llm/stub_chat.py`), which a word of the question drives:
`answer_two_documents` cites the contract word for word and the warranty by
its handle alone; `not_found_two_rounds` says twice that the excerpts do not
answer, and asks in between for the section the second round opens first;
`failed_model` loses its model after the first sentence;
`cancelled_answer` is stopped two words into its second sentence;
`mismatch_and_figures` is an answer to doubt three ways, on a page Docling
scored low: words the passage does not hold, a figure it does not hold, a
sentence that cites nothing.

Three things are held equal to the files: what the pipeline sends, what
applying those events one by one to a new turn gives, and what is read back
from the database once the turn is over. Every citation says where it stands
against its document (`anchorState`, #493): `current` in an event, and in a
conversation read while nothing has moved, which is the case of these files.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest

from api.chat_event_schemas import encode_record
from api.chat_schemas import TurnResponse
from domain.chat import ChatTurn
from domain.chat_events import AnswerDelta, TurnCancelled, TurnCompleted, TurnFailed
from domain.perimeter import Perimeter
from infra.llm.stub_chat import StubChatModel
from persistence import database
from persistence.database import get_connection
from services.chat_documents import SelectionConfig
from tests.chat_answers import HeldChat
from tests.chat_helpers import IN_MANUAL, TURN_1, ChatRig, build_chat
from tests.chat_library import (
    BLANK,
    FILTER_QUESTION,
    MANUAL_ANALYSIS,
    GatedRanker,
    seed_library,
)
from tests.chat_shelf import CONTRACT, CONTRATS, WARRANTY, fill_shelf, tag
from tests.test_chat_api import CONVERSATIONS, Served

FIXTURES = Path(__file__).parent / "fixtures" / "chat_sse"
# Set to write the files instead of comparing with them. Only for a change
# meant to alter what Chat sends: the diff of the files is then what the
# change does, and is reviewed as such.
RECORD = os.environ.get("CHAT_FIXTURES") == "record"
TERMINAL = (TurnCompleted, TurnFailed, TurnCancelled)
# The manual, the warranty and the contract each speak of part of it.
LIBRARY_QUESTION = "How long is the compressor covered, and which notice ends the contract?"
# The warranty and the contract each answer half of it.
TWO_DOCUMENTS_QUESTION = "Is frost damage excluded, and which notice ends the contract?"
# The stub says the excerpts do not answer, and asks for the second section
# it is offered: "4 Safety", which ranks last.
NOT_FOUND_QUESTION = "Is a heat exchanger named nowhere? Try S2."
# The stub gives words no passage holds, states a figure of its own, and
# ends on a sentence that cites nothing.
DOUBTFUL_QUESTION = "How often should the water filter be replaced? doubtful"
# What Docling thought of the first page of the manual: its OCR is under "good".
LOW_OCR = {
    "pages": [
        {"page_number": 1, "parse": 0.95, "layout": 0.9, "ocr": 0.62, "table": None, "blocks": []}
    ]
}
# Where the answer over two documents is held, then stopped: two words into
# its second sentence.
HELD_AT = "Frost damage "
# The stub fails after its first sentence.
FAILED_QUESTION = "How often should the water filter be replaced, unplugged?"


@pytest.fixture
async def library(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "golden.db"))
    await seed_library()


async def _ask(rig: ChatRig, perimeter: Perimeter, question: str = FILTER_QUESTION) -> str:
    conversation_id = (await rig.service.create(perimeter, None)).conversation.id
    await rig.service.ask(conversation_id, TURN_1, question)
    return conversation_id


async def _play_one_document(rig: ChatRig) -> str:
    """A turn over the manual, to its end."""
    return await _ask(rig, IN_MANUAL)


async def _play_nothing_readable(rig: ChatRig) -> str:
    """A turn over a scan without a text layer: it fails, and says why."""
    return await _ask(rig, Perimeter("document", document_id=BLANK))


async def _play_cancelled(rig: ChatRig) -> str:
    """A turn stopped while it ranks: after it said which document it reads."""
    conversation_id = await _ask(rig, IN_MANUAL)
    stream = await rig.runner.subscribe(TURN_1)
    for _ in range(2):
        await asyncio.wait_for(anext(stream), 10)
    await rig.runner.cancel(TURN_1)
    return conversation_id


async def _play_cancelled_answer(rig: ChatRig) -> str:
    """An answer stopped while it is written: its first sentence is cited,
    its second is two words long."""
    conversation_id = await _play_answer_two_documents(rig)
    stream = await rig.runner.subscribe(TURN_1)
    async for record in stream:
        if isinstance(record.event, AnswerDelta) and record.event.text == HELD_AT.split()[-1] + " ":
            break
    await rig.runner.cancel(TURN_1)
    return conversation_id


async def _play_find_library(rig: ChatRig) -> str:
    """A turn over the whole library: three documents kept and read, five
    set aside, three not shown."""
    await fill_shelf(notes=8)
    conversation_id = (await rig.service.create(Perimeter("library"), None)).conversation.id
    await rig.service.ask(conversation_id, TURN_1, LIBRARY_QUESTION)
    return conversation_id


async def _play_answer_two_documents(rig: ChatRig) -> str:
    """An answer over a tag of two documents, each cited: the first by
    words it holds, the second by its handle alone."""
    await fill_shelf()
    await tag(WARRANTY, CONTRACT)
    return await _ask(rig, Perimeter("tag", tag_key=CONTRATS.key), TWO_DOCUMENTS_QUESTION)


async def _play_not_found_two_rounds(rig: ChatRig) -> str:
    """Two rounds over the manual, neither of which answers: the first
    "not found" is not shown, and names the section the second opens first."""
    return await _ask(rig, IN_MANUAL, NOT_FOUND_QUESTION)


async def _play_failed_model(rig: ChatRig) -> str:
    """The model fails after its first sentence: the turn fails, and keeps it."""
    return await _ask(rig, IN_MANUAL, FAILED_QUESTION)


async def _play_mismatch_and_figures(rig: ChatRig) -> str:
    """An answer whose two citations are uncertain, each for its own reason
    and both for the reading of their page, and whose last sentence nothing
    backs."""
    async with get_connection() as db:
        await db.execute(
            "UPDATE analysis_jobs SET confidence_json = ? WHERE id = ?",
            (json.dumps(LOW_OCR), MANUAL_ANALYSIS),
        )
        await db.commit()
    return await _ask(rig, IN_MANUAL, DOUBTFUL_QUESTION)


SCENARIOS = {
    "one_document": _play_one_document,
    "find_library": _play_find_library,
    "find_nothing_readable": _play_nothing_readable,
    "cancelled": _play_cancelled,
    "cancelled_answer": _play_cancelled_answer,
    "answer_two_documents": _play_answer_two_documents,
    "not_found_two_rounds": _play_not_found_two_rounds,
    "failed_model": _play_failed_model,
    "mismatch_and_figures": _play_mismatch_and_figures,
}
# Those a model answers; the others stop at the sections read.
ANSWERED = {
    "answer_two_documents",
    "cancelled_answer",
    "not_found_two_rounds",
    "failed_model",
    "mismatch_and_figures",
}


def _write_with(scenario: str) -> StubChatModel | HeldChat | None:
    """The model that writes the answers of a scenario; none: it stops at
    the sections read."""
    if scenario == "cancelled_answer":
        return HeldChat(until=HELD_AT)
    return StubChatModel() if scenario in ANSWERED else None


def _view_json(turn: ChatTurn, anchors=None) -> str:
    return TurnResponse.from_turn(turn, anchors).model_dump_json(by_alias=True, indent=1) + "\n"


def _replay(records: list) -> ChatTurn:
    """A new turn, made of the first event, taken through the others: what a
    reader who only ever saw the stream holds at its end."""
    started = records[0].event
    turn = ChatTurn(
        id=started.turn_id,
        conversation_id=started.conversation_id,
        question=started.question,
        level=started.level,
        perimeter=started.perimeter,
        created_at=started.created_at,
        position=started.position,
        model_id=started.model_id,
        remote_provider=started.remote_provider,
    )
    assert turn.open() == records[0]
    for record in records[1:]:
        event = record.event
        replayed = turn.close(event) if isinstance(event, TERMINAL) else turn.advance(event)
        assert replayed == record
    return turn


def _check(name: str, content: str) -> None:
    path = FIXTURES / name
    if RECORD:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())
    assert content.encode() == path.read_bytes(), f"{name} is no longer what Chat sends"


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
async def test_a_turn_sends_and_stores_what_its_golden_files_say(library, scenario: str):
    ranker = GatedRanker()
    if scenario != "cancelled":
        ranker.gate.set()
    rig = build_chat(
        ranker=ranker,
        selection=SelectionConfig(documents_per_turn=3),
        chat=_write_with(scenario),
    )
    try:
        conversation_id = await SCENARIOS[scenario](rig)
        stream = await rig.runner.subscribe(TURN_1)
        records = await asyncio.wait_for(_drain(stream), 10)
        await rig.runner.settle(TURN_1)
        read = await rig.service.read(conversation_id)
        (stored,) = read.turns
        (from_the_row,) = await rig.turns.list_for_conversation(conversation_id)
    finally:
        ranker.gate.set()
        await rig.runner.shutdown()

    # What the pipeline sent, byte for byte.
    _check(f"{scenario}.sse", "".join(encode_record(record) for record in records))
    # What those events add up to, for who applies them one by one…
    _check(f"{scenario}.view.json", _view_json(_replay(records)))
    # …and it is what the conversation returns, while the turn is still held
    # and from the row alone: nothing moved, every citation stands as it was read.
    assert (
        _view_json(stored, read.anchors[stored.id])
        == (FIXTURES / f"{scenario}.view.json").read_text()
    )
    assert _view_json(from_the_row) == (FIXTURES / f"{scenario}.view.json").read_text()


async def _drain(stream) -> list:
    return [record async for record in stream]


async def test_the_route_sends_the_golden_stream_and_returns_the_golden_turn(library):
    """The same turn, read through HTTP: the bytes of the body, and the JSON
    of the conversation."""
    served = Served(build_chat())
    conversation_id = await served.open()
    await served.ask(conversation_id)

    stream = await served.events()
    read = await served.client.get(f"{CONVERSATIONS}/{conversation_id}")
    await served.client.aclose()
    await served.rig.runner.shutdown()

    assert stream.content == (FIXTURES / "one_document.sse").read_bytes()
    assert read.json()["turns"] == [json.loads((FIXTURES / "one_document.view.json").read_text())]


def test_the_golden_files_cover_the_three_ways_a_turn_ends():
    last_events = {
        path.stem: path.read_text().split("\n\n")[-2].split("\n")[1]
        for path in sorted(FIXTURES.glob("*.sse"))
    }

    assert last_events == {
        "answer_two_documents": "event: turn.completed",
        "cancelled": "event: turn.cancelled",
        "cancelled_answer": "event: turn.cancelled",
        "failed_model": "event: turn.failed",
        "find_library": "event: turn.completed",
        "find_nothing_readable": "event: turn.failed",
        "mismatch_and_figures": "event: turn.completed",
        "not_found_two_rounds": "event: turn.completed",
        "one_document": "event: turn.completed",
    }
    assert {path.name for path in FIXTURES.iterdir()} == {
        f"{scenario}.{suffix}" for scenario in SCENARIOS for suffix in ("sse", "view.json")
    }
