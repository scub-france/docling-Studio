"""A ranker that reads only the passages worth its time (#462).

A cross-encoder reads every passage with the question: a manual of several
hundred sections costs seconds a question. Above a limit, a cheap ranker
goes first and keeps the best passages, and only those are given to the
ranker proper. The others keep the lowest score it gave: behind everything
it read, in reading order.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.ask import Ranking

if TYPE_CHECKING:
    from domain.ports import SectionRanker

# Passages the ranker proper reads at most.
PREFILTER_LIMIT = 150


class PrefilteredRanker:
    """Implements `SectionRanker` over a ranker and a cheaper one before it."""

    def __init__(
        self, ranker: SectionRanker, prefilter: SectionRanker, *, limit: int = PREFILTER_LIMIT
    ) -> None:
        self._ranker = ranker
        self._prefilter = prefilter
        self._limit = limit

    @property
    def model_id(self) -> str | None:
        """The ranker that has the last word."""
        return getattr(self._ranker, "model_id", None)

    def rank(self, question: str, passages: list[str]) -> Ranking:
        if len(passages) <= self._limit:
            return self._ranker.rank(question, passages)
        rough = self._prefilter.rank(question, passages).scores
        best = sorted(range(len(passages)), key=lambda position: -rough[position])[: self._limit]
        kept = sorted(best)
        ranking = self._ranker.rank(question, [passages[position] for position in kept])
        scores = [min(ranking.scores)] * len(passages)
        for position, score in zip(kept, ranking.scores, strict=True):
            scores[position] = score
        return Ranking(scores=tuple(scores), none_score=ranking.none_score)
