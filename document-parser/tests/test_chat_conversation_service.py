"""Chat (#487): the conversations and what asking a question does, over a
real database and the manual of the e2e suites."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import timedelta

import pytest

from domain.chat import (
    ChatOffError,
    ConversationNotFoundError,
    PerimeterEmptyError,
    QuestionInvalidError,
    TitleInvalidError,
    TurnRunningError,
)
from domain.models import Document
from domain.perimeter import Perimeter, PerimeterSnapshot
from domain.tags import Tag
from persistence import database
from persistence.document_repo import SqliteDocumentRepository
from persistence.tag_repo import SqliteTagRepository
from tests.chat_helpers import IN_MANUAL, TURN_1, TURN_2, ChatRig, build_chat, read_events
from tests.chat_library import BLANK, FILTER_QUESTION, MANUAL, GatedRanker, seed_library
from tests.chat_samples import T0, make_turn

FIRST = "00000000-0000-0000-0000-000000000001"
STEP = timedelta(milliseconds=250)


@pytest.fixture
async def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "conversations.db"))
    await seed_library()
    rig = build_chat()
    yield rig
    await rig.runner.shutdown()


@pytest.fixture
async def held(tmp_path, monkeypatch):
    """Chat whose turns wait in their ranking until the test lets them through."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "held.db"))
    await seed_library()
    ranker = GatedRanker()
    rig = build_chat(ranker=ranker)
    yield rig, ranker.gate
    ranker.gate.set()
    await rig.runner.shutdown()


async def _open(rig: ChatRig, perimeter: Perimeter = IN_MANUAL, title: str | None = None) -> str:
    return (await rig.service.create(perimeter, title)).conversation.id


async def _ask_and_wait(rig: ChatRig, conversation_id: str, turn_id: str = TURN_1, **options):
    admission = await rig.service.ask(
        conversation_id, turn_id, options.get("question", FILTER_QUESTION)
    )
    await rig.runner.settle(turn_id)
    return admission


async def _until_ranking(rig: ChatRig, turn_id: str) -> None:
    """The turn has said which documents it reads: it is at its ranking."""
    stream = await rig.runner.subscribe(turn_id)
    for _ in range(2):
        await asyncio.wait_for(anext(stream), 10)
    await stream.aclose()


def _count(table: str) -> int:
    with sqlite3.connect(database.DB_PATH) as db:
        return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- Conversations -----------------------------------------------------------------


async def test_a_conversation_is_created_over_its_perimeter_and_named_after_it(rig):
    described = await rig.service.create(IN_MANUAL, None)

    conversation = described.conversation
    assert (conversation.id, conversation.title, conversation.perimeter) == (FIRST, "", IN_MANUAL)
    assert (conversation.created_at, conversation.updated_at) == (T0, T0)
    assert described.perimeter_label == "manual.pdf"
    assert (await rig.service.read(FIRST)).conversation == conversation


async def test_a_title_given_at_creation_is_kept_and_checked(rig):
    described = await rig.service.create(IN_MANUAL, "  Heat pump  ")

    assert described.conversation.title == "Heat pump"
    with pytest.raises(TitleInvalidError):
        await rig.service.create(IN_MANUAL, "   ")
    assert _count("chat_conversations") == 1


async def test_each_perimeter_is_called_by_what_it_names_now(rig):
    await SqliteTagRepository().add([MANUAL], Tag("contrats", "Contrats"))

    library = await rig.service.create(Perimeter("library"), None)
    tag = await rig.service.create(Perimeter("tag", tag_key="contrats"), None)
    gone_tag = await rig.service.create(Perimeter("tag", tag_key="nulle-part"), None)
    gone_document = await rig.service.create(Perimeter("document", document_id="ghost"), None)

    assert [d.perimeter_label for d in (library, tag, gone_tag, gone_document)] == [
        "",
        "Contrats",
        "",
        "",
    ]


async def test_conversations_are_listed_page_by_page_the_last_changed_first(rig):
    ids = [await _open(rig, title=f"Number {n}") for n in range(5)]

    first = await rig.service.list_recent(2, None)
    second = await rig.service.list_recent(2, first.next_before)
    third = await rig.service.list_recent(2, second.next_before)

    pages = [
        [item.summary.conversation.id for item in page.items] for page in (first, second, third)
    ]
    assert pages == [ids[4:2:-1], ids[2:0:-1], ids[:1]]
    assert (first.next_before, third.next_before) == (T0 + 3 * STEP, None)
    assert {item.perimeter_label for item in first.items} == {"manual.pdf"}


