"""Chat (#488): which documents a turn keeps, the order it opens their
sections in, and the labels it gives them. Pure rules."""

from __future__ import annotations

from dataclasses import replace

from domain.ask import Ranking
from domain.ask_ranking import build_standing
from domain.chat_selection import (
    MAX_STICKY,
    Choice,
    allocate_labels,
    build_shortlist,
    keep_documents,
    list_previous_documents,
    order_first_round,
)
from domain.chat_view import EMPTY_VIEW, MAX_DOCUMENT_CANDIDATES
from tests.chat_samples import make_citation, make_read


def _stand(*scores: float):
    return build_standing(Ranking(scores=scores))


def _kept(choices: tuple[Choice, ...]) -> list[tuple[int, str]]:
    return [(choice.position, choice.reason) for choice in choices if choice.kept]


def _aside(choices: tuple[Choice, ...]) -> list[int]:
    return [choice.position for choice in choices if not choice.kept]


def test_the_best_ranked_documents_are_kept_and_the_next_ones_are_set_aside():
    choices = keep_documents(_stand(1.0, 9.0, 5.0, 7.0, 3.0), sticky=[], keep=2)

    assert _kept(choices) == [(1, "ranked"), (3, "ranked")]
    assert _aside(choices) == [2, 4, 0]
    assert [choice.rank for choice in choices] == [1, 2, 3, 4, 5]
    # On 0..1, relative to the best and the worst of the turn.
    assert [choice.score for choice in choices] == [1.0, 0.75, 0.5, 0.25, 0.0]


def test_a_perimeter_smaller_than_what_is_kept_is_kept_whole():
    choices = keep_documents(_stand(2.0, 4.0), sticky=[], keep=4)

    assert _kept(choices) == [(1, "ranked"), (0, "ranked")]
    assert _aside(choices) == []


def test_a_document_of_the_turn_before_is_kept_though_the_ranking_leaves_it_out():
    choices = keep_documents(_stand(9.0, 7.0, 5.0, 3.0, 1.0), sticky=[4], keep=2)

    assert _kept(choices) == [(0, "ranked"), (1, "ranked"), (4, "previous")]
    assert _aside(choices) == [2, 3]
    # It keeps the rank and the score the ranking gave it.
    assert (choices[2].rank, choices[2].score) == (5, 0.0)


def test_a_document_of_the_turn_before_that_the_ranking_keeps_is_kept_as_ranked():
    choices = keep_documents(_stand(9.0, 7.0, 5.0), sticky=[1], keep=2)

    assert _kept(choices) == [(0, "ranked"), (1, "ranked")]


def test_no_more_than_two_documents_are_kept_for_the_turn_before_the_best_ranked_of_them():
    choices = keep_documents(_stand(9.0, 1.0, 2.0, 3.0, 4.0), sticky=[1, 2, 3, 4], keep=1)

    assert MAX_STICKY == 2
    assert _kept(choices) == [(0, "ranked"), (4, "previous"), (3, "previous")]
    assert _aside(choices) == [2, 1]


def test_eight_documents_are_shown_in_all_the_kept_ones_first():
    scores = tuple(float(20 - position) for position in range(20))

    choices = keep_documents(_stand(*scores), sticky=[18, 19], keep=4)

    assert MAX_DOCUMENT_CANDIDATES == 8
    assert _kept(choices) == [
        (0, "ranked"),
        (1, "ranked"),
        (2, "ranked"),
        (3, "ranked"),
        (18, "previous"),
        (19, "previous"),
    ]
    assert _aside(choices) == [4, 5]


def test_documents_the_ranker_cannot_tell_apart_keep_the_order_of_the_perimeter():
    choices = keep_documents(_stand(0.0, 0.0, 0.0), sticky=[], keep=2)

    assert _kept(choices) == [(0, "ranked"), (1, "ranked")]
    assert _aside(choices) == [2]


def test_the_first_round_opens_the_best_section_of_each_document_then_goes_by_score():
    # Two sections of "a", three of "b", one of "c"; by score: a's, then b's.
    owners = ["a", "a", "b", "b", "b", "c"]
    by_score = [1, 0, 3, 4, 2, 5]

    assert order_first_round(by_score, owners) == [1, 3, 5, 0, 4, 2]


def test_the_documents_are_opened_in_the_order_they_were_kept_whatever_their_sections_score():
    owners = ["a", "b", "b"]

    assert order_first_round([2, 1, 0], owners) == [0, 2, 1]


def test_over_one_document_the_first_round_goes_by_score():
    assert order_first_round([2, 0, 1], ["a", "a", "a"]) == [2, 0, 1]


def test_the_documents_of_a_turn_are_those_its_answer_cited_in_the_order_cited():
    reads = (replace(make_read(), document_id="c"), replace(make_read(), document_id="b"))
    citations = (
        replace(make_citation(1), document_id="b"),
        replace(make_citation(2), document_id="a"),
        replace(make_citation(3), document_id="b"),
    )

    view = replace(EMPTY_VIEW, reads=reads, citations=citations)

    assert list_previous_documents(view) == ("b", "a")
    # A document read and not cited was not leaned on.
    assert list_previous_documents(replace(EMPTY_VIEW, reads=reads)) == ()
    assert list_previous_documents(EMPTY_VIEW) == ()


def test_the_shortlist_is_the_best_ranked_sections_not_opened_yet():
    order = [4, 0, 3, 1, 2]

    assert build_shortlist(order, opened=[], limit=24) == (4, 0, 3, 1, 2)
    assert build_shortlist(order, opened=[4, 3], limit=24) == (0, 1, 2)
    assert build_shortlist(order, opened=[4, 3], limit=2) == (0, 1)
    assert build_shortlist(order, opened=order, limit=24) == ()
    assert build_shortlist([], opened=[], limit=24) == ()


def test_documents_are_labelled_in_the_order_they_come():
    assert allocate_labels({}, ["b", "a"]) == {"b": "D1", "a": "D2"}


def test_a_document_keeps_its_label_and_a_label_is_never_given_twice():
    known = allocate_labels({}, ["a", "b"])

    assert allocate_labels(known, ["c", "a"]) == {"c": "D3", "a": "D1"}
    # What the conversation had given is not changed by asking.
    assert known == {"a": "D1", "b": "D2"}
