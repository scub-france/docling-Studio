"""Chat (#487): the conversations and the turns in SQLite, on a real database."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest

from domain.ask import AskHistoryEntry
from domain.chat import (
    MAX_TURNS,
    Conversation,
    ConversationFullError,
    ConversationNotFoundError,
    ConversationSummary,
    QuestionInvalidError,
    TurnRunningError,
)
from domain.chat_events import apply_proof
from domain.chat_view import EMPTY_VIEW
from domain.evidence import PassageProof
from domain.perimeter import Perimeter, PerimeterSnapshot
from domain.proof import DocumentStanding, Rechecked
from persistence import database
from persistence.chat_conversation_repo import SqliteConversationRepository
from persistence.chat_turn_repo import SqliteChatTurnRepository
from tests.chat_samples import (
    ANSWER,
    ANSWER_COMPLETED,
    ANSWERED,
    CANCELLED,
    CITED,
    COMPLETED,
    DELTA,
    DURATIONS,
    FAILED,
    FAILURE,
    PROGRESS,
    PROVED,
    REWRITTEN,
    T0,
    make_citation,
    make_turn,
)

LATER = T0 + timedelta(minutes=5)


@pytest.fixture
async def turns(tmp_path, monkeypatch) -> SqliteChatTurnRepository:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "chat.db"))
    await database.init_db()
    return SqliteChatTurnRepository()


conversations = SqliteConversationRepository()


async def _conversation(conversation_id: str = "conv-1", **fields) -> Conversation:
    conversation = Conversation(
        id=conversation_id,
        perimeter=Perimeter("document", document_id="doc-1"),
        created_at=T0,
        updated_at=T0,
        **fields,
    )
    await conversations.create(conversation)
    return conversation


async def _run_to_the_end(turns, turn_id: str, conversation: Conversation, ending=COMPLETED):
    """A turn started, played and stored, as the runner does it."""
    turn = (await turns.start(make_turn(turn_id, conversation.id), conversation)).turn
    turn.open()
    for event in PROGRESS:
        turn.advance(event)
    turn.close(ending)
    assert await turns.finish(turn) is True
    return turn


async def _answer(turns, turn_id: str, conversation: Conversation, *events, question: str = ""):
    """A turn a model answers, played through `events` and stored: the
    whole of an answered turn unless the test gives its own."""
    asked = replace(make_turn(turn_id, conversation.id), level="answer", model_id="stub")
    asked = replace(asked, question=question or asked.question)
    turn = (await turns.start(asked, conversation)).turn
    turn.open()
    *progress, ending = events or (*ANSWERED, ANSWER_COMPLETED)
    for event in progress:
        turn.advance(event)
    turn.close(ending)
    assert await turns.finish(turn) is True
    return turn


def _query(sql: str, *values) -> list[tuple]:
    with sqlite3.connect(database.DB_PATH) as db:
        return db.execute(sql, values).fetchall()


# --- Conversations -----------------------------------------------------------------


async def test_a_conversation_is_read_back_as_it_was_created(turns):
    created = await _conversation(title="Upkeep", labels={"doc-1": "D1"})

    assert await conversations.find("conv-1") == created
    assert await conversations.find("no-such-conversation") is None


@pytest.mark.parametrize(
    "perimeter",
    [
        Perimeter("library"),
        Perimeter("tag", tag_key="contrats"),
        Perimeter("document", document_id="doc-1"),
    ],
)
async def test_each_kind_of_perimeter_is_stored(turns, perimeter: Perimeter):
    conversation = await _conversation()
    conversation.set_perimeter(perimeter, LATER, running_turn_id=None)

    await conversations.save(conversation)

    assert (await conversations.find("conv-1")).perimeter == perimeter


async def test_saving_writes_the_title_the_perimeter_and_the_time_and_keeps_the_labels(turns):
    conversation = await _conversation(labels={"doc-1": "D1"})
    conversation.rename("Upkeep", LATER)
    conversation.labels = {}

    await conversations.save(conversation)

    stored = await conversations.find("conv-1")
    assert (stored.title, stored.updated_at, stored.created_at) == ("Upkeep", LATER, T0)
    assert stored.labels == {"doc-1": "D1"}


async def test_a_perimeter_that_cannot_be_read_is_the_library(turns):
    await _conversation()
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute('UPDATE chat_conversations SET perimeter_json = \'{"kind": "tag"}\'')

    assert (await conversations.find("conv-1")).perimeter == Perimeter("library")


async def test_conversations_are_listed_last_changed_first_with_their_turns_counted(turns):
    old = await _conversation("conv-old")
    recent = await _conversation("conv-recent")
    recent.rename("Recent", LATER)
    await conversations.save(recent)
    await _run_to_the_end(turns, "turn-1", old)
    await turns.start(make_turn("turn-2", "conv-old"), old)

    listed = await conversations.list_recent(10, None)

    assert listed == [
        ConversationSummary(await conversations.find("conv-recent"), 0, None),
        ConversationSummary(await conversations.find("conv-old"), 2, "turn-2"),
    ]


async def test_conversations_changed_at_the_same_time_are_all_listed_page_after_page(turns):
    for number in range(5):
        await _conversation(f"conv-{number}")

    pages, before, before_id = [], None, None
    while len(pages) < 5:
        page = await conversations.list_recent(2, before, before_id)
        if not page:
            break
        pages.append([s.conversation.id for s in page])
        before, before_id = page[-1].conversation.updated_at, page[-1].conversation.id

    assert pages == [["conv-4", "conv-3"], ["conv-2", "conv-1"], ["conv-0"]]


async def test_the_list_is_read_page_after_page(turns):
    for number in range(5):
        conversation = await _conversation(f"conv-{number}")
        conversation.rename(f"Number {number}", T0 + timedelta(minutes=number))
        await conversations.save(conversation)

    first = await conversations.list_recent(2, None)
    second = await conversations.list_recent(2, first[-1].conversation.updated_at)
    third = await conversations.list_recent(2, second[-1].conversation.updated_at)

    assert [s.conversation.id for s in [*first, *second, *third]] == [
        "conv-4",
        "conv-3",
        "conv-2",
        "conv-1",
        "conv-0",
    ]


async def test_deleting_a_conversation_deletes_its_turns(turns):
    conversation = await _conversation()
    await _run_to_the_end(turns, "turn-1", conversation)
    await _conversation("conv-2")

    await conversations.delete("conv-1")
    await conversations.delete("conv-1")

    assert await conversations.find("conv-1") is None
    assert await turns.find("turn-1") is None
    assert _query("SELECT id FROM chat_conversations") == [("conv-2",)]


# --- Starting a turn ---------------------------------------------------------------


async def test_a_turn_starts_running_at_the_next_position(turns):
    conversation = await _conversation()

    first = await _run_to_the_end(turns, "turn-1", conversation)
    second = await turns.start(make_turn("turn-2"), conversation)

    assert (first.position, second.turn.position, second.created) == (1, 2, True)
    assert _query("SELECT id, position, status FROM chat_turns ORDER BY position") == [
        ("turn-1", 1, "completed"),
        ("turn-2", 2, "running"),
    ]
    assert await turns.find_running_id("conv-1") == "turn-2"
    assert (await turns.find("turn-2")).view == EMPTY_VIEW


async def test_starting_a_turn_stores_the_conversation_as_the_question_leaves_it(turns):
    conversation = await _conversation(labels={"doc-1": "D1"})
    conversation.record_question("How often should the filter be replaced?", LATER)

    await turns.start(make_turn("turn-1"), conversation)

    stored = await conversations.find("conv-1")
    assert (stored.title, stored.labels, stored.updated_at) == (
        "How often should the filter be replaced?",
        {"doc-1": "D1"},
        LATER,
    )


async def test_starting_a_turn_writes_only_what_the_question_changes(turns):
    """The conversation was read before a rename and before a turn that
    ended gave its labels: neither is lost, and no label is given twice."""
    read_earlier = await _conversation()
    renamed = await conversations.find("conv-1")
    renamed.rename("Heat pump", LATER)
    await conversations.save(renamed)
    await _run_to_the_end(turns, "turn-0", read_earlier)
    labelled = (await conversations.find("conv-1")).labels
    read_earlier.record_question("How often should the filter be replaced?", LATER)

    await turns.start(make_turn("turn-1"), read_earlier)

    stored = await conversations.find("conv-1")
    assert labelled
    assert (stored.title, stored.labels, stored.updated_at) == ("Heat pump", labelled, LATER)


async def test_the_same_turn_id_posted_twice_starts_one_turn(turns):
    conversation = await _conversation()
    first = await turns.start(make_turn("turn-1"), conversation)
    renamed = replace(conversation, title="Not written", labels={"doc-9": "D9"})

    again = await turns.start(replace(make_turn("turn-1"), question="Another one?"), renamed)

    assert (first.created, again.created) == (True, False)
    assert again.turn == first.turn
    assert _query("SELECT COUNT(*) FROM chat_turns") == [(1,)]
    assert (await conversations.find("conv-1")).title == ""


async def test_a_turn_already_over_is_returned_as_stored(turns):
    conversation = await _conversation()
    ended = await _run_to_the_end(turns, "turn-1", conversation)

    again = await turns.start(make_turn("turn-1"), conversation)

    assert (again.created, again.turn) == (False, ended)


async def test_a_second_question_while_a_turn_runs_is_refused_with_its_id(turns):
    conversation = await _conversation()
    await turns.start(make_turn("turn-1"), conversation)
    before = await conversations.find("conv-1")
    conversation.record_question("And the fins?", LATER)

    with pytest.raises(TurnRunningError) as refusal:
        await turns.start(make_turn("turn-2"), conversation)

    assert refusal.value.turn_id == "turn-1"
    assert await turns.find("turn-2") is None
    assert await conversations.find("conv-1") == before


@pytest.mark.parametrize("attempt", range(5))
async def test_two_questions_arriving_together_start_one_turn(turns, attempt: int):
    conversation = await _conversation()

    outcomes = await asyncio.gather(
        *(turns.start(make_turn(f"turn-{n}"), conversation) for n in range(4)),
        return_exceptions=True,
    )

    started = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
    refused = [outcome for outcome in outcomes if isinstance(outcome, TurnRunningError)]
    assert (len(started), len(refused)) == (1, 3)
    assert {refusal.turn_id for refusal in refused} == {started[0].turn.id}
    assert _query("SELECT id, position FROM chat_turns") == [(started[0].turn.id, 1)]


async def test_the_same_question_arriving_twice_together_starts_one_turn(turns):
    conversation = await _conversation()

    outcomes = await asyncio.gather(
        *(turns.start(make_turn("turn-1"), conversation) for _ in range(4))
    )

    assert sorted(outcome.created for outcome in outcomes) == [False, False, False, True]
    assert {outcome.turn.id for outcome in outcomes} == {"turn-1"}
    assert _query("SELECT COUNT(*) FROM chat_turns") == [(1,)]


async def test_the_database_itself_refuses_a_second_running_turn(turns):
    await turns.start(make_turn("turn-1"), await _conversation())

    with pytest.raises(sqlite3.IntegrityError, match=r"chat_turns\.conversation_id"):
        _query(
            "INSERT INTO chat_turns (id, conversation_id, position, status, level, question, "
            "perimeter_json, created_at) VALUES ('turn-2', 'conv-1', 2, 'running', 'find', "
            "'?', '{}', '2026-12-14')"
        )


async def test_two_conversations_each_run_a_turn(turns):
    one, two = await _conversation("conv-1"), await _conversation("conv-2")

    await turns.start(make_turn("turn-1", "conv-1"), one)
    await turns.start(make_turn("turn-2", "conv-2"), two)

    assert await turns.find_running_id("conv-1") == "turn-1"
    assert await turns.find_running_id("conv-2") == "turn-2"


async def test_a_turn_id_of_another_conversation_is_refused(turns):
    one, two = await _conversation("conv-1"), await _conversation("conv-2")
    await turns.start(make_turn("turn-1", "conv-1"), one)

    with pytest.raises(QuestionInvalidError):
        await turns.start(make_turn("turn-1", "conv-2"), two)

    assert await turns.find_running_id("conv-2") is None


async def test_a_turn_of_a_conversation_that_is_gone_is_refused(turns):
    conversation = await _conversation()
    await conversations.delete("conv-1")

    with pytest.raises(ConversationNotFoundError):
        await turns.start(make_turn("turn-1"), conversation)

    assert _query("SELECT COUNT(*) FROM chat_turns") == [(0,)]


async def test_a_full_conversation_takes_no_more_turn_and_loses_none(turns):
    conversation = await _conversation()
    with sqlite3.connect(database.DB_PATH) as db:
        db.executemany(
            "INSERT INTO chat_turns (id, conversation_id, position, status, level, question, "
            "perimeter_json, created_at) VALUES (?, 'conv-1', ?, 'completed', 'find', '?', "
            "'{}', '2026-12-14')",
            [(f"old-{n}", n) for n in range(1, MAX_TURNS + 1)],
        )

    with pytest.raises(ConversationFullError):
        await turns.start(make_turn("turn-101"), conversation)

    assert _query("SELECT COUNT(*), MIN(position) FROM chat_turns") == [(MAX_TURNS, 1)]


# --- Ending a turn -----------------------------------------------------------------


async def test_a_completed_turn_is_read_back_as_it_ended(turns):
    ended = await _run_to_the_end(turns, "turn-1", await _conversation())

    stored = await turns.find("turn-1")

    assert stored == ended
    assert (stored.status, stored.durations, stored.view.found) == ("completed", DURATIONS, True)
    assert stored.view.last_event_id == 7
    assert await turns.list_for_conversation("conv-1") == [ended]
    assert await turns.find_running_id("conv-1") is None


@pytest.mark.parametrize("ending", [FAILED, CANCELLED], ids=["failed", "cancelled"])
async def test_a_turn_cut_short_is_stored_with_what_it_had_shown(turns, ending):
    ended = await _run_to_the_end(turns, "turn-1", await _conversation(), ending)

    stored = await turns.find("turn-1")

    assert stored == ended
    assert stored.failure == (FAILURE if ending is FAILED else None)
    assert len(stored.view.reads) == 2
    assert stored.view.found is None


async def test_an_answered_turn_is_read_back_with_its_answer_and_its_citations(turns):
    ended = await _answer(turns, "turn-1", await _conversation())

    stored = await turns.find("turn-1")

    assert stored == ended
    assert (stored.level, stored.model_id) == ("answer", "stub")
    assert (stored.view.answer, stored.view.standalone) == (ANSWER, REWRITTEN.standalone)
    # Each citation as its proof left it, and the sentences of the answer.
    assert stored.view.citations == apply_proof((CITED.citation,), PROVED.citations)
    assert stored.view.citations[0].certainty.reasons == ("figure_mismatch",)
    assert (stored.view.claims, stored.view.relates_method) == (PROVED.claims, "off")
    assert stored.view.sent == ANSWER_COMPLETED.sent
    # The answer and the question as understood are columns too.
    assert _query("SELECT answer, standalone, model_id FROM chat_turns") == [
        (ANSWER, REWRITTEN.standalone, "stub")
    ]


async def test_a_citation_is_stored_with_the_words_the_document_did_not_hold(turns):
    citation = make_citation(anchoring="mismatch", claimed="words of the model")
    events = (*PROGRESS[:3], DELTA, replace(CITED, citation=citation), FAILED)
    await _answer(turns, "turn-1", await _conversation(), *events)

    stored = await turns.find("turn-1")

    assert stored.status == "failed"
    assert stored.view.citations == (citation,)
    assert stored.view.citations[0].proof.passage.claimed == "words of the model"
    assert stored.view.answer == DELTA.text


async def test_the_history_given_to_a_model_is_the_turns_it_answered_to_the_end(turns):
    conversation = await _conversation()
    other = await _conversation("conv-2")
    await _answer(turns, "t1", conversation, question="First?")
    await _run_to_the_end(turns, "t2", conversation)
    await _answer(turns, "t3", conversation, *PROGRESS[:3], DELTA, FAILED, question="Failed?")
    await _answer(turns, "t4", conversation, *PROGRESS[:3], DELTA, CANCELLED, question="Stopped?")
    await _answer(turns, "t5", conversation, question="Fifth?")
    await _answer(turns, "t6", other, question="Elsewhere?")
    await turns.start(
        replace(make_turn("t7", "conv-1"), level="answer", question="Cut?"), conversation
    )
    await turns.interrupt_running(LATER)

    history = await turns.list_history("conv-1", 3)

    assert history == [
        AskHistoryEntry("user", "First?", level="answer"),
        AskHistoryEntry("assistant", ANSWER, level="answer"),
        AskHistoryEntry("user", "Fifth?", level="answer"),
        AskHistoryEntry("assistant", ANSWER, level="answer"),
    ]
    assert [entry.content for entry in await turns.list_history("conv-1", 1)] == ["Fifth?", ANSWER]
    assert await turns.list_history("conv-3", 3) == []


async def test_what_a_turn_read_is_also_stored_as_its_pins(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())

    ((pins, found, durations),) = _query("SELECT pins_json, found, durations_json FROM chat_turns")

    assert json.loads(pins) == [
        {
            "document_id": "doc-D1",
            "analysis_id": "analysis-D1",
            "applied_sequence": 3,
            "label": "D1",
        }
    ]
    assert (found, json.loads(durations)["total"]) == (1, 60)


async def test_the_labels_a_turn_gave_are_added_to_those_of_its_conversation(turns):
    conversation = await _conversation(labels={"doc-0": "D7"})

    await _run_to_the_end(turns, "turn-1", conversation)

    stored = await conversations.find("conv-1")
    # The document the turn showed, and what was there.
    assert stored.labels == {"doc-0": "D7", "doc-D1": "D1"}
    assert (stored.title, stored.updated_at) == (conversation.title, conversation.updated_at)


async def test_a_turn_that_showed_no_document_leaves_the_labels_as_they_are(turns):
    conversation = await _conversation(labels={"doc-0": "D1"})
    turn = (await turns.start(make_turn("turn-1"), conversation)).turn
    turn.open()
    turn.close(CANCELLED)

    assert await turns.finish(turn) is True

    assert (await conversations.find("conv-1")).labels == {"doc-0": "D1"}


async def test_the_last_completed_turn_of_a_conversation_is_found_past_those_cut_short(turns):
    one, two = await _conversation("conv-1"), await _conversation("conv-2")
    assert await turns.find_last_completed("conv-1") is None
    await _run_to_the_end(turns, "turn-1", one)
    second = await _run_to_the_end(turns, "turn-2", one)
    await _run_to_the_end(turns, "turn-3", one, FAILED)
    await _run_to_the_end(turns, "turn-4", two)
    await turns.start(make_turn("turn-5"), one)

    assert await turns.find_last_completed("conv-1") == second


async def test_a_turn_ends_once(turns):
    ended = await _run_to_the_end(turns, "turn-1", await _conversation())
    other = replace(ended, status="cancelled", view=EMPTY_VIEW)

    assert await turns.finish(other) is False

    assert await turns.find("turn-1") == ended


async def test_ending_a_turn_whose_conversation_is_gone_stores_nothing(turns):
    turn = (await turns.start(make_turn("turn-1"), await _conversation())).turn
    turn.open()
    turn.close(COMPLETED)
    await conversations.delete("conv-1")

    assert await turns.finish(turn) is False
    assert _query("SELECT COUNT(*) FROM chat_turns") == [(0,)]


async def test_the_turns_found_running_are_marked_interrupted(turns):
    one, two = await _conversation("conv-1"), await _conversation("conv-2")
    ended = await _run_to_the_end(turns, "turn-0", one)
    await turns.start(make_turn("turn-1", "conv-1"), one)
    await turns.start(make_turn("turn-2", "conv-2"), two)

    count = await turns.interrupt_running(LATER)

    assert (count, await turns.interrupt_running(LATER)) == (2, 0)
    for turn_id in ("turn-1", "turn-2"):
        stored = await turns.find(turn_id)
        assert (stored.status, stored.finished_at, stored.view) == (
            "interrupted",
            LATER,
            EMPTY_VIEW,
        )
    assert await turns.find("turn-0") == ended
    assert await turns.find_running_id("conv-1") is None
    # The conversation takes a new question.
    assert (await turns.start(make_turn("turn-3", "conv-1"), one)).turn.position == 3


# --- Rows of another build ---------------------------------------------------------


async def test_a_row_with_keys_missing_and_keys_unknown_is_still_a_turn(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())
    view = {
        "last_event_id": 4,
        "documents": [{"label": "D1", "document_id": "doc-1", "colour": "blue"}, "noise"],
        "reads": [{"ref": "#/texts/4", "title": "Maintenance"}],
        "sources": {"by_document": [{"label": "D1"}]},
        "citations": [{"n": 1}],
    }
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute(
            "UPDATE chat_turns SET view_json = ?, perimeter_json = ?, failure_json = ?, "
            "durations_json = ?",
            (json.dumps(view), '{"kind": "tag"}', '{"code": "ranker_failed"}', "{}"),
        )

    stored = await turns.find("turn-1")

    assert stored.perimeter == PerimeterSnapshot(kind="tag", label="", size=0, preparing=0)
    assert stored.view.last_event_id == 4
    (document,) = stored.view.documents
    assert (document.label, document.document_id, document.kept, document.title) == (
        "D1",
        "doc-1",
        False,
        "",
    )
    (read,) = stored.view.reads
    assert (read.ref, read.title, read.order, read.element_refs) == (
        "#/texts/4",
        "Maintenance",
        0,
        (),
    )
    assert stored.view.sources.totals.sections_total == 0
    assert stored.view.sources.by_document[0].label == "D1"
    assert (stored.view.candidates, stored.view.summary) == ((), None)
    # A citation whose proof cannot be read is not taken for a sound one.
    (citation,) = stored.view.citations
    assert (citation.n, citation.quote, citation.marks, citation.bbox) == (1, "", (), None)
    assert citation.proof.passage == PassageProof("mismatch", "", on_page=False)
    assert (citation.proof.extraction.status, citation.proof.figures) == ("unmeasured", None)
    assert citation.certainty.reasons == ("words_not_in_document",)
    assert stored.view.claims == ()
    assert (stored.view.answer, stored.view.standalone, stored.view.sent) == ("", None, None)
    assert (stored.failure.code, stored.failure.message) == ("ranker_failed", "")
    assert stored.durations.total == 0


async def test_a_view_that_is_not_json_reads_as_nothing_shown(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute("UPDATE chat_turns SET view_json = 'not json', failure_json = '[1]'")

    stored = await turns.find("turn-1")

    assert (stored.status, stored.view, stored.failure) == ("completed", EMPTY_VIEW, None)
    assert stored.question == make_turn().question


# --- What a re-check found (#493) ----------------------------------------------------

CHECKED_AT = T0 + timedelta(hours=1)
AGAINST = DocumentStanding("analysis-D1", 4)
RECHECKS = {
    1: Rechecked("moved", CHECKED_AT, AGAINST, ref="#/texts/9", page=3),
    2: Rechecked("changed", CHECKED_AT, AGAINST),
}


async def test_a_turn_never_rechecked_reads_with_no_recheck(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())

    assert (await turns.find("turn-1")).rechecks == {}
    assert _query("SELECT recheck_json FROM chat_turns") == [(None,)]


async def test_the_rechecks_of_a_turn_are_read_back_as_stored_and_touch_nothing_else(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())
    before = await turns.find("turn-1")

    await turns.save_recheck("turn-1", RECHECKS)

    stored = await turns.find("turn-1")
    assert stored.rechecks == RECHECKS
    assert replace(stored, rechecks={}) == before
    (listed,) = await turns.list_for_conversation("conv-1")
    assert listed.rechecks == RECHECKS


async def test_a_later_recheck_takes_the_place_of_the_earlier_one(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())
    await turns.save_recheck("turn-1", RECHECKS)
    later = {1: Rechecked("unchanged", CHECKED_AT, DocumentStanding("analysis-D1", 5))}

    await turns.save_recheck("turn-1", later)

    assert (await turns.find("turn-1")).rechecks == later


async def test_rechecks_of_a_turn_that_is_gone_are_stored_nowhere(turns):
    await turns.save_recheck("no-such-turn", RECHECKS)

    assert _query("SELECT COUNT(*) FROM chat_turns") == [(0,)]


@pytest.mark.parametrize(
    "stored",
    [
        "not json",
        "[1, 2]",
        '{"1": "changed"}',
        '{"one": {"result": "changed"}}',
        '{"1": {"result": "vanished", "checked_at": "2026-12-14T10:00:00+00:00",'
        ' "against": {"analysis_id": "a", "applied_sequence": 1}}}',
        '{"1": {"result": "changed", "checked_at": "yesterday",'
        ' "against": {"analysis_id": "a", "applied_sequence": 1}}}',
        '{"1": {"result": "changed", "checked_at": "2026-12-14T10:00:00+00:00"}}',
    ],
)
async def test_a_recheck_that_cannot_be_read_is_as_if_nobody_had_looked(turns, stored: str):
    await _run_to_the_end(turns, "turn-1", await _conversation())
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute("UPDATE chat_turns SET recheck_json = ?", (stored,))

    assert (await turns.find("turn-1")).rechecks == {}


async def test_a_recheck_that_can_be_read_is_kept_beside_one_that_cannot(turns):
    await _run_to_the_end(turns, "turn-1", await _conversation())
    await turns.save_recheck("turn-1", RECHECKS)
    with sqlite3.connect(database.DB_PATH) as db:
        (text,) = db.execute("SELECT recheck_json FROM chat_turns").fetchone()
        db.execute(
            "UPDATE chat_turns SET recheck_json = ?",
            (json.dumps(json.loads(text) | {"2": {"result": "changed"}, "3": 7}),),
        )

    assert (await turns.find("turn-1")).rechecks == {1: RECHECKS[1]}
