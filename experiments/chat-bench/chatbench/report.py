"""The short report of a run, generated from its results: the rules first,
each with its outcome and the numbers it was read from, then the metrics,
then the ledger."""

from __future__ import annotations

from typing import Any


def _number(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.3f}" if abs(value) < 100 else f"{value:,.0f}"
    return str(value)


def format_estimate(estimate: dict) -> str:
    value, low, high = estimate.get("value"), estimate.get("low"), estimate.get("high")
    if value is None:
        return "not measured"
    if low is None or high is None:
        return f"{_number(value)} (n={estimate.get('n')})"
    return f"{_number(value)} [{_number(low)}, {_number(high)}] (n={estimate.get('n')})"


def _is_estimate(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {"value", "low", "high", "n"}


def _flatten(prefix: str, value: Any, rows: list[tuple[str, str]]) -> None:
    if _is_estimate(value):
        rows.append((prefix, format_estimate(value)))
    elif isinstance(value, dict):
        for key, inner in value.items():
            _flatten(f"{prefix} · {key}" if prefix else str(key), inner, rows)
    elif isinstance(value, list):
        rows.append(
            (
                prefix,
                f"{len(value)} item(s)" if value and isinstance(value[0], dict) else str(value),
            )
        )
    else:
        rows.append((prefix, _number(value)))


def render(part: str, config: dict, summary: dict, ledger: dict) -> str:
    lines = [
        f"# Chat bench — part {part}{' (DRY RUN: synthetic fixture, stub model)' if config.get('dry_run') else ''}",
        "",
        f"Commit `{config.get('commit', '')[:10]}` · preregistration sha256 "
        f"`{config.get('preregistration_sha256', '')[:12]}` · seed {config.get('seed')} · "
        f"{config.get('platform', '')}{' · Docker' if config.get('in_docker') else ''}",
        "",
        "Intervals are 95 %. Conditions are read as PREREGISTRATION.md §5 fixes it.",
        "",
    ]
    if config.get("dry_run"):
        lines += [
            "**These numbers measure nothing**: they come from the dry-run fixture and prove only that "
            "the harness runs end to end.",
            "",
        ]
    rules = summary.get("rules", [])
    if rules:
        lines += ["## Decision rules", "", "| Rule | Outcome | Action |", "|---|---|---|"]
        lines += [f"| {r['rule']} | **{r['outcome']}** | {r['action']} |" for r in rules]
        lines.append("")
        for r in rules:
            lines += [
                f"### {r['rule']}",
                "",
                "| Condition | Kind, threshold | Estimate | Reading |",
                "|---|---|---|---|",
            ]
            lines += [
                f"| {c['name']} | {c['kind']} {c['threshold']} | {format_estimate(c['estimate'])} | "
                f"{c['reading']} |"
                for c in r["conditions"]
            ]
            lines += [f"- {note}" for note in r.get("notes", [])]
            lines.append("")
    rows: list[tuple[str, str]] = []
    _flatten("", summary.get("metrics", {}), rows)
    lines += ["## Metrics", "", "| Metric | Value |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in rows]
    lines += [
        "",
        "## Ledger",
        "",
        f"Dollars: {ledger.get('dollars', 0)}",
        "",
        "| Call | Calls | Seconds | Tokens in | Tokens out | Dollars |",
        "|---|---|---|---|---|---|",
    ]
    for name, total in sorted(ledger.get("by_call", {}).items()):
        lines.append(
            f"| {name} | {total['calls']} | {total['seconds']:.1f} | {total['tokens_in']} | "
            f"{total['tokens_out']} | {total['dollars']:.4f} |"
        )
    return "\n".join(lines) + "\n"
