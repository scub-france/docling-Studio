"""Chat (#487), the routes: conversations, turns, the event stream on the
wire, and what is refused. The application runs in the loop of the test, so
a turn and the requests about it are driven together, without waiting."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from fastapi import FastAPI

from api.chat import router as chat_router
from api.chat_turns import router as turns_router
from api.errors import CHAT_ERRORS, install_error_handlers
from api.sse import HEARTBEAT, get_heartbeat_seconds
from api.state import AppState, get_app_state
from domain.analysis_editing import EditCommand
from domain.chat import ChatError
from infra.llm.stub_chat import MISQUOTED, StubChatModel
from persistence import database
from tests.chat_helpers import TURN_1, TURN_2, ChatRig, build_chat
from tests.chat_library import (
    BLANK,
    FILTER_QUESTION,
    MANUAL,
    MANUAL_ANALYSIS,
    GatedRanker,
    build_edits,
    seed_library,
)

CONVERSATIONS = "/api/chat/conversations"
IN_MANUAL = {"kind": "document", "documentId": MANUAL}
FIRST = "00000000-0000-0000-0000-000000000001"
EVENT_NAMES = [
    "turn.started",
    "documents.selected",
    "sections.ranked",
    "section.read",
    "section.read",
    "section.read",
    "sources.summarised",
    "turn.completed",
]


class Served:
    """Chat behind its routes, and the state the routes resolve."""

    def __init__(self, rig: ChatRig, **state) -> None:
        self.rig = rig
        self.state = AppState(
            chat_service=rig.service, chat_turn_runner=rig.runner, chat_visible=True, **state
        )
        app = FastAPI()
        install_error_handlers(app)
        app.include_router(chat_router)
        app.include_router(turns_router)
        app.dependency_overrides[get_app_state] = lambda: self.state
        self.app = app
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )

    async def open(self, perimeter: dict | None = None) -> str:
        response = await self.client.post(CONVERSATIONS, json={"perimeter": perimeter or IN_MANUAL})
        assert response.status_code == 201
        return response.json()["id"]

    async def ask(self, conversation_id: str, turn_id: str = TURN_1, question=FILTER_QUESTION):
        return await self.client.post(
            f"{CONVERSATIONS}/{conversation_id}/turns",
            json={"turnId": turn_id, "question": question},
        )

    async def events(self, turn_id: str = TURN_1, **options) -> httpx.Response:
        return await asyncio.wait_for(
            self.client.get(f"/api/chat/turns/{turn_id}/events", **options), 10
        )


def _frames(response: httpx.Response) -> list[tuple[int, str, dict]]:
    """The events of a stream: `(id, name, data)`."""
    frames = []
    for frame in response.text.split("\n\n"):
        if not frame or frame.startswith(":"):
            continue
        number, name, data = frame.split("\n")
        assert (number[:4], name[:7], data[:6]) == ("id: ", "event: ", "data: ")
        frames.append((int(number[4:]), name[7:], json.loads(data[6:])))
    return frames


@pytest.fixture
async def served(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "chat-api.db"))
    await seed_library()
    served = Served(build_chat())
    yield served
    await served.client.aclose()
    await served.rig.runner.shutdown()


@pytest.fixture
async def held(tmp_path, monkeypatch):
    """Chat whose turns wait in their ranking until the gate opens."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "chat-api-held.db"))
    await seed_library()
    ranker = GatedRanker()
    served = Served(build_chat(ranker=ranker))
    yield served, ranker.gate
    ranker.gate.set()
    await served.client.aclose()
    await served.rig.runner.shutdown()


async def _until_ranking(served: Served, turn_id: str = TURN_1) -> None:
    stream = await served.rig.runner.subscribe(turn_id)
    for _ in range(2):
        await asyncio.wait_for(anext(stream), 10)
    await stream.aclose()


# --- Conversations -----------------------------------------------------------------


