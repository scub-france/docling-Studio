"""Scoring and intervals of the bench (PREREGISTRATION.md §4, §5).

Pure Python, no numpy: the same numbers on any machine for the same seed.
Every interval is 95 %.

    wilson                a proportion
    recall_at_k           share of questions whose gold is in the first k
    precision_by_cluster  a share over citations, rows resampled whole
    paired_diff           two arms on the same questions, questions resampled
    auroc                 evidence against non-evidence, ties counted half
    mcnemar_exact         two-sided exact test on discordant pairs
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import asdict, dataclass

Z95 = 1.959963984540054
RESAMPLES = 10_000


@dataclass(frozen=True)
class Estimate:
    """A point estimate with its 95 % interval, and how many units it stands on."""

    value: float | None
    low: float | None
    high: float | None
    n: int

    def as_dict(self) -> dict:
        return asdict(self)


NONE = Estimate(None, None, None, 0)


def wilson(successes: int, n: int) -> Estimate:
    """A proportion and its Wilson interval."""
    if n == 0:
        return NONE
    p = successes / n
    z2 = Z95 * Z95
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return Estimate(p, max(0.0, centre - half), min(1.0, centre + half), n)


def hit_at_k(rank: int | None, k: int) -> bool:
    """Whether a gold found at `rank` (1 = first; None = not ranked) is in the first k."""
    return rank is not None and rank <= k


def recall_at_k(ranks: Sequence[int | None], k: int) -> Estimate:
    """Share of questions whose gold document is among the first k."""
    return wilson(sum(hit_at_k(rank, k) for rank in ranks), len(ranks))


def all_within(ranks: Sequence[int | None], k: int) -> bool:
    """Every gold of a question with several (strict recall)."""
    return bool(ranks) and all(hit_at_k(rank, k) for rank in ranks)


def any_within(ranks: Sequence[int | None], k: int) -> bool:
    """At least one gold of a question with several."""
    return any(hit_at_k(rank, k) for rank in ranks)


def percentile(values: Sequence[float], q: float) -> float | None:
    """The q-th percentile (0..100), linear between closest ranks."""
    if not values:
        return None
    ordered = sorted(values)
    at = (len(ordered) - 1) * q / 100
    low, high = math.floor(at), math.ceil(at)
    return ordered[low] + (ordered[high] - ordered[low]) * (at - low)


def median(values: Sequence[float]) -> float | None:
    return percentile(values, 50)


def _interval(samples: list[float]) -> tuple[float | None, float | None]:
    samples = [s for s in samples if s is not None and not math.isnan(s)]
    if not samples:
        return None, None
    return percentile(samples, 2.5), percentile(samples, 97.5)


def bootstrap(
    clusters: Sequence[Hashable],
    statistic: Callable[[Sequence[Hashable]], float | None],
    *,
    seed: int,
    resamples: int = RESAMPLES,
) -> Estimate:
    """`statistic` over the clusters, and its percentile interval over
    resamples of whole clusters, with replacement."""
    clusters = list(clusters)
    value = statistic(clusters) if clusters else None
    if value is None:
        return Estimate(None, None, None, len(clusters))
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(resamples):
        drawn = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        found = statistic(drawn)
        if found is not None:
            samples.append(found)
    low, high = _interval(samples)
    return Estimate(value, low, high, len(clusters))


def precision_by_cluster(
    counts: Mapping[Hashable, tuple[int, int]], *, seed: int, resamples: int = RESAMPLES
) -> Estimate:
    """A share over citations: `counts[row] = (right, cited)`. Rows that
    cited nothing count for nothing. Interval: rows resampled whole."""
    rows = [row for row, (_, cited) in counts.items() if cited]

    def share(drawn: Sequence[Hashable]) -> float | None:
        cited = sum(counts[row][1] for row in drawn)
        return sum(counts[row][0] for row in drawn) / cited if cited else None

    return bootstrap(rows, share, seed=seed, resamples=resamples)


def paired_precision_diff(
    first: Mapping[Hashable, tuple[int, int]],
    second: Mapping[Hashable, tuple[int, int]],
    *,
    seed: int,
    resamples: int = RESAMPLES,
) -> Estimate:
    """Precision of `second` minus precision of `first`, over the rows both
    were run on, rows resampled whole (paired)."""
    rows = sorted(set(first) & set(second), key=str)

    def share(
        counts: Mapping[Hashable, tuple[int, int]], drawn: Sequence[Hashable]
    ) -> float | None:
        cited = sum(counts[row][1] for row in drawn)
        return sum(counts[row][0] for row in drawn) / cited if cited else None

    def diff(drawn: Sequence[Hashable]) -> float | None:
        a, b = share(first, drawn), share(second, drawn)
        return None if a is None or b is None else b - a

    return bootstrap(rows, diff, seed=seed, resamples=resamples)


def paired_diff(
    first: Mapping[Hashable, float],
    second: Mapping[Hashable, float],
    *,
    seed: int,
    resamples: int = RESAMPLES,
    centre: Callable[[Sequence[float]], float | None] | None = None,
) -> Estimate:
    """`second − first` on the questions both hold: the mean difference, or
    `centre` of the differences (e.g. the median), questions resampled."""
    rows = sorted(set(first) & set(second), key=str)
    differences = {row: second[row] - first[row] for row in rows}
    summarise = centre or (lambda values: sum(values) / len(values) if values else None)
    return bootstrap(
        rows,
        lambda drawn: summarise([differences[row] for row in drawn]),
        seed=seed,
        resamples=resamples,
    )


def mcnemar_exact(first: Mapping[Hashable, bool], second: Mapping[Hashable, bool]) -> dict:
    """Exact two-sided McNemar on the questions both hold: `b` = second right
    and first wrong, `c` = the reverse."""
    rows = set(first) & set(second)
    b = sum(1 for row in rows if second[row] and not first[row])
    c = sum(1 for row in rows if first[row] and not second[row])
    n = b + c
    if n == 0:
        return {"b": 0, "c": 0, "p": 1.0}
    tail = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2**n
    return {"b": b, "c": c, "p": min(1.0, 2 * tail)}


def auroc(scores: Sequence[float], labels: Sequence[bool]) -> float | None:
    """Probability that a positive scores above a negative, ties counted half.
    None without both classes."""
    positives = [s for s, y in zip(scores, labels, strict=True) if y]
    negatives = [s for s, y in zip(scores, labels, strict=True) if not y]
    if not positives or not negatives:
        return None
    # Rank-sum with average ranks for ties: O(n log n).
    ordered = sorted(zip(scores, labels, strict=True), key=lambda pair: pair[0])
    rank_sum, at = 0.0, 0
    while at < len(ordered):
        end = at
        while end + 1 < len(ordered) and ordered[end + 1][0] == ordered[at][0]:
            end += 1
        average = (at + end) / 2 + 1
        rank_sum += average * sum(1 for i in range(at, end + 1) if ordered[i][1])
        at = end + 1
    n_pos, n_neg = len(positives), len(negatives)
    return (rank_sum - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def auroc_by_cluster(
    pairs: Mapping[Hashable, Sequence[tuple[float, bool]]],
    *,
    seed: int,
    resamples: int = RESAMPLES,
) -> Estimate:
    """Pooled AUROC over every (score, is evidence) of every row; interval
    with rows resampled whole."""

    def pooled(drawn: Sequence[Hashable]) -> float | None:
        flat = [pair for row in drawn for pair in pairs[row]]
        return auroc([s for s, _ in flat], [y for _, y in flat])

    return bootstrap(list(pairs), pooled, seed=seed, resamples=resamples)


def paired_auroc_diff(
    first: Mapping[Hashable, Sequence[tuple[float, bool]]],
    second: Mapping[Hashable, Sequence[tuple[float, bool]]],
    *,
    seed: int,
    resamples: int = RESAMPLES,
) -> Estimate:
    """AUROC of `second` minus AUROC of `first` on the rows both hold."""
    rows = sorted(set(first) & set(second), key=str)

    def pooled(source: Mapping, drawn: Sequence[Hashable]) -> float | None:
        flat = [pair for row in drawn for pair in source[row]]
        return auroc([s for s, _ in flat], [y for _, y in flat])

    def diff(drawn: Sequence[Hashable]) -> float | None:
        a, b = pooled(first, drawn), pooled(second, drawn)
        return None if a is None or b is None else b - a

    return bootstrap(rows, diff, seed=seed, resamples=resamples)


def rank_relative(scores: Sequence[float]) -> list[float]:
    """Each score as the share of the way from the lowest to the highest of
    its list: the quantity `domain.proof.judge_relates` thresholds at one half."""
    if not scores:
        return []
    low, high = min(scores), max(scores)
    if high <= low:
        return [0.0] * len(scores)
    return [(s - low) / (high - low) for s in scores]


def rank_of(scores: Sequence[float], position: int) -> int:
    """1-based rank of `position` under `scores`, ties broken by reading
    order as `domain.ask_ranking.order_by_score` breaks them."""
    order = sorted(range(len(scores)), key=lambda at: -scores[at])
    return order.index(position) + 1
