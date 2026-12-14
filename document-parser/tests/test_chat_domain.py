"""Chat (#487), the domain: the life of a turn, a conversation and its
labels, a perimeter. Pure: no database, no clock, no task."""

from __future__ import annotations

from dataclasses import replace

import pytest

from domain.ask import QUESTION_MAX_CHARS
from domain.chat import (
    TERMINAL,
    Conversation,
    DocumentPin,
    QuestionInvalidError,
    TitleInvalidError,
    TurnClosedError,
    TurnRunningError,
    check_question,
    check_turn_id,
)
from domain.chat_events import SectionOpened, TurnStarted
from domain.chat_view import EMPTY_VIEW, Sent
from domain.perimeter import Perimeter, PerimeterError
from tests.chat_samples import (
    ANSWER,
    ASKED_AT,
    CANCELLED,
    CITED,
    COMPLETED,
    DELTA,
    DURATIONS,
    ENDED_AT,
    FAILED,
    FAILURE,
    MARK,
    OPENED,
    PROGRESS,
    SELECTED,
    make_document,
    make_read,
    make_turn,
)

ENDINGS = {"completed": COMPLETED, "failed": FAILED, "cancelled": CANCELLED}


def _running():
    turn = make_turn()
    turn.open()
    return turn


# --- A turn ----------------------------------------------------------------------


def test_a_turn_starts_running_and_shows_nothing():
    turn = make_turn()

    assert (turn.status, turn.view, turn.is_over) == ("running", EMPTY_VIEW, False)
    assert (turn.failure, turn.durations, turn.finished_at) == (None, None, None)


def test_opening_a_turn_sends_its_first_event_made_of_the_turn_itself():
    turn = make_turn()

    record = turn.open()

    assert record.id == 1
    assert record.event == TurnStarted(
        turn_id="turn-1",
        conversation_id="conv-1",
        position=1,
        question=turn.question,
        level="find",
        perimeter=turn.perimeter,
        created_at=ASKED_AT,
        protocol=1,
    )
    assert turn.view.last_event_id == 1


def test_a_turn_a_model_answers_says_who_writes_and_who_the_excerpts_go_to():
    turn = replace(make_turn(), level="answer", model_id="claude", remote_provider="anthropic")

    started = turn.open().event

    assert (started.level, started.model_id, started.remote_provider) == (
        "answer",
        "claude",
        "anthropic",
    )
    assert (make_turn().model_id, make_turn().remote_provider) == (None, None)


@pytest.mark.parametrize("ending", [FAILED, CANCELLED], ids=["failed", "cancelled"])
def test_a_turn_cut_short_says_what_it_had_sent_its_model(ending):
    """A hosted provider had the excerpts all the same: the reader is told."""
    turn = replace(make_turn(), level="answer", model_id="claude", remote_provider="anthropic")
    turn.open()
    for event in (SELECTED, OPENED, SectionOpened(make_read(2))):
        turn.advance(event)

    last = turn.close(ending).event

    assert last.sent == Sent("anthropic", 2, 1)
    assert turn.view.sent == Sent("anthropic", 2, 1)


@pytest.mark.parametrize("level", ["find", "answer"])
def test_a_turn_cut_short_that_sent_nothing_says_nothing_was_sent(level):
    turn = replace(make_turn(), level=level, remote_provider="anthropic")
    turn.open()
    turn.advance(SELECTED)
    if level == "find":
        turn.advance(OPENED)

    assert turn.close(FAILED).event.sent is None
    assert turn.view.sent is None


def test_a_turn_cut_short_keeps_the_answer_and_the_citations_it_had_shown():
    turn = _running()
    for event in (SELECTED, OPENED, DELTA, MARK, CITED):
        turn.advance(event)

    turn.close(FAILED)

    assert (turn.status, turn.view.answer) == ("failed", ANSWER)
    assert turn.view.citations == (CITED.citation,)
    with pytest.raises(TurnClosedError):
        turn.advance(DELTA)


def test_the_events_of_a_turn_are_numbered_without_a_gap():
    turn = _running()

    numbers = [turn.advance(event).id for event in PROGRESS]
    last = turn.close(COMPLETED)

    assert [*numbers, last.id] == [2, 3, 4, 5, 6, 7]
    assert turn.view.last_event_id == 7


def test_a_turn_shows_what_its_events_said():
    turn = _running()
    for event in PROGRESS:
        turn.advance(event)

    assert turn.view.documents == SELECTED.documents
    assert [read.order for read in turn.view.reads] == [1, 2]


@pytest.mark.parametrize("status", sorted(ENDINGS))
def test_a_turn_ends_the_way_its_last_event_says(status: str):
    turn = _running()

    turn.close(ENDINGS[status])

    assert (turn.status, turn.is_over, turn.finished_at) == (status, True, ENDED_AT)
    assert turn.failure == (FAILURE if status == "failed" else None)
    assert turn.durations == (DURATIONS if status == "completed" else None)
    assert turn.view.found is (True if status == "completed" else None)


@pytest.mark.parametrize("status", sorted(ENDINGS))
def test_a_turn_that_ended_keeps_what_it_had_shown(status: str):
    turn = _running()
    turn.advance(SELECTED)
    turn.advance(OPENED)

    turn.close(ENDINGS[status])

    assert turn.view.documents == SELECTED.documents
    assert turn.view.reads == (OPENED.read,)


@pytest.mark.parametrize("status", sorted(TERMINAL))
def test_a_turn_that_is_over_takes_no_event_and_ends_no_second_time(status: str):
    turn = replace(_running(), status=status)
    before = turn.view

    with pytest.raises(TurnClosedError):
        turn.advance(OPENED)
    for ending in ENDINGS.values():
        with pytest.raises(TurnClosedError):
            turn.close(ending)
    with pytest.raises(TurnClosedError):
        turn.open()

    assert (turn.status, turn.view) == (status, before)