async def test_a_conversation_is_created_read_renamed_listed_and_deleted(served):
    created = await served.client.post(CONVERSATIONS, json={"perimeter": IN_MANUAL})

    assert created.status_code == 201
    assert created.json() == {
        "id": FIRST,
        "title": "",
        "perimeter": {"kind": "document", "tag": None, "documentId": MANUAL},
        "perimeterLabel": "manual.pdf",
        "createdAt": "2026-12-14T09:00:00Z",
        "updatedAt": "2026-12-14T09:00:00Z",
    }

    renamed = await served.client.patch(f"{CONVERSATIONS}/{FIRST}", json={"title": "Upkeep"})
    assert (renamed.status_code, renamed.json()["title"]) == (200, "Upkeep")
    assert renamed.json()["updatedAt"] == "2026-12-14T09:00:00.250000Z"

    read = await served.client.get(f"{CONVERSATIONS}/{FIRST}")
    assert read.json() == {**renamed.json(), "runningTurnId": None, "turns": []}

    listed = await served.client.get(CONVERSATIONS)
    assert listed.json() == {
        "items": [{**renamed.json(), "turnCount": 0, "runningTurnId": None}],
        "nextBefore": None,
        "nextBeforeId": None,
    }

    deleted = await served.client.delete(f"{CONVERSATIONS}/{FIRST}")
    assert (deleted.status_code, deleted.content) == (204, b"")
    assert (await served.client.get(CONVERSATIONS)).json()["items"] == []


async def test_the_list_is_read_page_by_page_with_the_cursor_it_gives(served):
    ids = [await served.open() for _ in range(3)]

    first = (await served.client.get(CONVERSATIONS, params={"limit": 2})).json()
    cursor = {"before": first["nextBefore"], "beforeId": first["nextBeforeId"]}
    second = (await served.client.get(CONVERSATIONS, params={"limit": 2, **cursor})).json()

    assert [item["id"] for item in first["items"]] == [ids[2], ids[1]]
    assert (first["nextBefore"], first["nextBeforeId"]) == (first["items"][-1]["updatedAt"], ids[1])
    assert ([item["id"] for item in second["items"]], second["nextBefore"]) == ([ids[0]], None)


async def test_the_perimeter_is_changed_with_patch(served):
    conversation_id = await served.open()

    changed = await served.client.patch(
        f"{CONVERSATIONS}/{conversation_id}", json={"perimeter": {"kind": "library"}}
    )

    assert changed.status_code == 200
    assert changed.json()["perimeter"] == {"kind": "library", "tag": None, "documentId": None}
    assert changed.json()["perimeterLabel"] == ""


# --- Turns -------------------------------------------------------------------------


async def test_asking_answers_201_with_the_turn_running(held):
    served, _ = held
    conversation_id = await served.open()

    response = await served.ask(conversation_id)

    assert response.status_code == 201
    turn = response.json()["turn"]
    assert turn == {
        "id": TURN_1,
        "conversationId": conversation_id,
        "position": 1,
        "status": "running",
        "lastEventId": 1,
        "level": "find",
        "modelId": None,
        "question": FILTER_QUESTION,
        "standalone": None,
        "perimeter": {"kind": "document", "label": "manual.pdf", "size": 1, "preparing": 0},
        "createdAt": "2026-12-14T09:00:00.250000Z",
        "confidence": None,
        "ranked": 0,
        "notShown": 0,
        "documents": [],
        "skipped": [],
        "sectionCount": 0,
        "unreadableSections": 0,
        "candidates": [],
        "reads": [],
        "answer": "",
        "citations": [],
        "claims": [],
        "relatesMethod": None,
        "sources": None,
        "found": None,
        "summary": None,
        "sent": None,
        "failure": None,
        "finishedAt": None,
    }


async def test_the_same_turn_id_posted_twice_starts_one_turn_and_answers_200(served):
    conversation_id = await served.open()

    first = await served.ask(conversation_id)
    await served.rig.runner.settle(TURN_1)
    second = await served.ask(conversation_id, question="Asked again, differently?")

    assert (first.status_code, second.status_code) == (201, 200)
    turn = second.json()["turn"]
    assert (turn["id"], turn["status"], turn["question"]) == (TURN_1, "completed", FILTER_QUESTION)
    read = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()
    assert read["turns"] == [turn]


async def test_a_second_question_while_a_turn_runs_answers_409_with_its_id(held):
    served, _ = held
    conversation_id = await served.open()
    await served.ask(conversation_id)

    response = await served.ask(conversation_id, TURN_2, "And the fins?")

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A turn of this conversation is still running",
        "code": "turn_running",
        "runningTurnId": TURN_1,
    }


