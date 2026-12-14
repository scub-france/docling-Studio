"""From a ranker's scores to what a turn reads and shows (#462).

The ranker scores every candidate once. Everything after that is fixed
rules: the order sections are opened in, how many per round, when the turn
stops, which candidates the reader is shown. The model never chooses a
section.

Pure functions over positions in the list of candidates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask import AskCandidate, AskSources, Ranking

if TYPE_CHECKING:
    from domain.ask import AskConfidence, AskRead
    from domain.ask_sections import AskSection

# Candidates sent with a turn: enough to see what else was close, few enough
# to read at a glance.
MAX_CANDIDATES = 8


@dataclass(frozen=True)
class Standing:
    """Where the candidates stand after the ranking: their positions, best
    first, and the score of each position on 0..1."""

    order: list[int]
    scores: list[float]


@dataclass(frozen=True)
class ReadingBudget:
    """How much a turn reads: `per_round` sections a round, and never more
    than `max_reads` in all."""

    per_round: int
    max_reads: int


def order_by_score(scores: tuple[float, ...]) -> list[int]:
    """Positions, best score first. Equal scores keep the reading order."""
    return sorted(range(len(scores)), key=lambda position: -scores[position])


def normalise_scores(scores: tuple[float, ...]) -> list[float]:
    """Scores on 0..1, relative to the best and the worst of this turn.

    A ranker's scale means nothing to a reader (a logit, a BM25 sum); the
    share of the way from the worst candidate to the best does. Alone, a
    candidate is the best; all equal, none stands out.
    """
    if not scores:
        return []
    if len(scores) == 1:
        return [1.0]
    low, high = min(scores), max(scores)
    if high <= low:
        return [0.0] * len(scores)
    return [round((score - low) / (high - low), 4) for score in scores]


def build_standing(ranking: Ranking) -> Standing:
    return Standing(order=order_by_score(ranking.scores), scores=normalise_scores(ranking.scores))


def judge_confidence(ranking: Ranking) -> AskConfidence:
    """ "low" when the ranker scores "no section answers" at least as high as
    its best section. It is shown, and stops nothing: whether the text
    answers is decided by reading it."""
    if ranking.none_score is None or not ranking.scores:
        return "ok"
    return "low" if ranking.none_score >= max(ranking.scores) else "ok"


def merge_rankings(first: Ranking, second: Ranking) -> Ranking:
    """Two rankings of the same passages by the same ranker, for two wordings
    of one question: each passage keeps its better score, and "no passage
    answers" holds only as far as both wordings say so."""
    scores = tuple(max(a, b) for a, b in zip(first.scores, second.scores, strict=True))
    nones = [r.none_score for r in (first, second) if r.none_score is not None]
    return Ranking(scores=scores, none_score=min(nones) if nones else None)


def plan_reading(ranked: list[int], forced: list[int]) -> list[int]:
    """The order sections are opened in: the ones asked for, then by rank."""
    return [*forced, *(position for position in ranked if position not in forced)]


def move_up(queue: list[int], already_read: int, wanted: list[int]) -> list[int]:
    """The reading order once the model has said where it would look next:
    the sections it named come first among those not opened yet, in the order
    it gave. What was read stays read; a section that is not in the queue (out
    of the scope asked) is not added to it."""
    opened, waiting = queue[:already_read], queue[already_read:]
    ahead = [position for position in dict.fromkeys(wanted) if position in waiting]
    return [*opened, *ahead, *(position for position in waiting if position not in ahead)]


def take_round(
    queue: list[int], already_read: int, budget: ReadingBudget, *, forced: int = 0
) -> list[int]:
    """The sections of the next round, empty when the turn has read enough.

    The first round opens every section asked for, even past the budget's
    `per_round`; never past its `max_reads`.
    """
    per_round = budget.per_round
    size = max(per_round, forced) if already_read == 0 else per_round
    size = min(size, budget.max_reads - already_read)
    return queue[already_read : already_read + size] if size > 0 else []


def fit_round(
    batch: list[int], sections: tuple[AskSection, ...], *, read_tokens: int, budget: int
) -> list[int]:
    """The sections of a round that fit what a model can be sent at once.

    In the order given: the first always, then each next one while the reads
    add up within `budget` tokens. A section costs what reading it spends,
    `read_tokens` at most. The ones left out stay first in line for the
    next round.
    """
    kept: list[int] = []
    spent = 0
    for position in batch:
        cost = min(sections[position].est_tokens, read_tokens)
        if kept and spent + cost > budget:
            break
        kept.append(position)
        spent += cost
    return kept


def select_candidates(
    sections: tuple[AskSection, ...],
    standing: Standing,
    read: list[int],
    *,
    limit: int = MAX_CANDIDATES,
) -> tuple[AskCandidate, ...]:
    """The candidates shown: the ones read, in the order read, then the best
    of the others, `limit` in all."""
    ranked, scores = standing.order, standing.scores
    rank_of = {position: rank for rank, position in enumerate(ranked, start=1)}
    shown = [*read, *(position for position in ranked if position not in read)][:limit]
    return tuple(
        AskCandidate(
            rank=rank_of[position],
            ref=sections[position].ref,
            title=sections[position].title,
            breadcrumb=sections[position].breadcrumb,
            page_start=sections[position].page_start,
            page_end=sections[position].page_end,
            est_tokens=sections[position].est_tokens,
            score=scores[position],
            read=position in read,
            snippet=sections[position].snippet,
        )
        for position in shown
    )


def summarise_sources(
    reads: list[AskRead], *, sections_total: int, tokens_total: int
) -> AskSources:
    """How much of the document the turn read."""
    tokens_read = min(sum(read.tokens for read in reads), tokens_total)
    percent = round(100 * tokens_read / tokens_total) if tokens_total > 0 else 0
    return AskSources(
        sections_read=len(reads),
        sections_total=sections_total,
        tokens_read=tokens_read,
        tokens_total=tokens_total,
        # Something read is never "0 %" of the document.
        percent=max(percent, 1) if tokens_read else 0,
    )
