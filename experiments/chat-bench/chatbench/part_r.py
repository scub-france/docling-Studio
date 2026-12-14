"""Part R — routing (PREREGISTRATION.md §3.1, rules R1–R4).

Three kinds of records, all over the library the run has open:

    ranking   the card ranker of an arm over every card of a perimeter, for
              each question: the rank of each gold document (recall@k)
    find      a whole turn without a model, per arm and first-round rule:
              the documents kept, the sections opened in round 1
    answer    a whole turn with a model, R-GR and R-GR-J: kept, opened,
              the answer, its grade, the seconds

Scoring is separate (`summarise_r`), so hand grades can be added later.
"""

from __future__ import annotations

import asyncio
import csv
import json
import random
import re
from pathlib import Path
from typing import Any

from chatbench import fixture, library, stats
from chatbench.judge import EchoJudge, JudgedRanker
from chatbench.ledger import LedgerModel, LedgerRanker, Price
from chatbench.models import build_model
from chatbench.rankers import build_ranker, with_prefilter
from chatbench.rules import judge_rule, read_condition
from chatbench.wiring import TurnSetup, build_turns, run_turn

KS = (1, 2, 3, 4, 6, 8)
ALTERNATIVE_PREFILTERS = (150, 200, 300)
FIRST_ROUNDS = ("per-document", "by-score")


# --- the library -----------------------------------------------------------------------------


async def open_library(run, args, questions) -> dict[str, str]:
    """The run's copy of the library, its cards built, FinanceBench tagged.
    Returns document id by name (file name, and file name without extension)."""
    path = run.folder / "library.db"
    if args.dry_run:
        await library.open_database(path, fresh=True)
        for at, (filename, _, built) in enumerate(fixture.build_fixture_documents()):
            await library.add_document(f"doc-{at}", filename, built.document, built.page_count)
    else:
        library.copy_database(Path(args.library_db), path)
        await library.open_database(path)
    await library.build_cards()
    names: dict[str, str] = {}
    for document in await library.list_documents():
        names[document.filename] = document.id
        names[document.filename.rsplit(".", 1)[0]] = document.id
    tagged = (
        fixture.TAGGED
        if args.dry_run
        else sorted({g for q in questions if q.source == "financebench" for g in q.gold_documents})
    )
    ids = sorted({names[name] for name in tagged if name in names})
    run.financebench_tag = (
        await library.tag_documents(ids, library.FINANCEBENCH_TAG) if ids else None
    )
    return names


def settings(run, questions, names) -> list[tuple[str, Any, list]]:
    """(name, perimeter, questions) of each setting: FinanceBench alone and
    the mixed library."""
    usable = [q for q in questions if all(g in names for g in q.gold_documents)]
    found = []
    if run.financebench_tag:
        alone = [
            q
            for q in usable
            if q.source in ("financebench", "fixture")
            and q.kind != "comparative"
            and q.gold_documents
            and all(g in fixture.TAGGED or q.source == "financebench" for g in q.gold_documents)
        ]
        found.append(("alone", library.tag_perimeter(run.financebench_tag), alone))
    found.append(("mixed", library.library_perimeter(), usable))
    return found


# --- arms ------------------------------------------------------------------------------------


def build_arms(run, args) -> dict[str, dict[str, Any]]:
    """Card and section rankers of each find-level arm."""

    def ranker(name):
        return LedgerRanker(
            build_ranker(name, allow_download=args.allow_download, device=args.device),
            run.ledger,
            name=name,
        )

    lexical = ranker("lexical")
    cross = ranker(args.cross_encoder)
    arms = {
        "R-BM25": {"cards": lexical, "sections": lexical},
        "R-GR": {"cards": with_prefilter(cross, args.card_prefilter), "sections": cross},
        "R-GR-ALL": {"cards": cross, "sections": cross},
    }
    if args.multilingual:
        multi = ranker(args.multilingual)
        arms["R-QW"] = {"cards": with_prefilter(multi, args.card_prefilter), "sections": multi}
    if args.prefilter_alternatives:
        for limit in ALTERNATIVE_PREFILTERS:
            arms[f"R-GR@{limit}"] = {
                "cards": with_prefilter(cross, limit),
                "sections": cross,
                "ranking_only": True,
            }
    return arms


