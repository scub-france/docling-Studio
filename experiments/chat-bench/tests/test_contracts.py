"""The bench's own glue: the arms that change the contract, the judge's
reply, the figure grader, the row parser and the preregistration guard. And
the one thing that ties the bench to the product's text: the marker rule it
swaps must still be in the product's rules."""

from __future__ import annotations

import pytest

from chatbench import fixture, run
from chatbench.datasets import Question, claim_of, rows_from_dicts
from chatbench.judge import parse_picks
from chatbench.models import (
    NO_MARKER_RULE,
    POINTER_RULE,
    attribute_post_hoc,
    build_grammar,
    cut_into_units,
    materialise_pointers,
    swap_marker_rule,
)
from chatbench.part_r import grade_figures
from domain.ask import Ranking
from services.chat_prompt import CHAT_RULES


def test_the_product_rules_still_hold_the_marker_rule_the_arms_swap():
    for rule in (POINTER_RULE, NO_MARKER_RULE):
        swapped = swap_marker_rule(CHAT_RULES, rule)
        assert rule in swapped
        assert "exact words" not in swapped


def test_a_changed_contract_stops_the_arm():
    with pytest.raises(ValueError):
        swap_marker_rule("Rules:\n- something else\n", POINTER_RULE)


def test_passages_are_shown_as_numbered_units():
    prompt = "Excerpts:\n[E1] First sentence. Second sentence.\n[E2] Alone."
    shown, units = cut_into_units(prompt)
    assert "[E1.1] First sentence." in shown
    assert "[E1.2] Second sentence." in shown
    assert units[(2, 1)] == "Alone."


def test_a_pointer_becomes_the_words_of_its_unit_and_a_bad_one_cites_nothing():
    units = {(1, 2): 'It said "yes" [sic].'}
    reply, seen, invalid = materialise_pointers("FOUND\nYes [E1.2]. No [E1.9].", units)
    assert '[E1: "It said yes sic ."]' in reply
    assert "[E1.9]" not in reply
    assert (seen, invalid) == (2, 1)


class _FirstWins:
    def rank(self, question, passages):
        return Ranking(scores=tuple(float(question.count(p.split()[0])) for p in passages))


def test_post_hoc_attribution_cites_the_best_passage_of_each_sentence():
    passages = {1: "Filters clog.", 2: "Coils rust."}
    reply, attributed = attribute_post_hoc(
        'FOUND\nCoils rust [E1: "x"]. Filters clog.', passages, _FirstWins()
    )
    assert reply == "FOUND\nCoils rust. [E2] Filters clog. [E1]"
    assert attributed == 2


def test_post_hoc_leaves_a_not_found_alone():
    assert attribute_post_hoc("NOT FOUND\nNothing.", {1: "x"}, _FirstWins()) == (
        "NOT FOUND\nNothing.",
        0,
    )


def test_the_grammar_names_only_the_handles_shown():
    grammar = build_grammar([3, 1, 3])
    assert 'handle ::= "1" | "3"' in grammar
    assert '"FOUND\\n"' in grammar


def test_the_judge_reply_is_read_leniently_and_once_per_card():
    assert parse_picks("3, 1, 3 and 12", 10) == [2, 0]
    assert parse_picks("none of them", 10) == []


def _question(answer: str, kind: str = "single", source: str = "financebench") -> Question:
    return Question("q", "?", answer, "en", kind, ("doc",), {}, source)


class _Done:
    def __init__(self, answer: str, found: bool = True) -> None:
        self.answer, self.found = answer, found


def test_the_figure_grader():
    gold = _question("$1,577.00")
    assert grade_figures(gold, _Done("Capex was 1,577 million dollars ⟦1⟧."))
    assert grade_figures(gold, _Done("About 1,590."))  # within 1 %
    assert not grade_figures(gold, _Done("1,700."))
    assert not grade_figures(gold, _Done("", found=False))
    assert grade_figures(_question("No figure here"), _Done("1")) is None
    assert grade_figures(_question("x", source="owner"), _Done("1")) is None
    assert grade_figures(_question("", kind="unanswerable"), _Done("", found=False))


def test_a_row_is_parsed_back_into_its_sections():
    row = rows_from_dicts(fixture.ROWS)[0]
    assert [heading for heading, _ in row.sections] == ["Introduction", "Results"]
    assert row.gold == frozenset({3})
    assert row.passages[3].startswith("The filter lasted")
    assert claim_of(row) == "The filter lasted 6 months."


def test_without_git_the_rules_are_checked_by_their_hash(monkeypatch):
    monkeypatch.setattr(run, "_git", lambda *args: None)
    monkeypatch.delenv(run.SHA_VARIABLE, raising=False)
    with pytest.raises(run.RulesMovedError):
        run.check_preregistration()
    monkeypatch.setenv(run.SHA_VARIABLE, run.sha256(run.PREREGISTRATION))
    run.check_preregistration()


def test_a_real_run_refuses_rules_that_moved(monkeypatch):
    monkeypatch.setattr(run, "_git", lambda *args: "")
    with pytest.raises(run.RulesMovedError):
        run.check_preregistration()
    monkeypatch.setattr(
        run, "_git", lambda *args: "M PREREGISTRATION.md" if args[0] != "ls-files" else "x"
    )
    with pytest.raises(run.RulesMovedError):
        run.check_preregistration()
