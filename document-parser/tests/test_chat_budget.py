"""Chat (#489): the time of a turn. One object says where it went and
whether any is left. Pure: the moments are given."""

from __future__ import annotations

from datetime import timedelta

import pytest

from domain.chat_budget import DEADLINE_EXCEEDED, DEFAULT_BUDGET, ChatBudget
from domain.chat_events import TurnDurations
from domain.chat_failures import RETRYABLE, TurnAbortedError, TurnFailure
from tests.chat_samples import T0


def _after(seconds: float):
    return T0 + timedelta(seconds=seconds)


def test_the_bounds_of_a_turn_are_those_the_design_fixed():
    assert (
        ChatBudget(
            max_reads=8,
            shortlist_lines=24,
            max_citations=16,
            rewrite_timeout=15.0,
            proof_seconds=4.0,
            deadline_seconds=180.0,
            soft_share=0.6,
        )
        == DEFAULT_BUDGET
    )


def test_each_mark_gives_the_time_since_the_last_to_its_stage():
    watch = DEFAULT_BUDGET.start_watch(T0)

    watch.mark("selection", _after(0.4))
    watch.mark("ranking", _after(1.0))
    watch.mark("reading", _after(1.1))
    watch.mark("answering", _after(3.1))
    watch.mark("reading", _after(3.25))
    watch.mark("answering", _after(6.0))

    assert watch.read() == TurnDurations(
        selection=400, ranking=600, reading=250, answering=4750, proving=0, total=6000
    )
    assert watch.marked_at == _after(6.0)


def test_a_watch_that_was_never_marked_has_spent_nothing():
    assert DEFAULT_BUDGET.start_watch(T0).read() == TurnDurations(0, 0, 0, 0, 0, 0)


@pytest.mark.parametrize(("seconds", "closing"), [(107.9, False), (108.0, False), (108.1, True)])
def test_past_six_tenths_of_its_deadline_a_turn_is_closing(seconds: float, closing: bool):
    watch = ChatBudget(deadline_seconds=180).start_watch(T0)

    watch.mark("answering", _after(seconds))

    assert watch.is_closing is closing


def test_a_mark_past_the_hard_deadline_stops_the_turn_and_is_counted():
    watch = ChatBudget(deadline_seconds=180).start_watch(T0)
    watch.mark("reading", _after(180))

    with pytest.raises(TurnAbortedError) as stopped:
        watch.mark("answering", _after(180.001))

    assert stopped.value.failure == TurnFailure("deadline_exceeded", DEADLINE_EXCEEDED)
    assert watch.read().total == 180_001


def test_the_failures_asking_again_may_get_past_are_retryable():
    assert {"model_unavailable", "model_empty", "deadline_exceeded", "ranker_failed"} == RETRYABLE
    assert TurnFailure("deadline_exceeded", "").retryable
    assert not TurnFailure("nothing_readable", "").retryable
    assert not TurnFailure("internal", "").retryable
