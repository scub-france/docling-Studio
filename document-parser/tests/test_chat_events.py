"""Chat (#487): the view a turn's events add up to. Pure."""

from __future__ import annotations

from typing import get_args

import pytest

from domain.chat_events import ChatEvent, EventRecord, ProgressEvent, TerminalEvent, reduce_turn
from domain.chat_view import EMPTY_VIEW, TurnView
from tests.chat_samples import (
    CANCELLED,
    COMPLETED,
    FAILED,
    OPENED,
    PROGRESS,
    RANKED,
    SELECTED,
    SOURCES,
    SUMMARISED,
    SUMMARY,
    make_turn,
)

STARTED = make_turn().open().event
WHOLE_TURN = (STARTED, *PROGRESS, COMPLETED)
ONE_OF_EACH = (STARTED, SELECTED, RANKED, OPENED, SUMMARISED, COMPLETED, FAILED, CANCELLED)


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


@pytest.mark.parametrize("cut", range(1, len(WHOLE_TURN) + 1))
def test_events_sent_again_after_a_reconnection_change_nothing(cut: int):
    """A reader that had the first `cut` events and is sent them again."""
    whole = _reduce(WHOLE_TURN)
    partial = _reduce(WHOLE_TURN[:cut])

    assert _reduce(WHOLE_TURN[:cut], partial) == partial
    assert _reduce(WHOLE_TURN, partial) == whole
    assert _reduce(WHOLE_TURN[:cut], whole) == whole


def test_an_event_that_would_leave_a_gap_is_not_counted():
    shown = _reduce([STARTED, SELECTED])

    assert reduce_turn(shown, EventRecord(4, OPENED)) == shown


def test_the_same_events_always_give_the_same_view():
    assert _reduce(WHOLE_TURN) == _reduce(WHOLE_TURN)
    assert _reduce(WHOLE_TURN) is not EMPTY_VIEW
    assert TurnView() == EMPTY_VIEW