async def test_a_page_holds_fifty_conversations_at_most_and_one_at_least(rig):
    for _ in range(3):
        await _open(rig)

    assert len((await rig.service.list_recent(0, None)).items) == 1
    assert len((await rig.service.list_recent(500, None)).items) == 3


async def test_the_list_counts_the_turns_and_names_the_one_that_runs(held):
    rig, gate = held
    conversation_id = await _open(rig)
    await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    (running,) = (await rig.service.list_recent(10, None)).items
    gate.set()
    await rig.runner.settle(TURN_1)
    (settled,) = (await rig.service.list_recent(10, None)).items

    assert (running.summary.turn_count, running.summary.running_turn_id) == (1, TURN_1)
    assert (settled.summary.turn_count, settled.summary.running_turn_id) == (1, None)


async def test_a_conversation_is_renamed(rig):
    conversation_id = await _open(rig)

    described = await rig.service.update(conversation_id, title=" Upkeep ", perimeter=None)

    assert (described.conversation.title, described.conversation.updated_at) == (
        "Upkeep",
        T0 + STEP,
    )
    assert (await rig.service.read(conversation_id)).conversation.title == "Upkeep"
    with pytest.raises(TitleInvalidError):
        await rig.service.update(conversation_id, title="x" * 121, perimeter=None)
    assert (await rig.service.read(conversation_id)).conversation.title == "Upkeep"


async def test_the_perimeter_of_the_next_question_is_changed_between_two_turns(rig):
    conversation_id = await _open(rig)
    await _ask_and_wait(rig, conversation_id)

    described = await rig.service.update(
        conversation_id, title=None, perimeter=Perimeter("document", document_id=BLANK)
    )

    assert described.perimeter_label == "scan.pdf"
    detail = await rig.service.read(conversation_id)
    assert detail.conversation.perimeter == Perimeter("document", document_id=BLANK)
    # The turn asked before keeps the perimeter it was asked over.
    assert detail.turns[0].perimeter == PerimeterSnapshot("document", "manual.pdf", 1)


async def test_the_perimeter_is_not_changed_while_a_turn_runs(held):
    rig, _ = held
    conversation_id = await _open(rig)
    await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    with pytest.raises(TurnRunningError) as refusal:
        await rig.service.update(conversation_id, title="Renamed", perimeter=Perimeter("library"))

    assert refusal.value.turn_id == TURN_1
    conversation = (await rig.service.read(conversation_id)).conversation
    assert (conversation.perimeter, conversation.title) == (IN_MANUAL, FILTER_QUESTION)


async def test_a_conversation_is_deleted_with_its_turns(rig):
    conversation_id = await _open(rig)
    await _ask_and_wait(rig, conversation_id)

    await rig.service.delete(conversation_id)

    assert (_count("chat_conversations"), _count("chat_turns")) == (0, 0)
    with pytest.raises(ConversationNotFoundError):
        await rig.service.read(conversation_id)


async def test_deleting_a_conversation_cancels_the_turn_it_runs(held):
    rig, _ = held
    conversation_id = await _open(rig)
    await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)
    await _until_ranking(rig, TURN_1)

    await asyncio.wait_for(rig.service.delete(conversation_id), 10)

    assert [type(r.event).__name__ for r in await read_events(rig, TURN_1)][-1] == "TurnCancelled"
    assert (_count("chat_conversations"), _count("chat_turns")) == (0, 0)


@pytest.mark.parametrize("action", ["read", "update", "delete", "ask"])
async def test_a_conversation_that_does_not_exist_is_said_so(rig, action: str):
    calls = {
        "read": lambda: rig.service.read("ghost"),
        "update": lambda: rig.service.update("ghost", title="x", perimeter=None),
        "delete": lambda: rig.service.delete("ghost"),
        "ask": lambda: rig.service.ask("ghost", TURN_1, FILTER_QUESTION),
    }

    with pytest.raises(ConversationNotFoundError):
        await calls[action]()


# --- Asking ------------------------------------------------------------------------