async def test_two_questions_posted_together_give_one_201_and_one_409(held):
    served, _ = held
    conversation_id = await served.open()

    responses = await asyncio.gather(
        served.ask(conversation_id, TURN_1), served.ask(conversation_id, TURN_2, "And the fins?")
    )

    by_status = {response.status_code: response.json() for response in responses}
    assert sorted(by_status) == [201, 409]
    assert by_status[409]["code"] == "turn_running"
    assert by_status[409]["runningTurnId"] == by_status[201]["turn"]["id"]
    read = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()
    assert [turn["id"] for turn in read["turns"]] == [read["runningTurnId"]]


async def test_the_perimeter_cannot_be_patched_while_a_turn_runs(held):
    served, _ = held
    conversation_id = await served.open()
    await served.ask(conversation_id)

    response = await served.client.patch(
        f"{CONVERSATIONS}/{conversation_id}", json={"perimeter": {"kind": "library"}}
    )

    assert (response.status_code, response.json()["code"]) == (409, "turn_running")
    assert response.json()["runningTurnId"] == TURN_1


# --- The stream --------------------------------------------------------------------


async def test_the_stream_carries_numbered_frames_in_the_order_of_the_turn(served):
    conversation_id = await served.open()
    await served.ask(conversation_id)

    response = await served.events()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    frames = _frames(response)
    assert [number for number, _, _ in frames] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert [name for _, name, _ in frames] == EVENT_NAMES
    started = frames[0][2]
    assert (started["protocol"], started["turnId"], started["conversationId"]) == (
        1,
        TURN_1,
        conversation_id,
    )
    assert frames[1][2]["documents"][0]["reason"] == "perimeter"
    assert frames[-1][2]["found"] is True
    assert response.text.endswith("\n\n")


async def test_the_conversation_holds_the_turn_its_events_built(served):
    conversation_id = await served.open()
    await served.ask(conversation_id)
    frames = _frames(await served.events())

    (turn,) = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()["turns"]

    data = {name: payload for _, name, payload in frames}
    assert (turn["status"], turn["lastEventId"]) == ("completed", len(frames))
    assert turn["documents"] == data["documents.selected"]["documents"]
    assert turn["candidates"] == data["sections.ranked"]["candidates"]
    assert turn["reads"] == [payload for _, name, payload in frames if name == "section.read"]
    assert turn["sources"] == data["sources.summarised"]
    assert (turn["found"], turn["summary"], turn["finishedAt"]) == (
        True,
        data["turn.completed"]["summary"],
        data["turn.completed"]["finishedAt"],
    )


@pytest.mark.parametrize("after", [0, 1, 4, 7, 8])
async def test_reconnecting_with_after_n_delivers_the_events_past_n(served, after: int):
    conversation_id = await served.open()
    await served.ask(conversation_id)
    whole = _frames(await served.events())

    resumed = _frames(await served.events(params={"after": after}))

    assert resumed == whole[after:]


async def test_the_header_a_browser_sends_resumes_too_and_the_query_wins(served):
    conversation_id = await served.open()
    await served.ask(conversation_id)
    whole = _frames(await served.events())

    by_header = _frames(await served.events(headers={"Last-Event-ID": "6"}))
    by_both = _frames(await served.events(params={"after": 2}, headers={"Last-Event-ID": "6"}))

    assert (by_header, by_both) == (whole[6:], whole[2:])


async def test_a_reader_connected_before_the_end_and_one_after_get_the_same_bytes(held):
    served, gate = held
    conversation_id = await served.open()
    await served.ask(conversation_id)
    live = asyncio.create_task(served.events())
    await _until_ranking(served)

    gate.set()
    while_it_ran = (await live).text
    afterwards = (await served.events()).text

    assert while_it_ran == afterwards
    assert len(_frames(await served.events())) == 8


async def test_cancel_ends_the_stream_with_turn_cancelled_and_the_turn_is_stored_so(held):
    served, _ = held
    conversation_id = await served.open()
    await served.ask(conversation_id)
    live = asyncio.create_task(served.events())
    await _until_ranking(served)

    asked = await served.client.post(f"/api/chat/turns/{TURN_1}/cancel")
    frames = _frames(await live)
    again = await served.client.post(f"/api/chat/turns/{TURN_1}/cancel")

    assert (asked.status_code, asked.json()) == (202, {"status": "running"})
    assert [name for _, name, _ in frames] == [
        "turn.started",
        "documents.selected",
        "turn.cancelled",
    ]
    assert list(frames[-1][2]) == ["finishedAt", "sent"]
    assert (again.status_code, again.json()) == (200, {"status": "cancelled"})
    (turn,) = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()["turns"]
    assert (turn["status"], turn["lastEventId"], turn["finishedAt"]) == (
        "cancelled",
        3,
        frames[-1][2]["finishedAt"],
    )
    # What it had shown is kept.
    assert [document["label"] for document in turn["documents"]] == ["D1"]
    assert turn["documents"] == frames[1][2]["documents"]


