"""Part C — the citation contract (PREREGISTRATION.md §3.2, rules C1–C4).

Each Qasper row becomes a one-document library; each (model, arm) asks
every row's question over its document, through the product's turn, with
every passage in one round. Each citation is then scored against the row's
gold evidence handles, mapped to the elements the bench built.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from chatbench import library, stats
from chatbench.docs import Section, build_document
from chatbench.ledger import LedgerModel, Price
from chatbench.models import PointerOnlyModel, PointerStub, PostHocModel, build_model
from chatbench.rankers import build_ranker, scores_meaning
from chatbench.rules import judge_rule, read_condition
from chatbench.wiring import TurnSetup, build_turns, run_turn
from domain.anchors import normalise_quote
from domain.ask_citations import holds

ARMS = ("A", "B", "C", "D", "E")
_UNPARSED = re.compile(r"\[\s*[Ee]\d")
_MAX_SECTIONS = 12


async def build_rows_library(rows, run) -> dict[str, dict[str, Any]]:
    """One document per row; returns, by row id, its document id, the ref of
    each handle, and the text of each ref."""
    await library.open_database(run.folder / "rows.db", fresh=True)
    built: dict[str, dict[str, Any]] = {}
    for at, row in enumerate(rows):
        sections = [
            Section(heading, tuple(text for _, text in items)) for heading, items in row.sections
        ]
        document = build_document(row.id, f"Paper {at + 1}", sections)
        handles = [handle for _, items in row.sections for handle, _ in items]
        refs = dict(zip(handles, document.paragraph_refs, strict=True))
        doc_id = f"row-{at:04d}"
        await library.add_document(doc_id, f"{row.id}.pdf", document.document, document.page_count)
        built[row.id] = {
            "document_id": doc_id,
            "refs": {str(h): r for h, r in refs.items()},
            "texts": {refs[h]: text for h, text in row.passages.items()},
            "gold_refs": sorted(refs[h] for h in row.gold if h in refs),
            # Control C0: every gold handle maps to exactly one element.
            "c0": all(h in refs for h in row.gold) and len(set(refs.values())) == len(refs),
            "sections": len(row.sections),
        }
    return built


def _wrap(arm: str, model: Any, attribution_ranker: Any) -> Any:
    if arm == "C":
        return PointerOnlyModel(model)
    if arm == "D":
        return PostHocModel(model, attribution_ranker)
    return model


async def run_part_c(run, rows, args) -> list[dict]:
    built = await build_rows_library(rows, run)
    sections = min(max(b["sections"] for b in built.values()), _MAX_SECTIONS)
    records: list[dict] = []
    lexical = build_ranker("lexical")
    attribution = build_ranker(
        args.attribution_ranker, allow_download=args.allow_download, device=args.device
    )
    relates_name = args.relates_ranker
    relates = build_ranker(relates_name, allow_download=args.allow_download, device=args.device)
    for model_name in args.models:
        for arm in args.arms:
            if arm == "E" and not (model_name.startswith("llamacpp:") or model_name == "stub"):
                records.append({"model": model_name, "arm": arm, "skipped": "no grammar runtime"})
                continue
            base = build_model(
                model_name, ollama_host=args.ollama_host, llamacpp_url=args.llamacpp_url
            )
            if model_name == "stub" and arm == "C":
                base = PointerStub()
            model = _wrap(
                arm,
                LedgerModel(base, run.ledger, role=f"answer-{arm}", price=Price.parse(args.price)),
                attribution,
            )
            setup = TurnSetup(
                card_ranker=lexical,
                section_ranker=lexical,
                model=model,
                locator="quoted" if arm == "A" else "pointed",
                relates_ranker=relates if arm == "B" else None,
                # A lexical ranker never judges in the product; the dry run forces it, to
                # exercise the path.
                relates_scores_meaning=scores_meaning(relates_name) or args.dry_run,
                sections_per_round=sections,
                max_reads=sections,
            )
            turns = build_turns(setup)
            for row in rows:
                if not built[row.id]["c0"]:
                    records.append(
                        {"model": model_name, "arm": arm, "row": row.id, "excluded": "C0"}
                    )
                    continue
                record = await run_turn(
                    turns, library.document_perimeter(built[row.id]["document_id"]), row.question
                )
                records.append(_score_turn(model_name, arm, row, built[row.id], record))
            counters = getattr(model, "counters", None)
            if counters is not None:
                records.append({"model": model_name, "arm": arm, "counters": vars(counters)})
    return records


def _score_turn(model_name: str, arm: str, row, built: dict, record) -> dict:
    gold = set(built["gold_refs"])
    proved = {p.n: p for p in (record.proof.citations if record.proof else ())}
    citations = []
    for c in record.citations:
        text = built["texts"].get(c.ref) or " ".join(built["texts"].values())
        final = proved.get(c.n)
        certainty = final.certainty if final else c.certainty
        relates = final.relates.status if final else "unmeasured"
        citations.append(
            {
                "n": c.n,
                "ref": c.ref,
                "evidence": c.ref in gold,
                "anchoring": c.proof.passage.anchoring,
                "shown_held": holds(text, normalise_quote(c.quote)),
                "certainty": certainty.level,
                "reasons": list(certainty.reasons),
                "relates": relates,
                "figures": final.figures if final else None,
            }
        )
    completed = record.completed
    answer = completed.answer if completed else None
    return {
        "model": model_name,
        "arm": arm,
        "row": row.id,
        "failure": record.failure,
        "found": bool(completed and completed.found),
        "dropped_markers": completed.summary.dropped_markers if completed else 0,
        "unparsed_markers": bool(answer and _UNPARSED.search(answer)),
        "citations": citations,
        "seconds": round(record.seconds_total or 0.0, 3),
    }


def _turns(records: list[dict]) -> list[dict]:
    return [r for r in records if "row" in r and "excluded" not in r and "skipped" not in r]


def summarise_c(records: list[dict], *, seed: int, resamples: int) -> dict:
    """Every metric of §4 for part C, by model and arm, and rules C1–C4."""
    by_arm: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for record in _turns(records):
        by_arm[(record["model"], record["arm"])].append(record)
    metrics = {f"{m}|{a}": _arm_metrics(turns, seed, resamples) for (m, a), turns in by_arm.items()}
    models = sorted({m for m, _ in by_arm})
    rules = _rules(by_arm, models, seed, resamples)
    return {
        "metrics": metrics,
        "rules": [r.as_dict() for r in rules],
        "excluded": [r for r in records if "excluded" in r],
        "skipped": [r for r in records if "skipped" in r],
        "counters": [r for r in records if "counters" in r],
    }


def _counts(turns: list[dict], key) -> dict[str, tuple[int, int]]:
    return {
        t["row"]: (sum(1 for c in t["citations"] if key(c)), len(t["citations"])) for t in turns
    }


def _failure(turn: dict) -> bool:
    return turn["dropped_markers"] > 0 or turn["unparsed_markers"]


def _arm_metrics(turns: list[dict], seed: int, resamples: int) -> dict:
    found = [t for t in turns if t["found"]]
    cited = [len(t["citations"]) for t in found]
    infra = [t for t in turns if t["failure"] and t["failure"] != "deadline_exceeded"]
    metrics = {
        "rows": len(turns),
        "infrastructure_failures": len(infra),
        "evidence_precision": stats.precision_by_cluster(
            _counts(turns, lambda c: c["evidence"]), seed=seed, resamples=resamples
        ).as_dict(),
        "invented_quote_rate": stats.precision_by_cluster(
            _counts(turns, lambda c: not c["shown_held"]), seed=seed, resamples=resamples
        ).as_dict(),
        "invented_quotes": sum(1 for t in turns for c in t["citations"] if not c["shown_held"]),
        "verdict_found": stats.wilson(len(found), len(turns)).as_dict(),
        "citations_per_found_answer": (sum(cited) / len(cited)) if cited else None,
        "found_with_a_citation": stats.wilson(sum(1 for n in cited if n), len(cited)).as_dict(),
        "marker_failures": stats.wilson(sum(map(_failure, turns)), len(turns)).as_dict(),
        "anchoring": _tally(c["anchoring"] for t in turns for c in t["citations"]),
    }
    metrics["uncertain"] = _uncertain(turns, with_relation=True)
    metrics["uncertain_relation_off"] = _uncertain(turns, with_relation=False)
    weak = [c for t in turns for c in t["citations"] if c["relates"] == "weak"]
    metrics["weak_precision_on_real_citations"] = stats.wilson(
        sum(1 for c in weak if not c["evidence"]), len(weak)
    ).as_dict()
    return metrics


def _tally(values) -> dict[str, int]:
    found: dict[str, int] = defaultdict(int)
    for value in values:
        found[str(value)] += 1
    return dict(found)


def _uncertain(turns: list[dict], *, with_relation: bool) -> dict:
    """Precision and recall of `uncertain` against "not evidence", overall
    and per reason (C4)."""
    citations = [c for t in turns for c in t["citations"]]

    def reasons(c: dict) -> list[str]:
        return [r for r in c["reasons"] if with_relation or r != "weak_relation"]

    def score(flagged) -> dict:
        flags = [c for c in citations if flagged(c)]
        wrong = [c for c in citations if not c["evidence"]]
        return {
            "precision": stats.wilson(
                sum(1 for c in flags if not c["evidence"]), len(flags)
            ).as_dict(),
            "recall": stats.wilson(sum(1 for c in wrong if flagged(c)), len(wrong)).as_dict(),
        }

    found = {"any": score(lambda c: bool(reasons(c)))}
    for reason in sorted({r for c in citations for r in reasons(c)}):
        found[reason] = score(lambda c, reason=reason: reason in reasons(c))
    return found


def _rules(by_arm, models, seed, resamples):
    def counts(model, arm):
        return _counts(by_arm.get((model, arm), []), lambda c: c["evidence"])

    c1, c2 = [], []
    for model in models:
        diff = stats.paired_precision_diff(
            counts(model, "A"), counts(model, "B"), seed=seed, resamples=resamples
        )
        invented = sum(
            1 for t in by_arm.get((model, "B"), []) for c in t["citations"] if not c["shown_held"]
        )
        b_run = bool(by_arm.get((model, "B")))
        c1.append(read_condition(f"{model}: B − A evidence precision", "loss", 0.02, diff))
        c1.append(
            read_condition(
                f"{model}: B invented quotes",
                "zero",
                0,
                stats.Estimate(invented if b_run else None, None, None, 0),
            )
        )
        c2.append(
            read_condition(
                f"{model}: C − B evidence precision",
                "gain",
                0.05,
                stats.paired_precision_diff(
                    counts(model, "B"), counts(model, "C"), seed=seed, resamples=resamples
                ),
            )
        )
    notes = () if len(models) >= 2 else ("Run on fewer than two models: C1 and C2 need both.",)
    if len(models) < 2:
        c1.append(read_condition("second model", "level", 0, stats.NONE))
        c2.append(read_condition("second model", "level", 0, stats.NONE))
    rules = [
        judge_rule(
            "C1 B replaces A",
            tuple(c1),
            {
                "adopted": "B replaces A in Chat, as built.",
                "rejected": "§6.2 is reopened for the runtime that failed; the owner decides.",
                "inconclusive": "B stays; the interval is written in §6.2.",
            },
            notes,
        ),
        judge_rule(
            "C2 pointer only revisited",
            tuple(c2),
            {
                "adopted": "Pointer only (sentence ids) is revisited for Chat.",
                "rejected": "Pointer only is not revisited.",
                "inconclusive": "Pointer only is not revisited.",
            },
            notes,
        ),
        _rule_c3(by_arm, models, seed, resamples),
    ]
    return rules


def _rule_c3(by_arm, models, seed, resamples):
    readings = []
    for model in models:
        turns = by_arm.get((model, "B"), [])
        rate = stats.wilson(sum(map(_failure, turns)), len(turns))
        readings.append(read_condition(f"{model}: B marker failures > 5 %", "exceeds", 0.05, rate))
    worst = (
        next((c for c in readings if c.reading == "met"), None)
        or next((c for c in readings if c.reading == "inconclusive"), None)
        or (readings[0] if readings else read_condition("B", "exceeds", 0.05, stats.NONE))
    )
    conditions = [worst]
    notes = []
    for model in models:
        b = {t["row"]: float(_failure(t)) for t in by_arm.get((model, "B"), [])}
        e = {t["row"]: float(_failure(t)) for t in by_arm.get((model, "E"), [])}
        if e:
            conditions.append(
                read_condition(
                    f"{model}: E lowers marker failures (B − E)",
                    "gain",
                    0.0,
                    stats.paired_diff(e, b, seed=seed, resamples=resamples),
                )
            )
    if len(conditions) == 1:
        notes.append(
            "E not run: decided from B alone; an adopted outcome reads 'earned, unproven'."
        )
    return judge_rule(
        "C3 a grammar earns a port change",
        tuple(conditions),
        {
            "adopted": "The port change for a grammar is earned (§13.2).",
            "rejected": "No port change for a grammar.",
            "inconclusive": "No port change; the grammar issue stays after the cut line.",
        },
        tuple(notes),
    )