# --- running ---------------------------------------------------------------------------------


async def run_part_r(run, questions, args) -> dict:
    names = await open_library(run, args, questions)
    arms = build_arms(run, args)
    records: dict[str, list] = {"ranking": [], "find": [], "answer": [], "excluded": []}
    for q in questions:
        missing = [g for g in q.gold_documents if g not in names]
        if missing:
            records["excluded"].append(
                {"question": q.id, "reason": "gold not in library", "missing": missing}
            )
    for setting, perimeter, chosen in settings(run, questions, names):
        scope = await library.perimeters().resolve(perimeter)
        positions = {d.document_id: at for at, d in enumerate(scope.documents)}
        passages = [d.card.passage for d in scope.documents]
        for arm, parts in arms.items():
            if parts.get("ranking_only") and setting != "mixed":
                continue
            for q in chosen:
                ranking = await asyncio.to_thread(parts["cards"].rank, q.question, passages)
                gold = [positions.get(names[g]) for g in q.gold_documents]
                records["ranking"].append(
                    {
                        "setting": setting,
                        "arm": arm,
                        "question": q.id,
                        "kind": q.kind,
                        "lang": q.lang,
                        "source": q.source,
                        "documents": len(passages),
                        "gold_ranks": [
                            stats.rank_of(ranking.scores, p) if p is not None else None
                            for p in gold
                        ],
                    }
                )
            if parts.get("ranking_only"):
                continue
            setup = TurnSetup(
                card_ranker=parts["cards"],
                section_ranker=parts["sections"],
                documents_per_turn=args.k,
                card_prefilter=args.card_prefilter,
            )
            turns = build_turns(setup)
            for first_round in FIRST_ROUNDS:
                for q in chosen:
                    record = await run_turn(turns, perimeter, q.question, first_round=first_round)
                    records["find"].append(
                        _find_record(setting, arm, first_round, q, record, names)
                    )
    if args.model != "none":
        records["answer"] = await _run_answers(run, args, questions, names)
    return records


def _gold_ids(q, names) -> list[str]:
    return [names[g] for g in q.gold_documents]


def _gold_section_read(q, names, opened, *, round_one: bool) -> bool | None:
    """A section of a gold document holding a gold page was opened."""
    pages = {names[g]: set(p) for g, p in q.gold_pages.items() if g in names}
    if not pages:
        return None
    return any(
        read.document_id in pages
        and any(read.page_start <= page <= read.page_end for page in pages[read.document_id])
        for read in opened
        if not round_one or read.round == 1
    )


def _find_record(setting, arm, first_round, q, record, names) -> dict:
    kept = [d.document_id for d in record.selected.documents if d.kept] if record.selected else []
    return {
        "setting": setting,
        "arm": arm,
        "first_round": first_round,
        "question": q.id,
        "kind": q.kind,
        "source": q.source,
        "failure": record.failure,
        "kept": kept,
        "gold": _gold_ids(q, names),
        "gold_section_read_round_1": _gold_section_read(q, names, record.opened, round_one=True),
        "seconds_to_documents": record.seconds_to_documents,
        "seconds": record.seconds_total,
    }


