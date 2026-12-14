"""Chat (#493): the golden files of a citation gone stale, the contract the
client is built against for what an event stream cannot say.

A turn answers over the manual and cites it; then the manual is edited in
the editor. `fixtures/chat_recheck/<scenario>.*.json` hold, as the routes
answer them:

    <scenario>.stale.json       the turn, read with its conversation once the
                                document was edited: its citation says so
    <scenario>.recheck.json     the answer of `POST …/turns/{id}/recheck`
    <scenario>.rechecked.json   the turn, read with its conversation after

`changed`: the cited passage was reworded, and the document no longer holds
the words. `moved`: the sentence was taken out of its paragraph and written
under another heading.

The client applies the second to the first and must get the third
(`frontend/src/features/chat/anchorModel.test.ts`), as it reduces the event
streams to the stored turns. Written like them: `CHAT_FIXTURES=record`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from domain.analysis_editing import EditCommand
from infra.llm.stub_chat import StubChatModel
from persistence import database
from tests.chat_helpers import TURN_1, build_chat
from tests.chat_library import MANUAL, MANUAL_ANALYSIS, build_edits, seed_library
from tests.test_chat_api import CONVERSATIONS, Served

FIXTURES = Path(__file__).parent / "fixtures" / "chat_recheck"
RECORD = os.environ.get("CHAT_FIXTURES") == "record"
QUOTE = "Replace the water filter every six months."
# What is saved in the editor after the answer, element by element.
SCENARIOS = {
    "changed": {"#/texts/5": "Replace the water filter every twelve months."},
    "moved": {
        "#/texts/5": "Clean the evaporator fins with a soft brush.",
        "#/texts/7": f"The compressor is covered for five years. {QUOTE}",
    },
}


@pytest.fixture
async def answered(tmp_path, monkeypatch):
    """Chat behind its routes, a turn that cites the manual, and its conversation."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "recheck-golden.db"))
    await seed_library()
    served = Served(build_chat(chat=StubChatModel()))
    conversation_id = await served.open()
    await served.ask(conversation_id)
    await served.events()
    yield served, conversation_id
    await served.client.aclose()
    await served.rig.runner.shutdown()


async def _edit(texts: dict[str, str]) -> None:
    commands = [
        EditCommand("replaceText", {"elementId": f"{MANUAL_ANALYSIS}:{ref}", "text": text})
        for ref, text in texts.items()
    ]
    await build_edits().save(MANUAL, commands, 0)


async def _read_turn(served: Served, conversation_id: str) -> dict:
    (turn,) = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()["turns"]
    return turn


def _check(name: str, body: dict) -> None:
    path, content = FIXTURES / name, json.dumps(body, indent=1, ensure_ascii=False) + "\n"
    if RECORD:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    assert content == path.read_text(), f"{name} is no longer what Chat answers"


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
async def test_a_stale_citation_reads_and_is_rechecked_as_its_golden_files_say(
    answered, scenario: str
):
    served, conversation_id = answered
    await _edit(SCENARIOS[scenario])

    stale = await _read_turn(served, conversation_id)
    recheck = await served.client.post(f"/api/chat/turns/{TURN_1}/recheck")
    rechecked = await _read_turn(served, conversation_id)

    assert recheck.status_code == 200
    _check(f"{scenario}.stale.json", stale)
    _check(f"{scenario}.recheck.json", recheck.json())
    _check(f"{scenario}.rechecked.json", rechecked)


def test_the_golden_files_cover_a_passage_changed_and_a_passage_moved():
    results = {
        path.name: [
            citation["anchorState"]["recheck"] and citation["anchorState"]["recheck"]["result"]
            for citation in json.loads(path.read_text())["citations"]
        ]
        for path in sorted(FIXTURES.iterdir())
    }

    assert results == {
        "changed.recheck.json": ["changed"],
        "changed.rechecked.json": ["changed"],
        "changed.stale.json": [None],
        "moved.recheck.json": ["moved"],
        "moved.rechecked.json": ["moved"],
        "moved.stale.json": [None],
    }