async def test_asking_starts_a_turn_and_returns_before_it_has_run(held):
    rig, gate = held
    conversation_id = await _open(rig)

    admission = await rig.service.ask(conversation_id, TURN_1, f"  {FILTER_QUESTION} ")

    turn = admission.turn
    assert (admission.created, turn.id, turn.status, turn.position) == (True, TURN_1, "running", 1)
    assert (turn.question, turn.level, turn.created_at) == (FILTER_QUESTION, "find", T0 + STEP)
    assert turn.perimeter == PerimeterSnapshot(kind="document", label="manual.pdf", size=1)
    assert turn.view.last_event_id == 1
    gate.set()
    await rig.runner.settle(TURN_1)
    assert (await rig.turns.find(TURN_1)).status == "completed"


async def test_the_first_question_names_the_conversation_and_labels_its_document(rig):
    conversation_id = await _open(rig)

    await _ask_and_wait(rig, conversation_id, question=f"{FILTER_QUESTION} " * 3)

    stored = await rig.conversations.find(conversation_id)
    assert stored.title == f"{FILTER_QUESTION} {FILTER_QUESTION}"[:60].rstrip()
    assert (stored.labels, stored.updated_at) == ({MANUAL: "D1"}, T0 + STEP)
    (document,) = (await rig.turns.find(TURN_1)).view.documents
    assert document.label == "D1"


async def test_a_conversation_read_holds_its_turns_oldest_first_as_they_ended(rig):
    conversation_id = await _open(rig)
    await _ask_and_wait(rig, conversation_id, TURN_1)
    await _ask_and_wait(
        rig, conversation_id, TURN_2, question="How long is the compressor covered?"
    )

    detail = await rig.service.read(conversation_id)

    assert [(t.id, t.position, t.status) for t in detail.turns] == [
        (TURN_1, 1, "completed"),
        (TURN_2, 2, "completed"),
    ]
    assert detail.running_turn_id is None
    assert [t.view.reads[0].title for t in detail.turns] == ["2 Maintenance", "3 Warranty"]
    assert list(detail.turns) == await rig.turns.list_for_conversation(conversation_id)


async def test_a_running_turn_is_read_as_its_events_so_far_have_built_it(held):
    rig, gate = held
    conversation_id = await _open(rig)
    await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)
    await _until_ranking(rig, TURN_1)

    detail = await rig.service.read(conversation_id)

    (turn,) = detail.turns
    assert (detail.running_turn_id, turn.status, turn.view.last_event_id) == (TURN_1, "running", 2)
    assert [d.label for d in turn.view.documents] == ["D1"]
    # Subscribing after what the view holds gives the rest, and only the rest.
    gate.set()
    rest = await read_events(rig, TURN_1, after=turn.view.last_event_id)
    assert [record.id for record in rest] == [3, 4, 5, 6, 7, 8]


async def test_the_same_turn_id_asked_twice_is_one_turn(held):
    rig, gate = held
    conversation_id = await _open(rig)
    first = await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)
    await _until_ranking(rig, TURN_1)

    while_running = await rig.service.ask(conversation_id, TURN_1.upper(), "Something else?")
    gate.set()
    await rig.runner.settle(TURN_1)
    once_over = await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    assert (first.created, while_running.created, once_over.created) == (True, False, False)
    assert (while_running.turn.question, while_running.turn.view.last_event_id) == (
        FILTER_QUESTION,
        2,
    )
    assert (once_over.turn.status, once_over.turn.view.last_event_id) == ("completed", 8)
    assert _count("chat_turns") == 1


async def test_a_question_asked_again_is_answered_even_if_its_document_is_gone_since(rig):
    conversation_id = await _open(rig)
    await _ask_and_wait(rig, conversation_id)
    await SqliteDocumentRepository().delete(MANUAL)

    again = await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    assert (again.created, again.turn.status) == (False, "completed")
    with pytest.raises(PerimeterEmptyError):
        await rig.service.ask(conversation_id, TURN_2, FILTER_QUESTION)


async def test_a_second_question_while_a_turn_runs_is_refused_with_the_id_of_that_turn(held):
    rig, gate = held
    conversation_id = await _open(rig)
    await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    with pytest.raises(TurnRunningError) as refusal:
        await rig.service.ask(conversation_id, TURN_2, "And the fins?")

    assert refusal.value.turn_id == TURN_1
    assert (_count("chat_turns"), rig.runner.peek(TURN_2)) == (1, None)
    gate.set()
    await rig.runner.settle(TURN_1)
    assert (await rig.service.ask(conversation_id, TURN_2, "And the fins?")).turn.position == 2