async def _run_answers(run, args, questions, names) -> list[dict]:
    """R-GR and R-GR-J at answer level, per-document first round, mixed library."""
    price = Price.parse(args.price)
    cross = LedgerRanker(
        build_ranker(args.cross_encoder, allow_download=args.allow_download, device=args.device),
        run.ledger,
        name=args.cross_encoder,
    )
    cards = with_prefilter(cross, args.card_prefilter)
    judge_model = (
        EchoJudge()
        if args.judge_model == "stub"
        else build_model(args.judge_model, ollama_host=args.ollama_host)
    )
    judged = JudgedRanker(
        cards, LedgerModel(judge_model, run.ledger, role="judge", price=price), top=10, keep=args.k
    )
    answer_model = LedgerModel(
        build_model(args.model, ollama_host=args.ollama_host),
        run.ledger,
        role="answer",
        price=price,
    )
    usable = [q for q in questions if all(g in names for g in q.gold_documents)]
    found = []
    for arm, card_ranker in (("R-GR", cards), ("R-GR-J", judged)):
        turns = build_turns(
            TurnSetup(
                card_ranker=card_ranker,
                section_ranker=cross,
                model=answer_model,
                documents_per_turn=args.k,
                card_prefilter=args.card_prefilter,
            )
        )
        for q in usable:
            record = await run_turn(turns, library.library_perimeter(), q.question)
            completed = record.completed
            found.append(
                {
                    **_find_record("mixed", arm, "per-document", q, record, names),
                    "gold_section_read_turn": _gold_section_read(
                        q, names, record.opened, round_one=False
                    ),
                    "found": bool(completed and completed.found),
                    "answer": completed.answer if completed else None,
                    "gold_answer": q.answer,
                    "question_text": q.question,
                    "figure_grade": grade_figures(q, completed),
                    "selection_ms": completed.durations.selection if completed else None,
                    "citations": len(record.citations),
                }
            )
    found.append({"judge": {"calls": judged.calls, "unparsed": judged.unparsed}})
    return found


# --- grading ---------------------------------------------------------------------------------

_FIGURE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> list[tuple[float, int]]:
    """(value, decimals) of every figure written in digits."""
    found = []
    for match in _FIGURE.finditer(text or ""):
        written = match.group().replace(",", "")
        try:
            found.append((float(written), len(written.split(".")[1]) if "." in written else 0))
        except ValueError:
            continue
    return found


def grade_figures(q, completed) -> bool | None:
    """§4: FinanceBench only. Correct when a figure of the answer is within
    1 % of the gold answer's first figure, or equal at its precision. None:
    graded by hand (no figure in the gold, the owner's set, unanswerable)."""
    if q.kind == "unanswerable":
        return not (completed and completed.found)
    if q.source not in ("financebench", "fixture"):
        return None
    gold = _numbers(q.answer)
    if not gold:
        return None
    if not (completed and completed.found and completed.answer):
        return False
    target, decimals = gold[0]
    for value, _ in _numbers(completed.answer):
        if abs(value - target) <= 0.01 * abs(target) or round(value, decimals) == target:
            return True
    return False


def write_grading_sheet(run, answers: list[dict]) -> int:
    """Answers that need a hand grade, arms hidden and shuffled by the seed:
    grading_sheet.csv to fill in, grading_key.json to unblind."""
    todo = [a for a in answers if "question" in a and a.get("figure_grade") is None]
    random.Random(run.seed).shuffle(todo)
    key = {}
    with (run.folder / "grading_sheet.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(
            ["blind_id", "question", "gold_answer", "answer", "grade (1 right, 0 wrong)"]
        )
        for at, a in enumerate(todo, start=1):
            blind = f"g{at:04d}"
            key[blind] = [a["arm"], a["question"]]
            writer.writerow([blind, a["question_text"], a["gold_answer"], a["answer"] or "", ""])
    run.write_json("grading_key.json", key)
    return len(todo)


def read_hand_grades(sheet: Path, key_path: Path) -> dict[tuple[str, str], bool]:
    key = json.loads(key_path.read_text(encoding="utf-8"))
    grades = {}
    with sheet.open(encoding="utf-8") as given:
        for row in csv.DictReader(given):
            mark = (row.get("grade (1 right, 0 wrong)") or "").strip()
            if mark in ("0", "1"):
                grades[tuple(key[row["blind_id"]])] = mark == "1"
    return grades