async def test_a_silent_stream_is_kept_open_by_comment_lines_that_carry_no_id(held):
    served, gate = held
    # No patience at all: a comment goes out whenever no event is ready.
    served.app.dependency_overrides[get_heartbeat_seconds] = lambda: 0.0
    conversation_id = await served.open()
    await served.ask(conversation_id)
    live = asyncio.create_task(served.events())
    await _until_ranking(served)
    # The turn waits in its ranking: the stream has nothing to say meanwhile.
    for _ in range(10):
        await asyncio.sleep(0)
    gate.set()

    response = await live

    assert HEARTBEAT == ": ping\n\n"
    assert HEARTBEAT in response.text
    assert [number for number, _, _ in _frames(response)] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert response.text.replace(HEARTBEAT, "") == (await served.events()).text.replace(
        HEARTBEAT, ""
    )


async def test_a_failed_turn_says_why_on_the_stream_and_in_the_conversation(served):
    conversation_id = await served.open({"kind": "document", "documentId": BLANK})
    await served.ask(conversation_id)

    frames = _frames(await served.events())

    assert [name for _, name, _ in frames] == ["turn.started", "documents.selected", "turn.failed"]
    failed = frames[-1][2]
    assert (failed["code"], failed["retryable"]) == ("nothing_readable", False)
    (turn,) = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()["turns"]
    assert turn["failure"] == {k: failed[k] for k in ("code", "message", "retryable")}
    assert (turn["status"], turn["finishedAt"]) == ("failed", failed["finishedAt"])


async def test_a_turn_whose_events_are_dropped_answers_410(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "chat-api-410.db"))
    await seed_library()
    served = Served(build_chat(log_retention=0))
    conversation_id = await served.open()
    await served.ask(conversation_id)
    await served.rig.runner.settle(TURN_1)
    while served.rig.runner.peek(TURN_1) is not None:
        await asyncio.sleep(0)

    response = await served.events()
    cancelled = await served.client.post(f"/api/chat/turns/{TURN_1}/cancel")

    assert (response.status_code, response.json()["code"]) == (410, "turn_finished")
    assert (cancelled.status_code, cancelled.json()) == (200, {"status": "completed"})
    (turn,) = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()["turns"]
    assert (turn["status"], turn["lastEventId"]) == ("completed", 8)
    await served.client.aclose()


# --- What is refused ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body", "status", "code"),
    [
        ("get", f"{CONVERSATIONS}/ghost", None, 404, "conversation_not_found"),
        ("patch", f"{CONVERSATIONS}/ghost", {"title": "x"}, 404, "conversation_not_found"),
        ("delete", f"{CONVERSATIONS}/ghost", None, 404, "conversation_not_found"),
        (
            "post",
            f"{CONVERSATIONS}/ghost/turns",
            {"turnId": TURN_1, "question": "Anything?"},
            404,
            "conversation_not_found",
        ),
        ("get", f"/api/chat/turns/{TURN_2}/events", None, 404, "turn_not_found"),
        ("post", f"/api/chat/turns/{TURN_2}/cancel", None, 404, "turn_not_found"),
        ("post", f"/api/chat/turns/{TURN_2}/recheck", None, 404, "turn_not_found"),
        ("post", CONVERSATIONS, {"perimeter": {"kind": "tag"}}, 422, "perimeter_invalid"),
        ("post", CONVERSATIONS, {"perimeter": {"kind": "shelf"}}, 422, "perimeter_invalid"),
        (
            "post",
            CONVERSATIONS,
            {"perimeter": {"kind": "library", "documentId": "d"}},
            422,
            "perimeter_invalid",
        ),
        ("post", CONVERSATIONS, {"perimeter": IN_MANUAL, "title": " "}, 422, "title_invalid"),
        ("patch", f"{CONVERSATIONS}/{FIRST}", {"title": "x" * 121}, 422, "title_invalid"),
        (
            "post",
            f"{CONVERSATIONS}/{FIRST}/turns",
            {"turnId": TURN_1, "question": "  "},
            422,
            "question_invalid",
        ),
        (
            "post",
            f"{CONVERSATIONS}/{FIRST}/turns",
            {"turnId": TURN_1, "question": "x" * 2001},
            422,
            "question_invalid",
        ),
        (
            "post",
            f"{CONVERSATIONS}/{FIRST}/turns",
            {"turnId": "seven", "question": "Anything?"},
            422,
            "question_invalid",
        ),
    ],
    ids=lambda value: value if isinstance(value, str) and "_" in value else None,
)
async def test_a_refusal_says_which_one_it_is(served, method, path, body, status, code):
    await served.open()

    response = await served.client.request(method, path, json=body)

    assert response.status_code == status
    assert response.json()["code"] == code
    assert isinstance(response.json()["detail"], str)
    assert sorted(response.json()) == ["code", "detail"]


