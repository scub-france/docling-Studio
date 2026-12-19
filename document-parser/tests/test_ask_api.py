"""Ask (#462), the routes: what is refused before the stream opens, the
stream of a turn on the wire, and the thread."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.ask import (
    HEARTBEAT,
    REASONING_RETIRED,
    encode_event,
    get_heartbeat_seconds,
    keep_alive,
    retired_router,
    router,
)
from api.errors import install_error_handlers
from api.state import AppState, get_app_state
from domain.ask import AskCitation, AskMark, ChatModelError, CitationEvent, ErrorEvent
from domain.models import AnalysisStatus
from infra.llm.stub_chat import StubChatModel
from persistence import database
from tests.ask_helpers import ANALYSIS, MARK_1, PrintedPages, ScriptedChat, build_manual, seed

BASE = f"/api/analyses/{ANALYSIS}/ask"
QUESTION = "How often should the water filter be replaced?"


def _client(service, *, heartbeat: float | None = None) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_app_state] = lambda: AppState(ask_service=service)
    if heartbeat is not None:
        app.dependency_overrides[get_heartbeat_seconds] = lambda: heartbeat
    return TestClient(app)


def _seeded(tmp_path, monkeypatch, name: str, **options):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / f"{name}.db"))
    return asyncio.run(seed(**options))


@pytest.fixture
def find_client(tmp_path, monkeypatch):
    """Ask without a model."""
    wired = _seeded(tmp_path, monkeypatch, "ask-find")
    with _client(wired.service()) as client:
        yield client


@pytest.fixture
def answer_client(tmp_path, monkeypatch):
    """Ask with the stub model, over pages that have a text layer."""
    wired = _seeded(tmp_path, monkeypatch, "ask-answer")
    service = wired.service(chat=StubChatModel(), page_text=PrintedPages(wired.document))
    with _client(service) as client:
        yield client


def _events(response) -> list[tuple[str, dict]]:
    """The server-sent events of a response: `(name, data)`."""
    events = []
    for frame in response.text.split("\n\n"):
        # A line opening with a colon is a comment: the heartbeat.
        if not frame or frame.startswith(":"):
            continue
        name, data = frame.split("\n")
        assert name.startswith("event: ")
        assert data.startswith("data: ")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def _ask(client, **body) -> list[tuple[str, dict]]:
    response = client.post(BASE, json={"question": QUESTION, **body})
    assert response.status_code == 200
    return _events(response)


def _of(events, name: str) -> list[dict]:
    return [data for kind, data in events if kind == name]


# --- Before the stream ----------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 2001},
        {"question": 4},
        {"question": "Fine?", "scopeRef": ""},
        {"question": "Fine?", "alsoRead": "#/texts/1"},
        {"question": "Fine?", "alsoRead": ["#/texts/1"] * 17},
        {"question": "Fine?", "scopeRef": "#/texts/99"},
    ],
    ids=[
        "no question",
        "empty",
        "blank",
        "too long",
        "not a string",
        "empty scope",
        "alsoRead not a list",
        "too many alsoRead",
        "a scope the document does not have",
    ],
)
def test_a_body_that_cannot_be_a_turn_answers_422(find_client, body):
    assert find_client.post(BASE, json=body).status_code == 422


def test_a_question_is_trimmed_and_2000_characters_are_accepted(find_client):
    response = find_client.post(BASE, json={"question": "  " + "x" * 2000 + "  "})

    assert response.status_code == 200
    assert find_client.get(f"{BASE}/thread").json()["messages"][0]["content"] == "x" * 2000


def test_an_unknown_analysis_answers_404(find_client):
    response = find_client.post("/api/analyses/nope/ask", json={"question": QUESTION})

    assert response.status_code == 404
    assert response.json() == {"detail": "Analysis not found: nope"}


def test_an_analysis_still_running_answers_409(tmp_path, monkeypatch):
    wired = _seeded(tmp_path, monkeypatch, "ask-running", status=AnalysisStatus.RUNNING)
    with _client(wired.service()) as client:
        response = client.post(BASE, json={"question": QUESTION})

    assert response.status_code == 409
    assert response.json() == {"detail": "Only a completed analysis can be asked about"}


def test_an_analysis_without_docling_document_answers_409(tmp_path, monkeypatch):
    wired = _seeded(tmp_path, monkeypatch, "ask-plain", with_docling=False)
    with _client(wired.service()) as client:
        assert client.post(BASE, json={"question": QUESTION}).status_code == 409


def test_ask_without_a_ranker_answers_503(tmp_path, monkeypatch):
    wired = _seeded(tmp_path, monkeypatch, "ask-off")
    with _client(wired.service(no_ranker=True)) as client:
        response = client.post(BASE, json={"question": QUESTION})

    assert response.status_code == 503
    assert "Ask is off" in response.json()["detail"]


def test_ask_not_wired_answers_503():
    with _client(None) as client:
        assert client.post(BASE, json={"question": QUESTION}).status_code == 503
        assert client.get(f"{BASE}/thread").status_code == 503


# --- The stream -----------------------------------------------------------------


def test_a_turn_is_a_stream_of_events_that_no_proxy_should_hold_back(find_client):
    response = find_client.post(BASE, json={"question": QUESTION})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert response.text.endswith("\n\n")


def test_without_a_model_the_events_are_selection_reads_sources_done(find_client):
    events = _ask(find_client)

    assert [name for name, _ in events] == ["selection", "read", "read", "read", "sources", "done"]
    (selection,) = _of(events, "selection")
    assert set(selection) == {
        "messageId",
        "level",
        "confidence",
        "sectionCount",
        "scope",
        "candidates",
        "unreadableSections",
    }
    assert (selection["level"], selection["confidence"]) == ("find", "ok")
    assert (selection["sectionCount"], selection["scope"]) == (5, None)
    assert selection["unreadableSections"] == 0
    assert selection["candidates"][0] == {
        "rank": 1,
        "ref": "#/texts/4",
        "title": "2 Maintenance",
        "breadcrumb": "2 Maintenance",
        "pageStart": 1,
        "pageEnd": 1,
        "estTokens": selection["candidates"][0]["estTokens"],
        "score": 1.0,
        "read": True,
        "snippet": "Replace the water filter every six months. Clean the fins with a brush.",
    }
    assert [c["read"] for c in selection["candidates"]] == [True, True, True, False, False]
    assert _of(events, "read")[0] == {
        "ref": "#/texts/4",
        "title": "2 Maintenance",
        "pageStart": 1,
        "pageEnd": 1,
        "tokens": selection["candidates"][0]["estTokens"],
        "elementRefs": ["#/texts/4", "#/texts/5"],
    }
    (sources,) = _of(events, "sources")
    assert set(sources) == {
        "sectionsRead",
        "sectionsTotal",
        "tokensRead",
        "tokensTotal",
        "percent",
    }
    assert (sources["sectionsRead"], sources["sectionsTotal"]) == (3, 5)
    (done,) = _of(events, "done")
    assert done == {
        "messageId": selection["messageId"],
        "found": True,
        "answer": None,
        "modelId": None,
        "durationMs": done["durationMs"],
    }


def test_with_a_model_the_answer_is_streamed_with_its_citation(answer_client):
    events = _ask(answer_client)

    kinds = [name for name, _ in events]
    assert kinds[:4] == ["selection", "read", "read", "read"]
    assert kinds[-2:] == ["sources", "done"]
    assert kinds.index("citation") > kinds.index("delta")
    answer = "".join(delta["text"] for delta in _of(events, "delta"))
    assert answer == f"Replace the water filter every six months. {MARK_1}"
    (citation,) = _of(events, "citation")
    assert citation == {
        "n": 1,
        "ref": "#/texts/5",
        "label": "text",
        "sectionRef": "#/texts/4",
        "sectionTitle": "2 Maintenance",
        "page": 1,
        "bbox": [50.0, 240.0, 550.0, 270.0],
        "quote": "Replace the water filter every six months.",
        "verified": True,
        "marks": citation["marks"],
    }
    (mark,) = citation["marks"]
    assert set(mark) == {"page", "rect"}
    assert mark["page"] == 1
    assert len(mark["rect"]) == 4
    assert all(0 <= value <= 1 for value in mark["rect"])
    (done,) = _of(events, "done")
    assert (done["found"], done["answer"], done["modelId"]) == (True, answer, "stub")
    assert _of(events, "selection")[0]["level"] == "answer"


def test_the_word_nowhere_makes_the_stub_model_find_nothing(answer_client):
    response = answer_client.post(BASE, json={"question": "Is it sold nowhere else?"})

    events = _events(response)
    kinds = [name for name, _ in events]
    assert kinds.count("read") == 5
    assert _of(events, "round") == [{"round": 2}]
    assert _of(events, "citation") == []
    (done,) = _of(events, "done")
    assert (done["found"], done["answer"]) == (
        False,
        "The sections read do not answer this question.",
    )


def test_scope_and_also_read_are_passed_on(find_client):
    scoped = _ask(find_client, scopeRef="#/texts/7")
    forced = _ask(find_client, alsoRead=["#/texts/8"])

    assert _of(scoped, "selection")[0]["scope"] == {"ref": "#/texts/6", "title": "3 Warranty"}
    assert [read["title"] for read in _of(scoped, "read")] == ["3 Warranty"]
    assert _of(forced, "read")[0]["title"] == "4 Safety"


def test_a_failure_once_the_stream_is_open_is_an_error_event(tmp_path, monkeypatch):
    wired = _seeded(tmp_path, monkeypatch, "ask-failing")
    chat = ScriptedChat(ChatModelError("The model scripted took too long to answer."))
    with _client(wired.service(chat=chat)) as client:
        response = client.post(BASE, json={"question": QUESTION})

    events = _events(response)
    assert response.status_code == 200
    assert events[-1] == ("error", {"message": "The model scripted took too long to answer."})
    assert "done" not in [name for name, _ in events]


def test_an_event_is_one_name_and_one_json_object_on_one_line():
    citation = AskCitation(
        n=1,
        ref="#/tables/4",
        label="table",
        section_ref="#/texts/9",
        section_title="6.2 Main\nresults",
        page=None,
        bbox=None,
        quote='4.21 "[3.54, 4.86]"',
        verified=False,
        marks=(AskMark(page=11, rect=(0.1, 0.2, 0.3, 0.4)),),
    )

    frame = encode_event(CitationEvent(citation))

    name, data, *rest = frame.split("\n")
    assert (name, rest) == ("event: citation", ["", ""])
    assert json.loads(data.removeprefix("data: ")) == {
        "n": 1,
        "ref": "#/tables/4",
        "label": "table",
        "sectionRef": "#/texts/9",
        "sectionTitle": "6.2 Main\nresults",
        "page": None,
        "bbox": None,
        "quote": '4.21 "[3.54, 4.86]"',
        "verified": False,
        "marks": [{"page": 11, "rect": [0.1, 0.2, 0.3, 0.4]}],
    }
    assert encode_event(ErrorEvent("no")) == 'event: error\ndata: {"message":"no"}\n\n'


# --- The thread -----------------------------------------------------------------


def test_the_thread_is_empty_before_any_question(find_client):
    assert find_client.get(f"{BASE}/thread").json() == {"analysisId": ANALYSIS, "messages": []}


def test_a_turn_is_kept_as_a_question_and_an_answer(answer_client):
    events = _ask(answer_client)

    thread = answer_client.get(f"{BASE}/thread").json()

    question, answer = thread["messages"]
    assert question == {
        "id": question["id"],
        "role": "user",
        "content": QUESTION,
        "createdAt": question["createdAt"],
        "scope": None,
    }
    assert "T" in question["createdAt"]
    assert set(answer) == {
        "id",
        "role",
        "content",
        "createdAt",
        "level",
        "found",
        "confidence",
        "sectionCount",
        "unreadableSections",
        "candidates",
        "reads",
        "citations",
        "sources",
        "modelId",
        "appliedSequence",
        "stale",
    }
    assert answer["id"] == _of(events, "done")[0]["messageId"]
    assert (answer["role"], answer["level"], answer["found"]) == ("assistant", "answer", True)
    assert answer["content"] == _of(events, "done")[0]["answer"]
    assert answer["candidates"] == _of(events, "selection")[0]["candidates"]
    assert answer["reads"] == _of(events, "read")
    assert answer["citations"] == _of(events, "citation")
    assert answer["sources"] == _of(events, "sources")[0]
    assert (answer["modelId"], answer["appliedSequence"], answer["stale"]) == ("stub", 0, False)


def test_a_scoped_question_keeps_its_scope_in_the_thread(find_client):
    _ask(find_client, scopeRef="#/texts/6")

    question, answer = find_client.get(f"{BASE}/thread").json()["messages"]

    assert question["scope"] == {"ref": "#/texts/6", "title": "3 Warranty"}
    assert (answer["level"], answer["content"], answer["modelId"]) == ("find", "", None)
    assert answer["citations"] == []


def test_deleting_the_thread_answers_204_and_forgets_it(find_client):
    _ask(find_client)

    first = find_client.delete(f"{BASE}/thread")
    second = find_client.delete(f"{BASE}/thread")

    assert (first.status_code, first.content) == (204, b"")
    assert second.status_code == 204
    assert find_client.get(f"{BASE}/thread").json()["messages"] == []


@pytest.mark.parametrize("method", ["get", "delete"])
def test_the_thread_of_an_unknown_analysis_answers_404(find_client, method):
    assert getattr(find_client, method)("/api/analyses/nope/ask/thread").status_code == 404


def test_the_thread_is_served_even_when_ask_cannot_run(tmp_path, monkeypatch):
    wired = _seeded(tmp_path, monkeypatch, "ask-off-thread")
    with _client(wired.service(no_ranker=True)) as client:
        assert client.get(f"{BASE}/thread").json() == {"analysisId": ANALYSIS, "messages": []}


def test_a_long_document_sends_at_most_eight_candidates(tmp_path, monkeypatch):
    document = build_manual(7)
    for number in range(8, 12):
        document.add_heading(text=f"{number} Annex", level=1)
        document.add_text(label="text", text=f"Annex text {number}.")
    wired = _seeded(tmp_path, monkeypatch, "ask-many", document=document)
    with _client(wired.service()) as client:
        selection = _of(_ask(client), "selection")[0]

    assert selection["sectionCount"] == 12
    assert len(selection["candidates"]) == 8
    assert [c["rank"] for c in selection["candidates"]] == list(range(1, 9))


# --- The heartbeat --------------------------------------------------------------

_FIRST, _SECOND = "event: read\ndata: {}\n\n", "event: done\ndata: {}\n\n"


async def test_a_stream_that_says_nothing_for_a_while_sends_comment_lines():
    async def frames():
        yield _FIRST
        await asyncio.sleep(0.08)
        yield _SECOND

    sent = [frame async for frame in keep_alive(frames(), 0.01)]

    # Every frame of the turn, in order, and comments while it was silent.
    assert HEARTBEAT == ": ping\n\n"
    assert (sent[0], sent[-1]) == (_FIRST, _SECOND)
    assert len(sent) >= 4
    assert set(sent[1:-1]) == {HEARTBEAT}


async def test_a_stream_that_keeps_talking_gets_no_comment():
    async def frames():
        for _ in range(5):
            yield _FIRST
        yield _SECOND

    assert [frame async for frame in keep_alive(frames(), 5)] == [_FIRST] * 5 + [_SECOND]


async def test_the_wait_for_the_next_frame_is_not_started_again_by_a_comment():
    produced: list[int] = []

    async def frames():
        for number in range(3):
            await asyncio.sleep(0.03)
            produced.append(number)
            yield f"data: {number}\n\n"

    sent = [frame async for frame in keep_alive(frames(), 0.005)]

    assert [frame for frame in sent if frame != HEARTBEAT] == [
        "data: 0\n\n",
        "data: 1\n\n",
        "data: 2\n\n",
    ]
    assert produced == [0, 1, 2]


@pytest.mark.parametrize("waiting", [True, False], ids=["while it waits", "between two frames"])
async def test_a_reader_who_leaves_stops_the_turn(waiting):
    closed: list[bool] = []

    async def frames():
        try:
            yield _FIRST
            await asyncio.sleep(60)
            yield _SECOND
        finally:
            closed.append(True)

    stream = keep_alive(frames(), 0.01)
    assert await anext(stream) == _FIRST
    if waiting:
        assert await anext(stream) == HEARTBEAT

    await stream.aclose()

    assert closed == [True]


async def test_a_failure_of_the_turn_is_raised_through_the_heartbeat():
    async def frames():
        yield _FIRST
        await asyncio.sleep(0.03)
        raise RuntimeError("broken")

    stream = keep_alive(frames(), 0.01)

    with pytest.raises(RuntimeError, match="broken"):
        [frame async for frame in stream]


def test_a_turn_waiting_for_its_model_keeps_the_connection_alive(tmp_path, monkeypatch):
    async def slow():
        await asyncio.sleep(0.15)
        yield "FOUND\nEvery six months."

    wired = _seeded(tmp_path, monkeypatch, "ask-slow")
    with _client(wired.service(chat=ScriptedChat(slow)), heartbeat=0.02) as client:
        response = client.post(BASE, json={"question": QUESTION})
        thread = client.get(f"{BASE}/thread").json()

    assert response.text.count(HEARTBEAT) >= 2
    events = _events(response)
    assert [name for name, _ in events][-2:] == ["sources", "done"]
    assert _of(events, "done")[0]["answer"] == "Every six months."
    # The turn was not disturbed: it is stored like any other.
    assert len(thread["messages"]) == 2


def test_the_default_silence_before_a_comment_is_fifteen_seconds():
    assert get_heartbeat_seconds() == 15.0


def test_the_address_of_the_reasoning_agent_says_what_replaced_it():
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(retired_router)

    response = TestClient(app).post("/api/documents/doc-1/reasoning", json={"query": "why?"})

    assert response.status_code == 410
    assert response.json() == {"detail": REASONING_RETIRED}
