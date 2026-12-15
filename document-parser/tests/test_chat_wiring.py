"""Chat (#487), the wiring: what the composition root publishes, what a
restart does to a turn left running, and what a read-only deployment gets."""

from __future__ import annotations

import asyncio
import sqlite3

import httpx
import pytest

import main
from api.state import get_app_state
from bootstrap.factories import ranks_by_meaning
from domain.chat import PerimeterEmptyError
from domain.chat_budget import DEFAULT_BUDGET
from domain.mcp_config import McpRuntimeConfig
from domain.perimeter import Perimeter
from infra.rankers.fallback import FallbackRanker
from infra.rankers.lexical import LexicalRanker
from persistence import database
from tests.chat_helpers import IN_MANUAL, TURN_1, TURN_2
from tests.chat_library import FILTER_QUESTION, MANUAL, MANUAL_ANALYSIS, add_document, read_manual
from tests.test_ask_wiring import _boot


async def _boot_with_the_manual(tmp_path, monkeypatch, **changes):
    builder, published = await _boot(tmp_path, monkeypatch, chat_mode="visible", **changes)
    await add_document(MANUAL, MANUAL_ANALYSIS, "manual.pdf", read_manual())
    return builder, published


async def _ask(state, turn_id: str = TURN_1):
    conversation = (await state.chat_service.create(IN_MANUAL, None)).conversation
    await state.chat_service.ask(conversation.id, turn_id, FILTER_QUESTION)
    return conversation.id


async def test_chat_is_wired_with_the_ranker_of_ask_and_a_question_runs_to_its_end(
    tmp_path, monkeypatch
):
    builder, _ = await _boot_with_the_manual(tmp_path, monkeypatch)
    state = builder.state

    conversation_id = await _ask(state)
    await state.chat_turn_runner.settle(TURN_1)

    assert (state.chat_service.level, state.chat_visible) == ("find", True)
    (turn,) = (await state.chat_service.read(conversation_id)).turns
    assert (turn.status, turn.view.reads[0].title) == ("completed", "2 Maintenance")
    await state.chat_turn_runner.shutdown()


async def test_with_the_model_of_ask_chat_answers_and_cites_the_document_s_text(
    tmp_path, monkeypatch
):
    builder, _ = await _boot_with_the_manual(tmp_path, monkeypatch, ask_provider="stub")
    state = builder.state

    conversation_id = await _ask(state)
    await state.chat_turn_runner.settle(TURN_1)

    assert state.chat_service.level == "answer"
    (turn,) = (await state.chat_service.read(conversation_id)).turns
    assert (turn.status, turn.level, turn.model_id) == ("completed", "answer", "stub")
    (citation,) = turn.view.citations
    assert citation.quote == "Replace the water filter every six months."
    assert citation.proof.passage.anchoring == "exact"
    await state.chat_turn_runner.shutdown()


@pytest.mark.parametrize(("relates", "method"), [("off", "off"), ("on", "unmeasured")])
async def test_the_relation_is_looked_at_where_the_settings_say_and_the_ranker_can(
    tmp_path, monkeypatch, relates: str, method: str
):
    """The ranker of these tests is lexical: turned on, the relation is
    still not measured by it."""
    builder, _ = await _boot_with_the_manual(
        tmp_path, monkeypatch, ask_provider="stub", chat_proof_relates=relates
    )
    state = builder.state

    conversation_id = await _ask(state)
    await state.chat_turn_runner.settle(TURN_1)

    (turn,) = (await state.chat_service.read(conversation_id)).turns
    assert (turn.status, turn.view.relates_method) == ("completed", method)
    (citation,) = turn.view.citations
    assert (citation.proof.extraction.status, citation.proof.figures) == ("unmeasured", "none")
    assert (turn.view.summary.citations.solid, turn.view.summary.claims.total) == (1, 1)
    await state.chat_turn_runner.shutdown()


def test_only_a_ranker_that_is_a_model_scores_meaning():
    lexical, encoder = LexicalRanker(), object()

    assert not ranks_by_meaning(None)
    assert not ranks_by_meaning(lexical)
    assert ranks_by_meaning(encoder)
    fallen = FallbackRanker(encoder, lexical)
    assert ranks_by_meaning(fallen)
    fallen._preferred = None
    assert not ranks_by_meaning(fallen)


async def test_a_turn_is_stopped_at_the_deadline_the_settings_give(tmp_path, monkeypatch):
    """A millionth of a second: gone before the documents are selected."""
    builder, _ = await _boot_with_the_manual(
        tmp_path, monkeypatch, ask_provider="stub", chat_turn_deadline_seconds=0.000001
    )
    state = builder.state

    conversation_id = await _ask(state)
    await state.chat_turn_runner.settle(TURN_1)

    (turn,) = (await state.chat_service.read(conversation_id)).turns
    assert (turn.status, turn.failure.code) == ("failed", "deadline_exceeded")
    await state.chat_turn_runner.shutdown()


async def test_the_first_question_over_the_library_has_its_cards_built_and_the_next_is_read(
    tmp_path, monkeypatch
):
    """The manual was analysed before cards existed: asking over the library
    starts the backfill, without waiting for it."""
    builder, _ = await _boot_with_the_manual(tmp_path, monkeypatch, chat_card_prefilter=7)
    state = builder.state
    conversation = (await state.chat_service.create(Perimeter("library"), None)).conversation

    with pytest.raises(PerimeterEmptyError) as refusal:
        await state.chat_service.ask(conversation.id, TURN_1, FILTER_QUESTION)
    async with asyncio.timeout(10):
        while (await state.chat_service.search_perimeters("")).library.preparing:
            await asyncio.sleep(0.01)
    await state.chat_service.ask(conversation.id, TURN_1, FILTER_QUESTION)
    await state.chat_turn_runner.settle(TURN_1)

    assert refusal.value.reason == "preparing"
    (turn,) = (await state.chat_service.read(conversation.id)).turns
    (document,) = turn.view.documents
    assert (turn.status, turn.perimeter.kind, turn.perimeter.size) == ("completed", "library", 1)
    assert (document.title, document.reason, turn.view.ranked) == (
        "Heat pump manual",
        "ranked",
        1,
    )
    await state.chat_turn_runner.shutdown()


