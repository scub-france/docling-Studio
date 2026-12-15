"""Chat (#488), the routes: the menu a perimeter is chosen from, and a
question asked over the library or a tag, as a client sees them."""

from __future__ import annotations

import pytest

from persistence import database
from persistence.tag_repo import SqliteTagRepository
from tests.chat_helpers import TURN_1, TURN_2, build_chat
from tests.chat_library import BLANK, MANUAL, build_cards
from tests.chat_shelf import (
    CONTRACT,
    CONTRATS,
    FROST_QUESTION,
    WARRANTY,
    add_notes,
    seed_shelf,
    tag,
)
from tests.test_chat_api import CONVERSATIONS, Served, _frames

PERIMETERS = "/api/chat/perimeters"
IN_CONTRATS = {"kind": "tag", "tag": CONTRATS.key}


@pytest.fixture
async def served(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "perimeters.db"))
    await seed_shelf()
    served = Served(build_chat())
    yield served
    await served.client.aclose()
    await served.rig.runner.shutdown()


async def test_the_menu_is_the_library_the_tags_and_the_readable_documents_in_one_call(served):
    await add_notes(1)
    await tag(CONTRACT, WARRANTY, BLANK)

    response = await served.client.get(PERIMETERS)

    assert response.status_code == 200
    assert response.json() == {
        "library": {"size": 3, "preparing": 1},
        "tags": [{"key": "contrats", "label": "Contrats", "size": 2}],
        "documents": [
            {
                "documentId": MANUAL,
                "title": "Heat pump manual",
                "filename": "manual.pdf",
                "pageCount": 2,
            },
            {
                "documentId": CONTRACT,
                "title": "Service contract",
                "filename": "contract.pdf",
                "pageCount": 2,
            },
            {
                "documentId": WARRANTY,
                "title": "Warranty terms 2024",
                "filename": "warranty.pdf",
                "pageCount": 2,
            },
        ],
    }


async def test_the_menu_keeps_what_matches_the_text_typed(served):
    await tag(CONTRACT)

    typed = (await served.client.get(PERIMETERS, params={"q": "contr"})).json()
    nothing = (await served.client.get(PERIMETERS, params={"q": "zzz"})).json()

    assert [choice["key"] for choice in typed["tags"]] == ["contrats"]
    assert [document["documentId"] for document in typed["documents"]] == [CONTRACT]
    assert (nothing["tags"], nothing["documents"]) == ([], [])
    # The library is offered whatever is typed.
    assert typed["library"] == nothing["library"] == {"size": 3, "preparing": 0}


async def test_the_menu_offers_eight_documents_at_most(served):
    await add_notes(12)
    await build_cards()

    menu = (await served.client.get(PERIMETERS, params={"q": "notes"})).json()

    assert menu["library"] == {"size": 15, "preparing": 0}
    assert len(menu["documents"]) == 8


async def test_a_text_too_long_to_be_a_search_is_refused(served):
    response = await served.client.get(PERIMETERS, params={"q": "x" * 121})

    assert response.status_code == 422


async def test_a_question_over_the_library_tells_the_documents_kept_and_those_set_aside(served):
    conversation_id = await served.open({"kind": "library"})

    asked = await served.ask(conversation_id, question=FROST_QUESTION)
    frames = _frames(await served.events())

    assert asked.status_code == 201
    assert asked.json()["turn"]["perimeter"] == {
        "kind": "library",
        "label": "",
        "size": 3,
        "preparing": 0,
    }
    selected = next(data for _, name, data in frames if name == "documents.selected")
    assert (selected["confidence"], selected["ranked"], selected["notShown"]) == ("ok", 3, 0)
    assert selected["documents"][0] == {
        "label": "D1",
        "documentId": WARRANTY,
        "analysisId": "analysis-warranty",
        "appliedSequence": 0,
        "title": "Warranty terms 2024",
        "filename": "warranty.pdf",
        "pageCount": 2,
        "sectionCount": 2,
        "rank": 1,
        "score": 1.0,
        "kept": True,
        "reason": "ranked",
    }
    assert [d["label"] for d in selected["documents"]] == ["D1", "D2", "D3"]


async def test_a_tag_that_lost_its_last_document_answers_409_and_earlier_turns_keep_its_label(
    served,
):
    await tag(WARRANTY)
    conversation_id = await served.open(IN_CONTRATS)
    await served.ask(conversation_id, question=FROST_QUESTION)
    await served.rig.runner.settle(TURN_1)
    await SqliteTagRepository().remove([WARRANTY], CONTRATS.key)

    refused = await served.ask(conversation_id, TURN_2, FROST_QUESTION)

    assert refused.status_code == 409
    assert (refused.json()["code"], refused.json()["reason"]) == ("perimeter_empty", "tag_gone")
    read = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()
    assert read["perimeterLabel"] == ""
    assert [turn["id"] for turn in read["turns"]] == [TURN_1]
    assert read["turns"][0]["perimeter"] == {
        "kind": "tag",
        "label": "Contrats",
        "size": 1,
        "preparing": 0,
    }
