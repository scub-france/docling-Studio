"""The Chat bench (#494): one command per part, and the dry run.

    bench.py all --dry-run                 every part on the synthetic fixture, stub model, BM25
    bench.py R|C|S|F|L [options]           one part, for real (see README.md)
    bench.py score runs/<part>-<name>      score a run again (R: with the hand grades)
    bench.py propose-figures --rows …      candidate sentences for part F, to label by hand
    bench.py pick-french --rows …          the 40 rows of part S to translate by hand

Run with the product's interpreter, from anywhere:

    document-parser/.venv/bin/python experiments/chat-bench/bench.py all --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from chatbench import BENCH_DIR, MASTER_SEED, fixture
from chatbench.datasets import (
    load_financebench,
    load_owner,
    load_rows,
    pick_french_rows,
    questions_from_dicts,
    read_jsonl,
    rows_from_dicts,
)
from chatbench.part_c import run_part_c, summarise_c
from chatbench.part_f import propose, run_part_f, summarise_f
from chatbench.part_l import run_part_l
from chatbench.part_r import (
    read_hand_grades,
    run_part_r,
    summarise_r,
    write_grading_sheet,
)
from chatbench.part_s import run_part_s, summarise_s
from chatbench.report import render
from chatbench.run import Run, open_run

INPUTS = BENCH_DIR / "inputs"
DRY_RESAMPLES = 400


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", help="run name (default: dry, or a timestamp)")
    parser.add_argument(
        "--dry-run", action="store_true", help="the synthetic fixture, stub model, BM25"
    )
    parser.add_argument(
        "--resamples", type=int, help="bootstrap resamples (default 10,000; dry run 400)"
    )
    parser.add_argument("--ollama-host", default="http://localhost:11434")
    parser.add_argument(
        "--price", help="dollars per million tokens 'in,out' for a hosted model (deviation)"
    )
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="let rankers download from the Hugging Face Hub (default: local cache only)",
    )
    parser.add_argument(
        "--device", choices=("cpu", "mps", "cuda"), help="force the rankers' device"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="part", required=True)

    every = sub.add_parser("all", help="every part, in order (the dry run)")
    _common(every)

    r = sub.add_parser("R", help="routing")
    _common(r)
    _library(r)
    r.add_argument(
        "--model", default="none", help="answer model for R1 (e.g. ollama:granite4.1:3b)"
    )
    r.add_argument("--judge-model", default="ollama:granite4.1:3b")
    r.add_argument("--multilingual", default="qwen3-reranker", help="arm R-QW's ranker; '' to skip")
    r.add_argument(
        "--no-prefilter-alternatives", dest="prefilter_alternatives", action="store_false"
    )
    r.add_argument("--l-run", help="a part L run folder, for the latency provisos of R2 and R3")

    c = sub.add_parser("C", help="citation contract")
    _common(c)
    c.add_argument(
        "--rows", default=str(BENCH_DIR.parents[1] / "experiments/ask-ft/data/eval_test.json")
    )
    c.add_argument("--limit", type=int)
    c.add_argument("--models", nargs="+", default=["ollama:granite4.1:3b", "ollama:qwen3:4b"])
    c.add_argument("--arms", nargs="+", default=["A", "B", "C", "D", "E"])
    c.add_argument("--attribution-ranker", default="granite", help="arm D's ranker")
    c.add_argument("--relates-ranker", default="granite", help="link 2b's ranker for arm B")
    c.add_argument("--llamacpp-url", help="a llama.cpp server for arm E (models llamacpp:<name>)")

    s = sub.add_parser("S", help="link 2b's validity")
    _common(s)
    s.add_argument(
        "--rows", default=str(BENCH_DIR.parents[1] / "experiments/ask-ft/data/eval_test.json")
    )
    s.add_argument("--french", default=str(INPUTS / "french_rows.jsonl"))
    s.add_argument("--rankers", nargs="+", default=["granite", "qwen3-reranker", "lexical"])
    s.add_argument("--primary", default="granite")

    f = sub.add_parser("F", help="figures check")
    _common(f)
    f.add_argument("--sentences", default=str(INPUTS / "figures_sentences.jsonl"))

    lat = sub.add_parser("L", help="latency")
    _common(lat)
    _library(lat)
    lat.add_argument(
        "--model", default="none", help="for time to first word (e.g. ollama:granite4.1:3b)"
    )
    lat.add_argument("--card-sizes", nargs="+", type=int, default=[100, 300, 500])
    lat.add_argument("--pooled", nargs="+", type=int, default=[4, 6, 8])
    lat.add_argument("--claims", nargs="+", type=int, default=[4, 8, 16])
    lat.add_argument("--questions", type=int, default=5, help="questions per timed run")
    lat.add_argument("--warmup", type=int, default=3)
    lat.add_argument("--repeats", type=int, default=30)
    lat.add_argument("--turn-repeats", type=int, default=10)
    lat.add_argument("--backfill-repeats", type=int, default=10)

    score = sub.add_parser("score", help="score a run again from its results.json")
    score.add_argument("folder")
    score.add_argument("--hand-grades", help="part R: the filled grading_sheet.csv")
    score.add_argument("--l-run", help="part R: a part L run folder")
    score.add_argument("--resamples", type=int)

    figures = sub.add_parser(
        "propose-figures", help="candidate sentences for part F, to label by hand"
    )
    figures.add_argument(
        "--rows", default=str(BENCH_DIR.parents[1] / "experiments/ask-ft/data/eval_test.json")
    )
    figures.add_argument("--count", type=int, default=80)
    figures.add_argument("--out", default=str(INPUTS / "figures_candidates.jsonl"))

    french = sub.add_parser("pick-french", help="the rows of part S to translate by hand")
    french.add_argument(
        "--rows", default=str(BENCH_DIR.parents[1] / "experiments/ask-ft/data/eval_test.json")
    )
    french.add_argument("--out", default=str(INPUTS / "french_rows.todo.jsonl"))
    return parser


def _library(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--library-db", help="the Studio database to copy (FinanceBench + distractors)"
    )
    parser.add_argument("--financebench", help="financebench_open_source.jsonl")
    parser.add_argument(
        "--page-base", type=int, choices=(0, 1), help="FinanceBench's page numbering (control R0)"
    )
    parser.add_argument("--owner", default=str(INPUTS / "owner_questions.jsonl"))
    parser.add_argument("--cross-encoder", default="granite")
    parser.add_argument("--k", type=int, default=4)
    parser.add_argument("--card-prefilter", type=int, default=100)


def _dry_defaults(args: argparse.Namespace) -> None:
    """Every model a stub, every ranker BM25: no host, no download."""
    if not args.dry_run:
        return
    for name, value in (
        ("cross_encoder", "lexical"),
        ("multilingual", ""),
        ("judge_model", "stub"),
        ("attribution_ranker", "lexical"),
        ("relates_ranker", "lexical"),
        ("rankers", ["lexical"]),
        ("primary", "lexical"),
        ("models", ["stub"]),
    ):
        if hasattr(args, name) or args.part == "all":
            setattr(args, name, value)
    if getattr(args, "model", None) not in (None,):
        args.model = "stub"
    for name, value in (
        ("warmup", 1),
        ("repeats", 3),
        ("turn_repeats", 2),
        ("backfill_repeats", 1),
        ("card_sizes", [3, 6, 12]),
        ("pooled", [2, 3]),
        ("claims", [2, 4]),
    ):
        setattr(args, name, value)


def _resamples(args) -> int:
    return args.resamples or (DRY_RESAMPLES if getattr(args, "dry_run", False) else 10_000)


def _finish(run: Run, records, summary: dict, arguments: dict) -> None:
    run.write_json("results.json", {"records": records, "summary": summary})
    config = run.read_json("config.json")
    ledger = run.ledger.summary()
    (run.folder / "report.md").write_text(
        render(run.part, config, summary, ledger), encoding="utf-8"
    )
    outcomes = ", ".join(f"{r['rule'].split()[0]} {r['outcome']}" for r in summary.get("rules", []))
    print(f"part {run.part}: {run.folder}  {outcomes}")


def _questions(args, run: Run) -> list:
    if args.dry_run:
        return questions_from_dicts(fixture.QUESTIONS, "fixture")
    if not (args.library_db and args.financebench and args.page_base is not None):
        sys.exit("R and L need --library-db, --financebench and --page-base (control R0)")
    run.note_input("library_db", Path(args.library_db))
    run.note_input("financebench", Path(args.financebench))
    questions = load_financebench(Path(args.financebench), page_base=args.page_base)
    owner = Path(args.owner)
    if owner.exists() and owner.read_text().strip():
        run.note_input("owner_questions", owner)
        questions += load_owner(owner)
    return questions


def _rows(args, run: Run) -> list:
    if args.dry_run:
        return rows_from_dicts(fixture.ROWS)
    run.note_input("rows", Path(args.rows))
    return load_rows(Path(args.rows), limit=getattr(args, "limit", None))


async def part_r(args) -> None:
    run = open_run("R", args.name, dry_run=args.dry_run)
    questions = _questions(args, run)
    run.write_config(vars(args))
    records = await run_part_r(run, questions, args)
    sheet = write_grading_sheet(run, records["answer"]) if records["answer"] else 0
    latency = _latency(args.l_run)
    summary = summarise_r(
        records, seed=run.seed, resamples=_resamples(args), k=args.k, latency=latency
    )
    summary["hand_grades_to_fill"] = sheet
    _finish(run, records, summary, vars(args))


def _latency(folder: str | None) -> dict | None:
    if not folder:
        return None
    found = json.loads((Path(folder) / "results.json").read_text())["records"]
    selected = found.get("documents_selected", {}).get("500", {})
    pooled = found.get("pooled", {})
    return {
        "documents_selected_500_ms": selected.get("median_ms"),
        "pooled_ms": {k: v.get("median_ms") for k, v in pooled.items()},
    }


async def part_c(args) -> None:
    run = open_run("C", args.name, dry_run=args.dry_run)
    rows = _rows(args, run)
    run.write_config(vars(args))
    records = await run_part_c(run, rows, args)
    _finish(
        run, records, summarise_c(records, seed=run.seed, resamples=_resamples(args)), vars(args)
    )


async def part_s(args) -> None:
    run = open_run("S", args.name, dry_run=args.dry_run)
    rows = _rows(args, run)
    if args.dry_run:
        french = fixture.FRENCH
    else:
        path = Path(args.french)
        french = read_jsonl(path) if path.exists() else []
        run.note_input("french", path if french else None)
    run.write_config(vars(args))
    records = await run_part_s(run, rows, french, args)
    _finish(
        run,
        records,
        summarise_s(records, primary=args.primary, seed=run.seed, resamples=_resamples(args)),
        vars(args),
    )


async def part_f(args) -> None:
    run = open_run("F", args.name, dry_run=args.dry_run)
    if args.dry_run:
        sentences = fixture.FIGURES
    else:
        path = Path(args.sentences)
        sentences = read_jsonl(path) if path.exists() else []
        run.note_input("sentences", path)
    unlabelled = [s["id"] for s in sentences if s.get("label") not in ("right", "wrong")]
    if unlabelled:
        sys.exit(f"Sentences without a hand label: {unlabelled[:5]}…")
    run.write_config(vars(args))
    records = run_part_f(sentences)
    _finish(run, records, summarise_f(records), vars(args))


async def part_l(args) -> None:
    run = open_run("L", args.name, dry_run=args.dry_run)
    questions = _questions(args, run)
    run.write_config(vars(args))
    records = await run_part_l(run, questions, args)
    _finish(run, records, {"metrics": records, "rules": []}, vars(args))


def score(args) -> None:
    folder = Path(args.folder)
    part = json.loads((folder / "config.json").read_text())["part"]
    config = json.loads((folder / "config.json").read_text())
    records = json.loads((folder / "results.json").read_text())["records"]
    resamples = args.resamples or (DRY_RESAMPLES if config["dry_run"] else 10_000)
    if part == "R":
        grades = (
            read_hand_grades(Path(args.hand_grades), folder / "grading_key.json")
            if args.hand_grades
            else None
        )
        summary = summarise_r(
            records,
            seed=MASTER_SEED,
            resamples=resamples,
            k=config["arguments"]["k"],
            hand_grades=grades,
            latency=_latency(args.l_run),
        )
    elif part == "C":
        summary = summarise_c(records, seed=MASTER_SEED, resamples=resamples)
    elif part == "S":
        summary = summarise_s(
            records, primary=config["arguments"]["primary"], seed=MASTER_SEED, resamples=resamples
        )
    elif part == "F":
        summary = summarise_f(records)
    else:
        summary = {"metrics": records, "rules": []}
    (folder / "results.json").write_text(
        json.dumps(
            {"records": records, "summary": summary}, indent=1, ensure_ascii=False, default=str
        )
    )
    ledger = _ledger_summary(folder)
    (folder / "report.md").write_text(render(part, config, summary, ledger), encoding="utf-8")
    print(
        f"scored {folder}: "
        + ", ".join(f"{r['rule'].split()[0]} {r['outcome']}" for r in summary["rules"])
    )


def _ledger_summary(folder: Path) -> dict:
    from chatbench.ledger import Ledger

    ledger = Ledger(None)
    path = folder / "ledger.jsonl"
    if path.exists():
        ledger.entries = read_jsonl(path)
    return ledger.summary()


def propose_figures(args) -> None:
    rows = load_rows(Path(args.rows))
    proposals = propose(rows, args.count, MASTER_SEED)
    Path(args.out).write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in proposals))
    print(
        f"{len(proposals)} candidates in {args.out}: read each, set 'label', copy the kept ones to "
        "inputs/figures_sentences.jsonl (30 right, 30 wrong)"
    )


def pick_french(args) -> None:
    rows = {row.id: row for row in load_rows(Path(args.rows))}
    chosen = pick_french_rows(list(rows.values()))
    todo = [
        {
            "id": i,
            "claim_en": rows[i].answers[0] if rows[i].answers else "",
            "passages_en": {f"E{h}": t for h, t in sorted(rows[i].passages.items())},
            "claim_fr": "",
            "passages_fr": {},
        }
        for i in chosen
    ]
    Path(args.out).write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in todo))
    print(
        f"{len(todo)} rows to translate in {args.out}; the translated file is inputs/french_rows.jsonl"
    )


PARTS = {"R": part_r, "C": part_c, "S": part_s, "F": part_f, "L": part_l}


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.WARNING)
    args = build_parser().parse_args(argv)
    if args.part == "score":
        return score(args)
    if args.part == "propose-figures":
        return propose_figures(args)
    if args.part == "pick-french":
        return pick_french(args)
    args.name = args.name or (
        "dry" if args.dry_run else datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    )
    if args.part == "all":
        if not args.dry_run:
            sys.exit("'all' runs only as a dry run: run each part for real on its own")
        for part in PARTS:
            sub = build_parser().parse_args([part, "--dry-run", "--name", args.name])
            _dry_defaults(sub)
            asyncio.run(PARTS[part](sub))
        return None
    _dry_defaults(args)
    asyncio.run(PARTS[args.part](args))
    return None


if __name__ == "__main__":
    main()
