"""How a condition is read, as PREREGISTRATION.md §5 fixes it."""

from __future__ import annotations

from chatbench.rules import decide, read_condition
from chatbench.stats import Estimate


def _e(value, low, high):
    return Estimate(value, low, high, 100)


def test_a_gain_needs_the_threshold_and_an_interval_off_zero():
    assert read_condition("g", "gain", 0.05, _e(0.06, 0.01, 0.11)).reading == "met"
    # At the threshold but the interval holds 0: not shown to be a gain.
    assert read_condition("g", "gain", 0.05, _e(0.06, -0.01, 0.13)).reading == "inconclusive"
    assert read_condition("g", "gain", 0.05, _e(0.01, -0.03, 0.04)).reading == "not met"


def test_a_tolerated_loss():
    assert read_condition("l", "loss", 0.02, _e(-0.01, -0.06, 0.04)).reading == "met"
    assert read_condition("l", "loss", 0.02, _e(-0.03, -0.08, 0.01)).reading == "inconclusive"
    assert read_condition("l", "loss", 0.02, _e(-0.06, -0.09, -0.03)).reading == "not met"


def test_a_level():
    assert read_condition("t", "level", 0.75, _e(0.76, 0.70, 0.81)).reading == "met"
    assert read_condition("t", "level", 0.75, _e(0.72, 0.68, 0.77)).reading == "inconclusive"
    assert read_condition("t", "level", 0.75, _e(0.65, 0.60, 0.70)).reading == "not met"


def test_zero_is_exact():
    assert read_condition("z", "zero", 0, _e(0.0, 0.0, 0.0)).reading == "met"
    assert read_condition("z", "zero", 0, _e(0.001, 0.0, 0.01)).reading == "not met"


def test_a_rate_that_exceeds():
    assert read_condition("x", "exceeds", 0.05, _e(0.07, 0.03, 0.11)).reading == "met"
    assert read_condition("x", "exceeds", 0.05, _e(0.02, 0.0, 0.04)).reading == "not met"
    assert read_condition("x", "exceeds", 0.05, _e(0.04, 0.01, 0.08)).reading == "inconclusive"


def test_unmeasured_conditions_leave_a_rule_inconclusive():
    unmeasured = read_condition("u", "level", 0.5, Estimate(None, None, None, 0))
    met = read_condition("t", "level", 0.5, _e(0.6, 0.5, 0.7))
    assert unmeasured.reading == "not measured"
    assert decide((met, unmeasured)) == "inconclusive"


def test_one_condition_not_met_rejects_a_rule():
    met = read_condition("t", "level", 0.5, _e(0.6, 0.5, 0.7))
    failed = read_condition("l", "loss", 0.02, _e(-0.06, -0.09, -0.03))
    assert decide((met, failed)) == "rejected"
    assert decide((met, met)) == "adopted"
