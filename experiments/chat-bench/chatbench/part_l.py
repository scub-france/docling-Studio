"""Part L — latency (PREREGISTRATION.md §3.5): what replaces the estimates
of Appendix A.4, on the device the run is on.

Each measure: `warmup` untimed runs, then `repeats` timed ones; median and
p90 in milliseconds. Card sizes above the library's are made by drawing real
cards with replacement (the ranker's cost depends on length, not identity).
Wall-clock time, so the numbers are the machine's, not the seed's.
"""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, Any

from chatbench import library, stats
from chatbench.models import build_model
from chatbench.part_r import open_library
from chatbench.rankers import build_ranker, with_prefilter
from chatbench.wiring import TurnSetup, build_turns, run_turn
from domain.sentences import split_units
from services.chat_proof_service import MAX_RANKED_PASSAGES

if TYPE_CHECKING:
    from chatbench.datasets import Question


def _time(call, warmup: int, repeats: int) -> dict[str, float | None]:
    for _ in range(warmup):
        call()
    spent = []
    for _ in range(repeats):
        started = time.perf_counter()
        call()
        spent.append((time.perf_counter() - started) * 1000)
    return {
        "median_ms": stats.median(spent),
        "p90_ms": stats.percentile(spent, 90),
        "runs": repeats,
    }


async def _atime(call, warmup: int, repeats: int) -> list[float]:
    for _ in range(warmup):
        await call()
    found = []
    for _ in range(repeats):
        found.append(await call())
    return found


def _summary(values: list[float | None]) -> dict[str, float | None]:
    values = [v for v in values if v is not None]
    return {
        "median_ms": stats.median(values),
        "p90_ms": stats.percentile(values, 90),
        "runs": len(values),
    }


async def run_part_l(run, questions: list[Question], args) -> dict:
    rng = random.Random(run.seed)
    await open_library(run, args, questions)
    scope = await library.perimeters().resolve(library.library_perimeter())
    cards = [d.card.passage for d in scope.documents]
    asked = [q.question for q in questions][: max(1, args.questions)]
    cross = build_ranker(args.cross_encoder, allow_download=args.allow_download, device=args.device)
    found: dict[str, Any] = {
        "device": args.device or "auto",
        "library_documents": len(cards),
        "ranker": args.cross_encoder,
    }

    # Card pairs: the cross-encoder alone, and behind the product's prefilter.
    found["cards"] = {}
    for size in args.card_sizes:
        drawn = [rng.choice(cards) for _ in range(size)]
        alone = _time(
            lambda drawn=drawn: [cross.rank(q, drawn) for q in asked], args.warmup, args.repeats
        )
        alone["per_pair_ms"] = (
            alone["median_ms"] / (size * len(asked)) if alone["median_ms"] else None
        )
        filtered = with_prefilter(cross, args.card_prefilter)
        behind = _time(
            lambda f=filtered, drawn=drawn: [f.rank(q, drawn) for q in asked],
            args.warmup,
            args.repeats,
        )
        found["cards"][size] = {
            "no_prefilter": alone,
            f"prefilter_{args.card_prefilter}": behind,
            "questions_per_run": len(asked),
        }

    # Pooled sections of k documents, and section pairs.
    loader = library.loader()
    documents = [await loader.load(d.analysis_id) for d in scope.documents[: max(args.pooled)]]
    found["pooled"] = {}
    for k in args.pooled:
        pool = [s.passage for d in documents[:k] for s in d.outline.sections]
        timed = _time(
            lambda pool=pool: [cross.rank(q, pool) for q in asked], args.warmup, args.repeats
        )
        timed["sections"] = len(pool)
        timed["per_pair_ms"] = (
            timed["median_ms"] / (len(pool) * len(asked)) if pool and timed["median_ms"] else None
        )
        found["pooled"][k] = timed

    # The proof step: n claims, each against 24 passages, one ranker call each.
    passages = [s.passage for d in documents for s in d.outline.sections][:MAX_RANKED_PASSAGES]
    sentences = [u.text for p in passages for u in split_units(p, "text")] or asked
    found["proof"] = {}
    for n in args.claims:
        claims = [sentences[at % len(sentences)] for at in range(n)]
        found["proof"][n] = _time(
            lambda claims=claims: [cross.rank(c, passages) for c in claims],
            args.warmup,
            args.repeats,
        )

    # Time to documents.selected over perimeters of the sizes the library has.
    found["documents_selected"] = {}
    setup = TurnSetup(
        card_ranker=with_prefilter(cross, args.card_prefilter),
        section_ranker=cross,
        documents_per_turn=args.k,
        card_prefilter=args.card_prefilter,
    )
    turns = build_turns(setup)
    ids = [d.document_id for d in scope.documents]
    for size in args.card_sizes:
        if size > len(ids):
            found["documents_selected"][size] = {"skipped": f"library has {len(ids)} documents"}
            continue
        key = await library.tag_documents(rng.sample(ids, size), f"bench size {size}")

        async def once(key=key) -> float | None:
            record = await run_turn(turns, library.tag_perimeter(key), asked[0])
            return record.seconds_to_documents * 1000 if record.seconds_to_documents else None

        found["documents_selected"][size] = _summary(
            await _atime(once, args.warmup, args.turn_repeats)
        )

    # The card backfill, on the copy: every card dropped, then built again.
    async def backfill() -> float:
        from persistence.database import get_connection

        async with get_connection() as db:
            await db.execute("DELETE FROM document_cards")
            await db.commit()
        started = time.perf_counter()
        await library.build_cards()
        return (time.perf_counter() - started) * 1000

    found["backfill"] = {
        **_summary(await _atime(backfill, 0, args.backfill_repeats)),
        "analyses": len(ids),
    }

    # Time to the first event and the first word of an answer.
    if args.model != "none":
        model = build_model(args.model, ollama_host=args.ollama_host)
        answering = build_turns(
            TurnSetup(
                card_ranker=setup.card_ranker,
                section_ranker=cross,
                model=model,
                documents_per_turn=args.k,
                card_prefilter=args.card_prefilter,
            )
        )
        records = [
            await run_turn(answering, library.library_perimeter(), q)
            for q in (asked * args.turn_repeats)[: args.turn_repeats]
        ]
        found["first_event"] = _summary(
            [r.seconds_to_first_event * 1000 if r.seconds_to_first_event else None for r in records]
        )
        found["first_word"] = _summary(
            [r.seconds_to_first_word * 1000 if r.seconds_to_first_word else None for r in records]
        )
        found["turn_total"] = _summary(
            [r.seconds_total * 1000 if r.seconds_total else None for r in records]
        )
    return found