# --- scoring ---------------------------------------------------------------------------------


def summarise_r(
    records: dict,
    *,
    seed: int,
    resamples: int,
    k: int,
    hand_grades: dict | None = None,
    latency: dict | None = None,
) -> dict:
    metrics: dict[str, Any] = {
        "recall": _recall(records["ranking"]),
        "find": _find(records["find"]),
    }
    answers = [a for a in records.get("answer", []) if "question" in a]
    metrics["answer"] = _answers(answers, hand_grades or {}, seed, resamples)
    metrics["excluded"] = records.get("excluded", [])
    rules = [
        _rule_r1(answers, hand_grades or {}, seed, resamples),
        _rule_r2(records["ranking"], seed, resamples, k, latency),
        _rule_r3(records["ranking"], k, latency),
        _rule_r4(records["find"], seed, resamples),
    ]
    return {"metrics": metrics, "rules": [r.as_dict() for r in rules]}


def _ranked(ranking, setting, arm):
    return [
        r
        for r in ranking
        if r["setting"] == setting and r["arm"] == arm and r["kind"] != "unanswerable"
    ]


def _recall(ranking: list[dict]) -> dict:
    found: dict[str, dict] = {}
    for setting, arm in sorted({(r["setting"], r["arm"]) for r in ranking}):
        rows = _ranked(ranking, setting, arm)
        entry = {
            "questions": len(rows),
            "documents": max((r["documents"] for r in rows), default=0),
        }
        for k in (*KS, 50, 100) if arm == "R-BM25" else KS:
            entry[f"recall@{k}"] = stats.wilson(
                sum(stats.all_within(r["gold_ranks"], k) for r in rows), len(rows)
            ).as_dict()
        several = [r for r in rows if len(r["gold_ranks"]) > 1]
        if several:
            entry["comparative_any@4"] = stats.wilson(
                sum(stats.any_within(r["gold_ranks"], 4) for r in several), len(several)
            ).as_dict()
        found[f"{setting}|{arm}"] = entry
    return found


def _find(find: list[dict]) -> dict:
    found: dict[str, dict] = {}
    for key in sorted({(r["setting"], r["arm"], r["first_round"]) for r in find}):
        rows = [r for r in find if (r["setting"], r["arm"], r["first_round"]) == key]
        scored = [r for r in rows if r["gold_section_read_round_1"] is not None]
        kept = [r for r in rows if r["gold"]]
        found["|".join(key)] = {
            "questions": len(rows),
            "kept_recall": stats.wilson(
                sum(set(r["gold"]) <= set(r["kept"]) for r in kept), len(kept)
            ).as_dict(),
            "gold_section_read_round_1": stats.wilson(
                sum(bool(r["gold_section_read_round_1"]) for r in scored), len(scored)
            ).as_dict(),
            "median_seconds_to_documents": stats.median(
                [r["seconds_to_documents"] for r in rows if r["seconds_to_documents"] is not None]
            ),
            "failures": sum(1 for r in rows if r["failure"]),
        }
    return found


def _grades(answers, hand_grades) -> dict[tuple[str, str], bool]:
    grades = {}
    for a in answers:
        grade = (
            a["figure_grade"]
            if a["figure_grade"] is not None
            else hand_grades.get((a["arm"], a["question"]))
        )
        if grade is not None:
            grades[(a["arm"], a["question"])] = grade
    return grades


