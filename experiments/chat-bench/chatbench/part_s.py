"""Part S — link 2b's validity (PREREGISTRATION.md §3.3, rule S1).

For each row, the claim (the first annotator answer as a sentence) is given
to a ranker as the question over the row's passages, exactly as the proof
step gives a sentence to the ranker. Two readings of the scores:

    AUROC          the rank relative score of each passage, evidence against
                   non-evidence, every (row, passage) pooled
    weak flag      `domain.proof.judge_relates`, the product's function, on a
                   balanced set of citations fixed by the seed: one evidence
                   passage and one non-evidence passage per row, each taken
                   as "the passage cited"
"""

from __future__ import annotations

import asyncio
import random
from typing import Any

from chatbench import stats
from chatbench.datasets import claim_of
from chatbench.ledger import LedgerRanker
from chatbench.rankers import build_ranker
from chatbench.rules import judge_rule, read_condition
from domain.proof import judge_relates


def _citations(row, seed: int) -> list[tuple[int, bool]]:
    """(handle, is evidence) of the two citations of a row."""
    handles = sorted(row.passages)
    gold = sorted(h for h in handles if h in row.gold)
    others = [h for h in handles if h not in row.gold]
    if not gold or not others:
        return []
    rng = random.Random(f"{seed}:{row.id}")
    return [(gold[0], True), (rng.choice(others), False)]


async def score_rows(
    ranker: Any, rows, claims: dict[str, str], passages: dict[str, dict[int, str]], seed: int
) -> list[dict]:
    """One record per row: the scores of its passages and the two judgements."""
    records = []
    for row in rows:
        handles = sorted(passages[row.id])
        texts = [passages[row.id][h] for h in handles]
        scores = list((await asyncio.to_thread(ranker.rank, claims[row.id], texts)).scores)
        relative = stats.rank_relative(scores)
        judged = []
        for handle, evidence in _citations(row, seed):
            status, _ = judge_relates(scores, [handles.index(handle)])
            judged.append({"handle": handle, "evidence": evidence, "relates": status})
        records.append(
            {
                "row": row.id,
                "pairs": [[r, h in row.gold] for r, h in zip(relative, handles, strict=True)],
                "citations": judged,
            }
        )
    return records


async def run_part_s(run, rows, french: list[dict], args) -> dict:
    claims = {row.id: claim_of(row) for row in rows}
    english = {row.id: row.passages for row in rows}
    by_id = {row.id: row for row in rows}
    french_rows = [by_id[f["id"]] for f in french if f["id"] in by_id]
    results: dict[str, Any] = {}
    for name in args.rankers:
        ranker = LedgerRanker(
            build_ranker(name, allow_download=args.allow_download, device=args.device),
            run.ledger,
            name=name,
        )
        results[name] = {"english": await score_rows(ranker, rows, claims, english, run.seed)}
        if french_rows:
            fr_claims = {f["id"]: f["claim_fr"] for f in french}
            fr_passages = {
                f["id"]: {int(k[1:]): v for k, v in f["passages_fr"].items()} for f in french
            }
            results[name]["french"] = await score_rows(
                ranker, french_rows, fr_claims, fr_passages, run.seed
            )
    return results


def _auroc(records: list[dict], seed: int, resamples: int) -> stats.Estimate:
    return stats.auroc_by_cluster(
        {r["row"]: [tuple(p) for p in r["pairs"]] for r in records}, seed=seed, resamples=resamples
    )


def _weak(records: list[dict]) -> dict:
    citations = [c for r in records for c in r["citations"]]
    flags = [c for c in citations if c["relates"] == "weak"]
    wrong = [c for c in citations if not c["evidence"]]
    return {
        "precision": stats.wilson(sum(1 for c in flags if not c["evidence"]), len(flags)),
        "recall": stats.wilson(sum(1 for c in wrong if c["relates"] == "weak"), len(wrong)),
        "unmeasured": sum(1 for c in citations if c["relates"] == "unmeasured"),
    }


def _weak_precision_diff(
    english: list[dict], french: list[dict], seed: int, resamples: int
) -> stats.Estimate:
    """French weak precision minus English, on the same rows, rows resampled."""

    def counts(records):
        return {
            r["row"]: (
                sum(1 for c in r["citations"] if c["relates"] == "weak" and not c["evidence"]),
                sum(1 for c in r["citations"] if c["relates"] == "weak"),
            )
            for r in records
        }

    rows = {r["row"] for r in french}
    return stats.paired_precision_diff(
        counts([r for r in english if r["row"] in rows]),
        counts(french),
        seed=seed,
        resamples=resamples,
    )


def summarise_s(results: dict, *, primary: str, seed: int, resamples: int) -> dict:
    metrics = {}
    for name, sets in results.items():
        metrics[name] = {}
        for language, records in sets.items():
            weak = _weak(records)
            metrics[name][language] = {
                "rows": len(records),
                "auroc": _auroc(records, seed, resamples).as_dict(),
                "weak_precision": weak["precision"].as_dict(),
                "weak_recall": weak["recall"].as_dict(),
                "unmeasured_citations": weak["unmeasured"],
            }
    return {"metrics": metrics, "rules": [_rule_s1(results, primary, seed, resamples).as_dict()]}


def _rule_s1(results: dict, primary: str, seed: int, resamples: int):
    sets = results.get(primary, {})
    english = sets.get("english", [])
    french = sets.get("french", [])
    conditions = [
        read_condition(
            f"{primary} AUROC, English", "level", 0.75, _auroc(english, seed, resamples)
        ),
        read_condition(
            f"{primary} weak precision, English", "level", 0.5, _weak(english)["precision"]
        ),
    ]
    notes = []
    if french:
        rows = {r["row"] for r in french}
        paired_english = {
            r["row"]: [tuple(p) for p in r["pairs"]] for r in english if r["row"] in rows
        }
        conditions.append(
            read_condition(
                "French − English AUROC (same rows)",
                "loss",
                0.05,
                stats.paired_auroc_diff(
                    paired_english,
                    {r["row"]: [tuple(p) for p in r["pairs"]] for r in french},
                    seed=seed,
                    resamples=resamples,
                ),
            )
        )
        conditions.append(
            read_condition(
                "French − English weak precision (same rows)",
                "loss",
                0.05,
                _weak_precision_diff(english, french, seed, resamples),
            )
        )
    else:
        notes.append("No French rows: the rule cannot be adopted.")
        conditions.append(read_condition("French − English", "loss", 0.05, stats.NONE))
    removed = "2b stays off and is removed (CHAT_PROOF_RELATES and judge_relates go)."
    return judge_rule(
        "S1 link 2b ships or is removed",
        tuple(conditions),
        {
            "adopted": "CHAT_PROOF_RELATES may default to on (§13.2).",
            "rejected": removed,
            "inconclusive": removed,
        },
        tuple(notes),
    )
