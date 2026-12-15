"""How a condition of a decision rule is read (PREREGISTRATION.md §5, §6).

    gain   "rises by at least X"     met: estimate ≥ X and the interval excludes 0
                                     not met: the interval's upper bound < X
    loss   "drops by at most m"      met: estimate ≥ −m
                                     not met: the interval's upper bound < −m
    level  "≥ T"                     met: estimate ≥ T
                                     not met: the interval's upper bound < T
    zero    "is 0"                   met only at exactly 0
    exceeds "a rate exceeds T"       met: estimate > T
                                     not met: the interval's upper bound ≤ T

Anything else is inconclusive. A rule is adopted when every condition is
met, rejected when one is not met, inconclusive otherwise; a condition that
could not be measured makes the rule inconclusive.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from chatbench.stats import Estimate

Kind = Literal["gain", "loss", "level", "zero", "exceeds"]
Reading = Literal["met", "not met", "inconclusive", "not measured"]
Outcome = Literal["adopted", "rejected", "inconclusive"]


@dataclass(frozen=True)
class Condition:
    name: str
    kind: Kind
    threshold: float
    estimate: Estimate
    reading: Reading = "not measured"

    def as_dict(self) -> dict:
        found = asdict(self)
        found["estimate"] = self.estimate.as_dict()
        return found


def read_condition(name: str, kind: Kind, threshold: float, estimate: Estimate) -> Condition:
    return Condition(name, kind, threshold, estimate, _read(kind, threshold, estimate))


def _read(kind: Kind, threshold: float, estimate: Estimate) -> Reading:
    value, low, high = estimate.value, estimate.low, estimate.high
    if value is None:
        return "not measured"
    if kind == "zero":
        return "met" if value == 0 else "not met"
    if kind == "gain":
        if value >= threshold and low is not None and low > 0:
            return "met"
        if high is not None and high < threshold:
            return "not met"
        return "inconclusive"
    if kind == "loss":
        if value >= -threshold:
            return "met"
        if high is not None and high < -threshold:
            return "not met"
        return "inconclusive"
    if kind == "level":
        if value >= threshold:
            return "met"
        if high is not None and high < threshold:
            return "not met"
        return "inconclusive"
    if kind == "exceeds":
        # A failure rate said to exceed T: met when the estimate does; not
        # met when the whole interval is at or under T.
        if value > threshold:
            return "met"
        if high is not None and high <= threshold:
            return "not met"
        return "inconclusive"
    raise ValueError(f"Unknown condition kind: {kind}")


@dataclass(frozen=True)
class RuleOutcome:
    rule: str
    outcome: Outcome
    conditions: tuple[Condition, ...]
    # What is done, as the preregistration fixes it for this outcome.
    action: str
    notes: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "outcome": self.outcome,
            "action": self.action,
            "conditions": [c.as_dict() for c in self.conditions],
            "notes": list(self.notes),
        }


def decide(conditions: tuple[Condition, ...]) -> Outcome:
    readings = [c.reading for c in conditions]
    if any(r == "not met" for r in readings):
        return "rejected"
    if readings and all(r == "met" for r in readings):
        return "adopted"
    return "inconclusive"


def judge_rule(
    rule: str,
    conditions: tuple[Condition, ...],
    actions: dict[Outcome, str],
    notes: tuple[str, ...] = (),
) -> RuleOutcome:
    outcome = decide(conditions)
    return RuleOutcome(rule, outcome, conditions, actions[outcome], notes)