def _answers(answers, hand_grades, seed, resamples) -> dict:
    grades = _grades(answers, hand_grades)
    found = {}
    for arm in sorted({a["arm"] for a in answers}):
        mine = [a for a in answers if a["arm"] == arm]
        graded = [grades[(arm, a["question"])] for a in mine if (arm, a["question"]) in grades]
        found[arm] = {
            "questions": len(mine),
            "graded": len(graded),
            "accuracy": stats.wilson(sum(graded), len(graded)).as_dict(),
            "kept_recall": stats.wilson(
                sum(set(a["gold"]) <= set(a["kept"]) for a in mine if a["gold"]),
                sum(1 for a in mine if a["gold"]),
            ).as_dict(),
            "gold_section_read_turn": stats.wilson(
                sum(
                    bool(a["gold_section_read_turn"])
                    for a in mine
                    if a["gold_section_read_turn"] is not None
                ),
                sum(1 for a in mine if a["gold_section_read_turn"] is not None),
            ).as_dict(),
            "median_seconds": stats.median(
                [a["seconds"] for a in mine if a["seconds"] is not None]
            ),
            "failures": sum(1 for a in mine if a["failure"]),
        }
    return found


def _paired(answers, arm, value) -> dict[str, float]:
    return {a["question"]: value(a) for a in answers if a["arm"] == arm and value(a) is not None}


def _rule_r1(answers, hand_grades, seed, resamples):
    grades = _grades(answers, hand_grades)

    def kept(a):
        return float(set(a["gold"]) <= set(a["kept"])) if a["gold"] else None

    def graded(a):
        key = (a["arm"], a["question"])
        return float(grades[key]) if key in grades else None

    def seconds(a):
        return a["seconds"]

    base, judged = "R-GR", "R-GR-J"
    recall = stats.paired_diff(
        _paired(answers, base, kept), _paired(answers, judged, kept), seed=seed, resamples=resamples
    )
    accuracy = stats.paired_diff(
        _paired(answers, base, graded),
        _paired(answers, judged, graded),
        seed=seed,
        resamples=resamples,
    )
    # Seconds saved by the judge (negative: added), median of paired differences.
    saved = stats.paired_diff(
        _paired(answers, judged, seconds),
        _paired(answers, base, seconds),
        seed=seed,
        resamples=resamples,
        centre=stats.median,
    )
    return judge_rule(
        "R1 the listwise judge",
        (
            read_condition("recall@K, judge − ranker", "loss", 0.02, recall),
            read_condition("answer accuracy, judge − ranker", "gain", 0.05, accuracy),
            read_condition("median seconds saved by the judge (−added)", "loss", 3.0, saved),
        ),
        {
            "adopted": "The judge is adopted (a product change, its own issue).",
            "rejected": "The judge is not adopted; it stays in the bench.",
            "inconclusive": "The judge is not adopted; it stays in the bench.",
        },
    )


def _ranks(ranking, setting, arm) -> dict[str, list]:
    return {r["question"]: r["gold_ranks"] for r in _ranked(ranking, setting, arm)}


def _rule_r2(ranking, seed, resamples, k, latency):
    size = max((r["documents"] for r in ranking if r["setting"] == "mixed"), default=0)
    notes = [f"Mixed library: {size} documents."]
    bm25 = _ranks(ranking, "mixed", "R-BM25")
    conditions = []
    for limit in (100, *ALTERNATIVE_PREFILTERS):
        arm = "R-GR" if limit == 100 else f"R-GR@{limit}"
        mine = _ranks(ranking, "mixed", arm)
        if not mine:
            continue
        survive = stats.wilson(sum(stats.all_within(r, limit) for r in bm25.values()), len(bm25))
        loss = stats.paired_diff(
            {
                q: float(stats.all_within(r, k))
                for q, r in _ranks(ranking, "mixed", "R-GR-ALL").items()
            },
            {q: float(stats.all_within(r, k)) for q, r in mine.items()},
            seed=seed,
            resamples=resamples,
        )
        pair = (
            read_condition(f"BM25 recall@{limit} ≥ 0.98", "level", 0.98, survive),
            read_condition(f"recall@{k}, prefilter {limit} − no prefilter", "loss", 0.01, loss),
        )
        conditions.append((limit, pair))
    if size < 300:
        notes.append("Fewer than 300 documents: R2 is not decided (§2.1); 100 stays.")
        cells = (
            *(c for _, pair in conditions[:1] for c in pair),
            read_condition("library of at least 300 documents", "level", 300, stats.NONE),
        )
        return judge_rule("R2 CHAT_CARD_PREFILTER", cells, _r2_actions(100), tuple(notes))
    chosen = next(
        (limit for limit, pair in conditions if all(c.reading == "met" for c in pair)), None
    )
    first = conditions[0][1] if conditions else ()
    if chosen not in (None, 100):
        notes.append(f"100 fails; {chosen} is the smallest alternative that meets both.")
        if latency and latency.get("documents_selected_500_ms") is not None:
            notes.append(
                f"Time to documents.selected at 500 cards: {latency['documents_selected_500_ms']} ms "
                "(must be ≤ 2,000 ms)."
            )
        else:
            notes.append("Part L not given: the 2 s proviso is unchecked.")
    return judge_rule("R2 CHAT_CARD_PREFILTER", tuple(first), _r2_actions(chosen), tuple(notes))