async def test_a_turn_left_running_in_the_database_does_not_hold_its_conversation(rig):
    """Its end was never stored and nothing runs it any more: the next
    question, a reload and a re-check all go through, without a restart."""
    conversation_id = await _open(rig)
    conversation = await rig.conversations.find(conversation_id)
    await rig.turns.start(make_turn(TURN_1, conversation_id), conversation)

    detail = await rig.service.read(conversation_id)
    assert (detail.running_turn_id, detail.turns[0].status) == (None, "interrupted")

    admission = await _ask_and_wait(rig, conversation_id, TURN_2, question="And the fins?")
    assert (admission.created, admission.turn.position) == (True, 2)
    assert (await rig.service.recheck(TURN_1)).turn.status == "interrupted"


async def test_two_questions_arriving_together_start_one_turn_and_refuse_the_other(held):
    rig, gate = held
    conversation_id = await _open(rig)

    outcomes = await asyncio.gather(
        rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION),
        rig.service.ask(conversation_id, TURN_2, "And the fins?"),
        return_exceptions=True,
    )

    started = [o for o in outcomes if not isinstance(o, Exception)]
    refused = [o for o in outcomes if isinstance(o, TurnRunningError)]
    assert (len(started), len(refused)) == (1, 1)
    assert refused[0].turn_id == started[0].turn.id
    assert _count("chat_turns") == 1
    gate.set()
    await rig.runner.settle(started[0].turn.id)


@pytest.mark.parametrize(
    ("turn_id", "question"),
    [(TURN_1, "   "), (TURN_1, "x" * 2001), ("not-a-uuid", FILTER_QUESTION)],
    ids=["an empty question", "an endless question", "a turn id that is no uuid"],
)
async def test_what_cannot_be_a_question_is_refused_and_nothing_is_stored(rig, turn_id, question):
    conversation_id = await _open(rig)

    with pytest.raises(QuestionInvalidError):
        await rig.service.ask(conversation_id, turn_id, question)

    assert _count("chat_turns") == 0
    assert (await rig.conversations.find(conversation_id)).title == ""


async def test_a_turn_id_of_another_conversation_is_refused(rig):
    one, two = await _open(rig), await _open(rig)
    await _ask_and_wait(rig, one)

    with pytest.raises(QuestionInvalidError):
        await rig.service.ask(two, TURN_1, FILTER_QUESTION)

    assert (await rig.service.read(two)).turns == ()


async def _add_unanalysed() -> Perimeter:
    await SqliteDocumentRepository().insert(
        Document(id="doc-new", filename="new.pdf", storage_path="/tmp/new.pdf")
    )
    return Perimeter("document", document_id="doc-new")


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("deleted", "document_gone"),
        ("unanalysed", "none_analysed"),
        ("library", "preparing"),
        ("tag", "tag_gone"),
    ],
)
async def test_a_perimeter_with_nothing_to_read_refuses_the_question_and_makes_no_turn(
    rig, case: str, reason: str
):
    perimeters = {
        "deleted": Perimeter("document", document_id="ghost"),
        "library": Perimeter("library"),
        "tag": Perimeter("tag", tag_key="contrats"),
    }
    perimeter = perimeters.get(case) or await _add_unanalysed()
    conversation_id = await _open(rig, perimeter)

    with pytest.raises(PerimeterEmptyError) as refusal:
        await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    assert refusal.value.reason == reason
    assert _count("chat_turns") == 0
    stored = await rig.conversations.find(conversation_id)
    assert (stored.title, stored.labels) == ("", {})


async def test_without_a_ranker_no_question_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "off.db"))
    await seed_library()
    rig = build_chat(ranker=None)
    conversation_id = await _open(rig)

    with pytest.raises(ChatOffError):
        await rig.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

    assert (rig.service.level, _count("chat_turns")) == ("off", 0)


async def test_a_document_that_turns_out_unreadable_makes_a_turn_that_failed_and_is_kept(rig):
    conversation_id = await _open(rig, Perimeter("document", document_id=BLANK))

    await _ask_and_wait(rig, conversation_id)

    (turn,) = (await rig.service.read(conversation_id)).turns
    assert (turn.status, turn.failure.code, turn.question) == (
        "failed",
        "nothing_readable",
        FILTER_QUESTION,
    )
    assert [s.reason for s in turn.view.skipped] == ["unreadable"]
    # A failed turn does not block the next question.
    await rig.service.update(conversation_id, title=None, perimeter=IN_MANUAL)
    assert (await _ask_and_wait(rig, conversation_id, TURN_2)).turn.position == 2