def test_a_turn_takes_nothing_before_its_first_event():
    turn = make_turn()

    with pytest.raises(TurnClosedError):
        turn.advance(SELECTED)
    with pytest.raises(TurnClosedError):
        turn.close(CANCELLED)

    assert turn.view == EMPTY_VIEW


def test_a_turn_starts_once():
    turn = _running()

    with pytest.raises(TurnClosedError):
        turn.open()

    assert turn.view.last_event_id == 1


def test_a_turn_pins_the_analysis_and_the_saved_edits_of_each_document_it_read():
    turn = _running()
    turn.advance(
        replace(SELECTED, documents=(make_document("D1"), make_document("D2", kept=False)))
    )

    assert turn.pins == (DocumentPin("doc-D1", "analysis-D1", 3, "D1"),)


def test_a_turn_copied_does_not_share_what_comes_after():
    turn = _running()
    copy = replace(turn)

    copy.advance(SectionOpened(make_read()))
    copy.close(CANCELLED)

    assert (turn.status, turn.view.reads, turn.view.last_event_id) == ("running", (), 1)


# --- What is asked ----------------------------------------------------------------


def test_a_question_is_kept_without_the_spaces_around_it():
    assert check_question("  Where is the filter?\n") == "Where is the filter?"


@pytest.mark.parametrize("text", ["", "   \n", "x" * (QUESTION_MAX_CHARS + 1)])
def test_an_empty_or_endless_question_is_refused(text: str):
    with pytest.raises(QuestionInvalidError):
        check_question(text)


def test_a_question_may_be_as_long_as_the_limit():
    assert len(check_question("x" * QUESTION_MAX_CHARS)) == QUESTION_MAX_CHARS


def test_a_turn_id_is_a_uuid_read_in_one_form():
    assert check_turn_id("00000000-0000-4000-8000-00000000000A") == (
        "00000000-0000-4000-8000-00000000000a"
    )


@pytest.mark.parametrize("text", ["", "turn-1", "1234"])
def test_a_turn_id_that_is_not_a_uuid_is_refused(text: str):
    with pytest.raises(QuestionInvalidError):
        check_turn_id(text)


# --- A conversation ---------------------------------------------------------------


def _conversation(**fields) -> Conversation:
    return Conversation(
        id="conv-1",
        perimeter=Perimeter("library"),
        created_at=ASKED_AT,
        updated_at=ASKED_AT,
        **fields,
    )


def test_a_conversation_without_a_title_takes_the_start_of_its_first_question():
    conversation = _conversation()

    conversation.record_question("How  often should the\nwater filter be replaced, " * 4, ENDED_AT)
    named = conversation.title
    conversation.record_question("And the fins?", ENDED_AT)

    assert named == "How often should the water filter be replaced, How often sho"
    assert len(named) == 60
    assert conversation.title == named
    assert conversation.updated_at == ENDED_AT


def test_a_question_does_not_rename_a_conversation_that_has_a_title():
    conversation = _conversation(title="Upkeep")

    conversation.record_question("How often?", ENDED_AT)

    assert conversation.title == "Upkeep"


def test_renaming_keeps_the_title_as_typed_without_the_spaces_around():
    conversation = _conversation()

    conversation.rename("  Heat   pump upkeep ", ENDED_AT)

    assert (conversation.title, conversation.updated_at) == ("Heat pump upkeep", ENDED_AT)


@pytest.mark.parametrize("title", ["", "   ", "x" * 121])
def test_a_title_is_one_to_120_characters(title: str):
    conversation = _conversation(title="Upkeep")

    with pytest.raises(TitleInvalidError):
        conversation.rename(title, ENDED_AT)

    assert (conversation.title, conversation.updated_at) == ("Upkeep", ASKED_AT)


def test_the_perimeter_changes_between_two_turns():
    conversation = _conversation()

    conversation.set_perimeter(Perimeter("tag", tag_key="contrats"), ENDED_AT, running_turn_id=None)

    assert conversation.perimeter == Perimeter("tag", tag_key="contrats")
    assert conversation.updated_at == ENDED_AT


def test_the_perimeter_does_not_change_while_a_turn_runs():
    conversation = _conversation()

    with pytest.raises(TurnRunningError) as refusal:
        conversation.set_perimeter(
            Perimeter("document", document_id="doc-1"), ENDED_AT, running_turn_id="turn-9"
        )

    assert refusal.value.turn_id == "turn-9"
    assert (conversation.perimeter, conversation.updated_at) == (Perimeter("library"), ASKED_AT)


# --- A perimeter ------------------------------------------------------------------


@pytest.mark.parametrize(
    "perimeter",
    [
        Perimeter("library"),
        Perimeter("tag", tag_key="contrats"),
        Perimeter("document", document_id="doc-1"),
    ],
)
def test_a_perimeter_is_the_library_one_tag_or_one_document(perimeter: Perimeter):
    assert perimeter.kind in ("library", "tag", "document")


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "tag"},
        {"kind": "tag", "tag_key": ""},
        {"kind": "document"},
        {"kind": "library", "tag_key": "contrats"},
        {"kind": "library", "document_id": "doc-1"},
        {"kind": "tag", "tag_key": "contrats", "document_id": "doc-1"},
        {"kind": "document", "document_id": "doc-1", "tag_key": "contrats"},
        {"kind": "everything"},
    ],
    ids=str,
)
def test_a_perimeter_names_what_its_kind_needs_and_nothing_else(fields: dict):
    with pytest.raises(PerimeterError):
        Perimeter(**fields)