def _r2_actions(chosen) -> dict:
    change = (
        f"CHAT_CARD_PREFILTER becomes {chosen}, if part L keeps it under 2 s at 500 cards."
        if chosen not in (None, 100)
        else "100 stays and the recall it costs is written in the design."
    )
    return {
        "adopted": "CHAT_CARD_PREFILTER stays 100.",
        "rejected": change,
        "inconclusive": "CHAT_CARD_PREFILTER stays 100.",
    }


def _rule_r3(ranking, k, latency):
    rows = _ranks(ranking, "mixed", "R-GR")
    recall = {
        kk: stats.wilson(sum(stats.all_within(r, kk) for r in rows.values()), len(rows))
        for kk in (4, 6, 8)
    }
    if not rows:
        return judge_rule(
            "R3 K",
            (read_condition("recall@4 ≥ recall@8 − 3 points", "level", 0, stats.NONE),),
            {"adopted": "", "rejected": "", "inconclusive": "K stays 4: nothing measured."},
        )
    target = recall[8].value - 0.03
    chosen = next(kk for kk in (4, 6, 8) if recall[kk].value >= target)
    # A choice between configurations on the same questions, not a test (§6 R3).
    gap = stats.Estimate(
        recall[4].value - target, recall[4].value - target, recall[4].value - target, len(rows)
    )
    note = f"recall@4 {recall[4].value:.3f}, @6 {recall[6].value:.3f}, @8 {recall[8].value:.3f}; K → {chosen}."
    if chosen != 4:
        note += (
            " Proviso: pooled section ranking over that many documents ≤ 1 s (part L: "
            f"{(latency or {}).get('pooled_ms', 'not given')})."
        )
    return judge_rule(
        "R3 K",
        (read_condition("recall@4 − (recall@8 − 3 points)", "level", 0.0, gap),),
        {
            "adopted": "K stays 4.",
            "rejected": f"K becomes {chosen}.",
            "inconclusive": "K stays 4.",
        },
        (note,),
    )


def _rule_r4(find, seed, resamples):
    def read(rule):
        return {
            r["question"]: float(r["gold_section_read_round_1"])
            for r in find
            if r["setting"] == "mixed"
            and r["arm"] == "R-GR"
            and r["first_round"] == rule
            and r["gold_section_read_round_1"] is not None
        }

    diff = stats.paired_diff(read("per-document"), read("by-score"), seed=seed, resamples=resamples)
    return judge_rule(
        "R4 the first round",
        (
            read_condition(
                "gold section read in round 1, by-score − per-document", "gain", 0.03, diff
            ),
        ),
        {
            "adopted": "The first round becomes by-score.",
            "rejected": "Per-document stays.",
            "inconclusive": "Per-document stays.",
        },
    )
