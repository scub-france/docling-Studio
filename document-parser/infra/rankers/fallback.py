"""A ranker with a second one behind it (#462).

`ASK_RANKER=auto` prefers the cross-encoder and must still answer where its
model cannot be loaded: no network to fetch it, a folder that is not a
model, a device that refuses it. The first failure is logged and the lexical
ranker takes over for good; trying a broken load again on every question
would make each of them wait for it.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from domain.ask import Ranking
    from domain.ports import SectionRanker

logger = logging.getLogger(__name__)


class FallbackRanker:
    """Implements `SectionRanker` over a preferred ranker and a fallback."""

    def __init__(self, preferred: SectionRanker, fallback: SectionRanker) -> None:
        self._preferred: SectionRanker | None = preferred
        self._fallback = fallback

    @property
    def is_degraded(self) -> bool:
        """Whether the preferred ranker failed and the fallback took over."""
        return self._preferred is None

    def rank(self, question: str, passages: list[str]) -> Ranking:
        if self._preferred is not None:
            try:
                return self._preferred.rank(question, passages)
            except Exception:
                logger.warning(
                    "The section ranker could not be used; Ask falls back to the lexical "
                    "ranker until the next restart",
                    exc_info=True,
                )
                self._preferred = None
        return self._fallback.rank(question, passages)