@pytest.mark.parametrize(
    ("perimeter", "reason"),
    [
        ({"kind": "document", "documentId": "ghost"}, "document_gone"),
        ({"kind": "library"}, "preparing"),
        ({"kind": "tag", "tag": "contrats"}, "tag_gone"),
    ],
)
async def test_a_perimeter_with_nothing_to_read_answers_409_with_its_reason(
    served, perimeter: dict, reason: str
):
    conversation_id = await served.open(perimeter)

    response = await served.ask(conversation_id)

    assert response.status_code == 409
    assert (response.json()["code"], response.json()["reason"]) == ("perimeter_empty", reason)
    read = (await served.client.get(f"{CONVERSATIONS}/{conversation_id}")).json()
    assert read["turns"] == []


async def test_a_turn_id_of_another_conversation_answers_422(served):
    one, two = await served.open(), await served.open()
    await served.ask(one)

    response = await served.ask(two)

    assert (response.status_code, response.json()["code"]) == (422, "question_invalid")


@pytest.mark.parametrize("body", [{}, {"turnId": TURN_1}, {"question": "Anything?"}])
async def test_a_body_without_its_fields_is_refused(served, body: dict):
    conversation_id = await served.open()

    response = await served.client.post(f"{CONVERSATIONS}/{conversation_id}/turns", json=body)

    assert response.status_code == 422


def test_every_refusal_of_chat_has_a_status_and_a_code():
    def leaves(kind: type) -> list[type]:
        return [leaf for sub in kind.__subclasses__() for leaf in (sub, *leaves(sub))]

    listed = {kind for kind, _, _ in CHAT_ERRORS}

    assert set(leaves(ChatError)) <= listed
    assert len({code for _, _, code in CHAT_ERRORS}) == len(CHAT_ERRORS)


# --- Where Chat does not run -------------------------------------------------------

ROUTES = [
    ("post", CONVERSATIONS, {"perimeter": IN_MANUAL}),
    ("get", CONVERSATIONS, None),
    ("get", f"{CONVERSATIONS}/{FIRST}", None),
    ("patch", f"{CONVERSATIONS}/{FIRST}", {"title": "x"}),
    ("delete", f"{CONVERSATIONS}/{FIRST}", None),
    ("post", f"{CONVERSATIONS}/{FIRST}/turns", {"turnId": TURN_1, "question": "Anything?"}),
    ("get", f"/api/chat/turns/{TURN_1}/events", None),
    ("post", f"/api/chat/turns/{TURN_1}/cancel", None),
]


@pytest.mark.parametrize("why", ["read-only", "hidden", "no ranker", "not wired"])
@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=lambda v: None)
async def test_every_chat_route_answers_503_where_chat_does_not_run(
    served, why: str, method: str, path: str, body
):
    await served.open()
    await served.ask(FIRST)
    await served.rig.runner.settle(TURN_1)
    served.state = {
        "read-only": replace(served.state, read_only=True),
        "hidden": replace(served.state, chat_visible=False),
        "no ranker": replace(served.state, chat_service=build_chat(ranker=None).service),
        "not wired": replace(served.state, chat_service=None),
    }[why]

    response = await served.client.request(method, path, json=body)

    assert response.status_code == 503
    assert response.json() == {"detail": "Chat does not run on this server", "code": "chat_off"}


