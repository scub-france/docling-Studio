"""Chat (#487): the view a turn's events add up to. Pure."""

from __future__ import annotations

from dataclasses import replace
from typing import get_args

import pytest

from domain.chat_events import ChatEvent, EventRecord, ProgressEvent, TerminalEvent, reduce_turn
from domain.chat_view import EMPTY_VIEW, TurnView
from tests.chat_samples import (
    ANSWER,
    ANSWER_COMPLETED,
    ANSWERED,
    CANCELLED,
    CITED,
    COMPLETED,
    DELTA,
    FAILED,
    MARK,
    NEXT_ROUND,
    OPENED,
    PROGRESS,
    PROVED,
    RANKED,
    REWRITTEN,
    SELECTED,
    SENT,
    SOURCES,
    SUMMARISED,
    SUMMARY,
    make_turn,
)

STARTED = make_turn().open().event
WHOLE_TURN = (STARTED, *PROGRESS, COMPLETED)
ANSWERED_TURN = (STARTED, *ANSWERED, ANSWER_COMPLETED)
ONE_OF_EACH = (
    STARTED,
    REWRITTEN,
    SELECTED,
    RANKED,
    OPENED,
    NEXT_ROUND,
    DELTA,
    CITED,
    SUMMARISED,
    PROVED,
    COMPLETED,
    FAILED,
    CANCELLED,
)


def _reduce(events, view: TurnView = EMPTY_VIEW, first: int = 1) -> TurnView:
    for number, event in enumerate(events, start=first):
        view = reduce_turn(view, EventRecord(number, event))
    return view


def test_the_samples_hold_one_of_each_event():
    kinds = {kind for group in get_args(ChatEvent) for kind in (get_args(group) or (group,))}

    assert {type(event) for event in ONE_OF_EACH} == kinds
    assert set(get_args(ProgressEvent)) | set(get_args(TerminalEvent)) < kinds


@pytest.mark.parametrize("event", ONE_OF_EACH, ids=lambda event: type(event).__name__)
def test_every_event_is_counted_and_gives_a_view(event):
    view = reduce_turn(EMPTY_VIEW, EventRecord(1, event))

    assert isinstance(view, TurnView)
    assert view.last_event_id == 1


def test_the_documents_selected_are_what_the_view_holds_of_them():
    view = _reduce([STARTED, SELECTED])

    assert (view.confidence, view.ranked, view.not_shown) == ("ok", 0, 0)
    assert (view.documents, view.skipped) == (SELECTED.documents, SELECTED.skipped)


def test_the_sections_ranked_are_what_the_view_holds_of_them():
    view = _reduce([STARTED, SELECTED, RANKED])

    assert (view.section_count, view.unreadable_sections) == (5, 1)
    assert view.candidates == RANKED.candidates
    assert view.documents == SELECTED.documents


def test_each_section_opened_is_added_after_the_others():
    view = _reduce([STARTED, *PROGRESS])

    assert [read.order for read in view.reads] == [1, 2]
    assert view.sources == SOURCES


def test_a_completed_turn_says_whether_it_found_and_sums_up():
    view = _reduce(WHOLE_TURN)

    assert (view.found, view.summary, view.last_event_id) == (True, SUMMARY, 7)


def test_the_answer_is_its_pieces_in_the_order_sent_and_a_citation_follows_its_mark():
    view = _reduce([STARTED, *ANSWERED[:-1]])

    assert view.answer == ANSWER
    assert view.citations == (CITED.citation,)
    assert view.standalone == REWRITTEN.standalone
    assert [(read.order, read.round) for read in view.reads] == [(1, 1), (2, 1)]


def test_the_proof_gives_each_citation_its_second_link_and_the_answer_its_sentences():
    before = _reduce([STARTED, *ANSWERED[:-1]])

    view = _reduce([STARTED, *ANSWERED])

    (born,), (citation,) = before.citations, view.citations
    assert (born.proof.figures, born.proof.relates, born.certainty.level) == (None, None, "solid")
    assert (citation.proof.figures, citation.proof.missing_figures) == ("mismatch", ("6",))
    assert citation.proof.relates == PROVED.citations[0].relates
    assert citation.certainty == PROVED.citations[0].certainty
    # What it was born with is as it was.
    assert (citation.proof.passage, citation.proof.extraction) == (
        born.proof.passage,
        born.proof.extraction,
    )
    assert (view.claims, view.relates_method) == (PROVED.claims, "off")


def test_a_proof_that_names_no_citation_of_the_view_changes_none():
    shown = _reduce([STARTED, SELECTED, RANKED, OPENED, DELTA, MARK, CITED])
    stray = replace(PROVED, citations=(replace(PROVED.citations[0], n=7),))

    assert reduce_turn(shown, EventRecord(8, stray)).citations == shown.citations


def test_a_new_round_changes_nothing_of_what_is_shown():
    shown = _reduce([STARTED, SELECTED, RANKED, OPENED])

    assert reduce_turn(shown, EventRecord(5, NEXT_ROUND)) == replace(shown, last_event_id=5)


def test_an_answered_turn_says_what_was_sent_to_its_model():
    view = _reduce(ANSWERED_TURN)

    assert (view.found, view.sent, view.answer) == (True, SENT, ANSWER)
    assert _reduce(WHOLE_TURN).sent.sections == 0


@pytest.mark.parametrize("ending", [FAILED, CANCELLED], ids=["failed", "cancelled"])
def test_a_turn_cut_short_keeps_the_answer_it_had_written(ending):
    written = _reduce([STARTED, SELECTED, RANKED, OPENED, DELTA, MARK, CITED])

    view = reduce_turn(written, EventRecord(8, ending))

    assert (view.answer, view.citations) == (ANSWER, (CITED.citation,))
    assert (view.found, view.summary, view.sent) == (None, None, None)


@pytest.mark.parametrize("ending", [FAILED, CANCELLED], ids=["failed", "cancelled"])
def test_a_turn_cut_short_keeps_what_it_showed_and_says_nothing_more(ending):
    shown = _reduce([STARTED, SELECTED, OPENED])

    view = reduce_turn(shown, EventRecord(4, ending))

    assert view == TurnView(
        last_event_id=4,
        confidence="ok",
        documents=SELECTED.documents,
        skipped=SELECTED.skipped,
        reads=(OPENED.read,),
    )


@pytest.mark.parametrize("turn", [WHOLE_TURN, ANSWERED_TURN], ids=["find", "answer"])
def test_events_sent_again_after_a_reconnection_change_nothing(turn):
    """A reader that had the first events, however many, and is sent them again."""
    whole = _reduce(turn)
    for cut in range(1, len(turn) + 1):
        partial = _reduce(turn[:cut])

        assert _reduce(turn[:cut], partial) == partial
        assert _reduce(turn, partial) == whole
        assert _reduce(turn[:cut], whole) == whole


def test_an_event_that_would_leave_a_gap_is_not_counted():
    shown = _reduce([STARTED, SELECTED])

    assert reduce_turn(shown, EventRecord(4, OPENED)) == shown


def test_the_same_events_always_give_the_same_view():
    assert _reduce(WHOLE_TURN) == _reduce(WHOLE_TURN)
    assert _reduce(WHOLE_TURN) is not EMPTY_VIEW
    assert TurnView() == EMPTY_VIEW