async def test_chat_is_hidden_unless_asked_for(tmp_path, monkeypatch):
    builder, _ = await _boot(tmp_path, monkeypatch)

    assert (builder.state.chat_visible, builder.state.chat_service.level) == (False, "find")


async def test_chat_follows_the_reading_budgets_and_keeps_its_runner(tmp_path, monkeypatch):
    builder, published = await _boot_with_the_manual(tmp_path, monkeypatch)
    before = builder.state
    first = await _ask(before)
    await before.chat_turn_runner.settle(TURN_1)

    await builder.state.mcp_config_service.update_config(
        McpRuntimeConfig(max_rounds=1, max_read_tokens=4000, studio_base_url="", enabled=False)
    )

    after = builder.state
    assert after.chat_service is not before.chat_service
    assert after.chat_turn_runner is before.chat_turn_runner
    assert published[-1].chat_service is after.chat_service
    # The turn the first service started is still served. The next one reads
    # as many sections as Chat's own budget says, whatever MCP's rounds.
    assert (await after.chat_service.read(first)).turns[0].view.last_event_id == 8
    second = await _ask(after, TURN_2)
    await after.chat_turn_runner.settle(TURN_2)
    reads = (await after.chat_service.read(second)).turns[0].view.reads
    assert 1 < len(reads) <= DEFAULT_BUDGET.max_reads
    await after.chat_turn_runner.shutdown()


async def test_after_a_restart_a_turn_left_running_reads_interrupted(tmp_path, monkeypatch):
    builder, _ = await _boot_with_the_manual(tmp_path, monkeypatch)
    conversation_id = await _ask(builder.state)
    await builder.state.chat_turn_runner.settle(TURN_1)
    # The process stops in the middle of a turn: its row still says running.
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute("UPDATE chat_turns SET status = 'running', view_json = NULL, finished_at = NULL")
    await builder.state.chat_turn_runner.shutdown()

    restarted, _ = await _boot(tmp_path, monkeypatch, chat_mode="visible")

    detail = await restarted.state.chat_service.read(conversation_id)
    (turn,) = detail.turns
    assert (turn.status, turn.question, detail.running_turn_id) == (
        "interrupted",
        FILTER_QUESTION,
        None,
    )
    assert turn.finished_at is not None
    # The conversation takes a new question.
    again = await restarted.state.chat_service.ask(conversation_id, TURN_2, FILTER_QUESTION)
    await restarted.state.chat_turn_runner.settle(TURN_2)
    assert (again.created, again.turn.position) == (True, 2)
    await restarted.state.chat_turn_runner.shutdown()


async def test_on_a_read_only_deployment_chat_is_off_and_its_routes_answer_503(
    tmp_path, monkeypatch
):
    builder, _ = await _boot_with_the_manual(tmp_path, monkeypatch, deployment_mode="huggingface")
    state = builder.state
    monkeypatch.setitem(main.app.dependency_overrides, get_app_state, lambda: state)
    monkeypatch.setattr(main.app.state, "container", state, raising=False)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
    )

    health = (await client.get("/api/health")).json()
    refusals = [
        await client.get("/api/chat/perimeters"),
        await client.post("/api/chat/conversations", json={"perimeter": {"kind": "library"}}),
        await client.get("/api/chat/conversations"),
        await client.get("/api/chat/conversations/any"),
        await client.post(
            "/api/chat/conversations/any/turns", json={"turnId": TURN_1, "question": "Why?"}
        ),
        await client.get(f"/api/chat/turns/{TURN_1}/events"),
        await client.post(f"/api/chat/turns/{TURN_1}/cancel"),
    ]
    await client.aclose()

    assert (state.read_only, state.chat_visible) == (True, True)
    assert health["chatLevel"] == "off"
    assert [(r.status_code, r.json()["code"]) for r in refusals] == [(503, "chat_off")] * 7
    with sqlite3.connect(database.DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM chat_conversations").fetchone() == (0,)


async def test_where_chat_runs_the_application_serves_it(tmp_path, monkeypatch):
    builder, _ = await _boot_with_the_manual(tmp_path, monkeypatch)
    state = builder.state
    monkeypatch.setitem(main.app.dependency_overrides, get_app_state, lambda: state)
    monkeypatch.setattr(main.app.state, "container", state, raising=False)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app), base_url="http://testserver"
    )

    health = (await client.get("/api/health")).json()
    created = await client.post(
        "/api/chat/conversations", json={"perimeter": {"kind": "document", "documentId": MANUAL}}
    )
    asked = await client.post(
        f"/api/chat/conversations/{created.json()['id']}/turns",
        json={"turnId": TURN_1, "question": FILTER_QUESTION},
    )
    events = await client.get(f"/api/chat/turns/{TURN_1}/events")
    await client.aclose()

    assert health["chatLevel"] == "find"
    assert (created.status_code, asked.status_code, events.status_code) == (201, 201, 200)
    assert events.text.rstrip().split("\n\n")[-1].startswith("id: 8\nevent: turn.completed")
    await state.chat_turn_runner.shutdown()