# --- A turn a model answers (#489) -------------------------------------------------

CITATION_KEYS = {
    "n",
    "label",
    "documentId",
    "analysisId",
    "documentTitle",
    "ref",
    "elementLabel",
    "sectionRef",
    "sectionTitle",
    "sectionPosition",
    "page",
    "bbox",
    "quote",
    "marks",
    "anchor",
    "proof",
    "certainty",
    "anchorState",
}


@pytest.fixture
async def answering(tmp_path, monkeypatch):
    """Chat whose answers the stub model writes."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "chat-api-answers.db"))
    await seed_library()
    served = Served(build_chat(chat=StubChatModel()))
    yield served
    await served.client.aclose()
    await served.rig.runner.shutdown()


async def test_an_answered_turn_streams_its_answer_and_each_citation_after_its_mark(answering):
    conversation_id = await answering.open()
    await answering.ask(conversation_id)

    frames = _frames(await answering.events())

    names = [name for _, name, _ in frames]
    assert [number for number, _, _ in frames] == list(range(1, len(frames) + 1))
    assert names[:6] == [*EVENT_NAMES[:3], *["section.read"] * 3]
    assert set(names[6:-4]) == {"answer.delta"}
    assert names[-4:] == ["citation.added", "sources.summarised", "proof.updated", "turn.completed"]
    started, cited, sources, completed = frames[0][2], frames[-4][2], frames[-3][2], frames[-1][2]
    assert (started["level"], started["modelId"], started["remoteProvider"]) == (
        "answer",
        "stub",
        None,
    )
    assert frames[-5][2] == {"text": "\u27e61\u27e7"}
    assert set(cited) == CITATION_KEYS
    assert cited["quote"] == "Replace the water filter every six months."
    assert set(cited["anchor"]) == {"appliedSequence", "passageHash"}
    # As it is sent, a citation has its passage and the reading of its page;
    # the sentence it backs is read against it once the answer is whole.
    assert cited["proof"] == {
        # The words pointed with are the whole sentence but its full stop.
        "passage": {"anchoring": "exact", "onPage": False, "pointed": [0, 41]},
        "extraction": {
            "status": "unmeasured",
            "reasons": ["not_in_text_layer"],
            "ocr": False,
            "scores": {},
            "block": None,
        },
        "figures": None,
        "missingFigures": [],
        "relates": None,
    }
    assert cited["certainty"] == {"level": "solid", "reasons": []}
    # Read just now: it stands on the document as it is.
    assert cited["anchorState"] == {"state": "current", "recheck": None}
    assert frames[-2][2] == {
        "claims": [{"index": 0, "start": 0, "end": len(completed["answer"]), "cites": [1]}],
        "citations": [
            {
                "n": 1,
                "figures": "none",
                "missingFigures": [],
                "relates": {"status": "unmeasured", "closer": None},
                "certainty": {"level": "solid", "reasons": []},
            }
        ],
        "relatesMethod": "off",
    }
    assert completed["summary"]["citations"] == {"total": 1, "solid": 1, "uncertain": 0}
    assert completed["summary"]["claims"] == {"total": 1, "unsourced": 0}
    assert sources["byDocument"][0]["cited"] == [1]
    assert len(sources["byDocument"][0]["readUncited"]) == 2
    assert completed["answer"] == "".join(
        data["text"] for _, name, data in frames if name == "answer.delta"
    )
    assert completed["sent"] == {"provider": None, "sections": 3, "documents": 1}
    assert completed["durationsMs"]["answering"] > 0


async def test_an_answered_turn_is_read_back_as_its_events_built_it(answering):
    conversation_id = await answering.open()
    await answering.ask(conversation_id, question="How often is the filter replaced? misquote")
    frames = _frames(await answering.events())

    read = await answering.client.get(f"{CONVERSATIONS}/{conversation_id}")

    (turn,) = read.json()["turns"]
    cited = next(data for _, name, data in frames if name == "citation.added")
    proved = next(data for _, name, data in frames if name == "proof.updated")
    # The citation as it was sent, with the link the proof added to it.
    link = proved["citations"][0]
    expected = {
        **cited,
        "proof": {
            **cited["proof"],
            "figures": link["figures"],
            "missingFigures": link["missingFigures"],
            "relates": link["relates"],
        },
        "certainty": link["certainty"],
    }
    assert turn["citations"] == [expected]
    assert (turn["claims"], turn["relatesMethod"]) == (proved["claims"], "off")
    assert cited["proof"]["passage"]["anchoring"] == "mismatch"
    assert cited["certainty"] == {"level": "uncertain", "reasons": ["words_not_in_document"]}
    assert turn["summary"]["citations"] == {"total": 1, "solid": 0, "uncertain": 1}
    assert (turn["status"], turn["level"], turn["modelId"]) == ("completed", "answer", "stub")
    assert turn["answer"] == frames[-1][2]["answer"]
    assert turn["sent"] == frames[-1][2]["sent"]
    # What the model gave as the document's words is in neither.
    assert MISQUOTED not in read.text
    assert "claimed" not in read.text


# --- Stale citations (#493) ----------------------------------------------------------

REWORDED = "Replace the water filter every twelve months."


async def _reword_the_cited_passage() -> None:
    """Save, in the editor, an edit of the element the answer cites."""
    edit = EditCommand(
        "replaceText", {"elementId": f"{MANUAL_ANALYSIS}:#/texts/5", "text": REWORDED}
    )
    await build_edits().save(MANUAL, [edit], 0)


async def _read_citation(served: Served, conversation_id: str) -> tuple[dict, dict]:
    read = await served.client.get(f"{CONVERSATIONS}/{conversation_id}")
    (turn,) = read.json()["turns"]
    (citation,) = turn["citations"]
    return citation, turn


async def test_a_conversation_says_of_each_citation_where_it_stands_and_recheck_says_more(
    answering,
):
    conversation_id = await answering.open()
    await answering.ask(conversation_id)
    await answering.events()
    as_read, _ = await _read_citation(answering, conversation_id)
    await _reword_the_cited_passage()

    edited, _ = await _read_citation(answering, conversation_id)
    rechecked = await answering.client.post(f"/api/chat/turns/{TURN_1}/recheck")
    after, turn = await _read_citation(answering, conversation_id)

    assert as_read["anchorState"] == {"state": "current", "recheck": None}
    # Edited since: said, and nothing else of the citation moves.
    assert edited == {**as_read, "anchorState": {"state": "edited", "recheck": None}}
    assert rechecked.status_code == 200
    body = rechecked.json()
    (found,) = body["citations"]
    assert set(found) == {"n", "anchorState", "certainty"}
    assert found["n"] == 1
    assert found["certainty"] == {"level": "uncertain", "reasons": ["changed_since"]}
    recheck = found["anchorState"]["recheck"]
    assert found["anchorState"]["state"] == "edited"
    assert set(recheck) == {"result", "analysisId", "ref", "page", "checkedAt"}
    assert (recheck["result"], recheck["analysisId"], recheck["ref"], recheck["page"]) == (
        "changed",
        MANUAL_ANALYSIS,
        None,
        None,
    )
    assert body["summary"]["citations"] == {"total": 1, "solid": 0, "uncertain": 1}
    # The conversation then says the same, and still shows what the turn read.
    assert (after["anchorState"], after["certainty"]) == (found["anchorState"], found["certainty"])
    assert (after["quote"], after["proof"], after["anchor"]) == (
        as_read["quote"],
        as_read["proof"],
        as_read["anchor"],
    )
    assert turn["summary"]["citations"] == body["summary"]["citations"]
    assert REWORDED not in json.dumps(after)


async def test_rechecking_a_turn_that_runs_answers_409_with_its_id(held):
    served, _ = held
    conversation_id = await served.open()
    await served.ask(conversation_id)

    response = await served.client.post(f"/api/chat/turns/{TURN_1}/recheck")

    assert response.status_code == 409
    assert (response.json()["code"], response.json()["runningTurnId"]) == ("turn_running", TURN_1)


async def test_rechecking_a_turn_that_cites_nothing_answers_no_citation(served):
    conversation_id = await served.open()
    await served.ask(conversation_id)
    await served.events()

    response = await served.client.post(f"/api/chat/turns/{TURN_1}/recheck")

    assert response.status_code == 200
    assert response.json()["citations"] == []
    assert response.json()["summary"]["citations"] == {"total": 0, "solid": 0, "uncertain": 0}
