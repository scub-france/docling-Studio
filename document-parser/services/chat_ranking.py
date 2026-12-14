"""A ranker as a chat turn calls it (#488).

Off the event loop, on the one thread Ask ranks on too, so that two rankings
never run at once; and a ranker that fails stops the turn with a reason the
reader can act on, whatever it was ranking: the cards of the documents or
the sections of those kept.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from domain.chat import TurnAbortedError, TurnFailure

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from domain.ask import Ranking
    from domain.ports import SectionRanker

RANKER_FAILED = "The sections could not be ranked. Ask again."


class TurnRanker:
    def __init__(self, ranker: SectionRanker, executor: Executor | None = None) -> None:
        self._ranker = ranker
        # None: the default executor of the loop.
        self._executor = executor

    async def rank(self, question: str, passages: list[str]) -> Ranking:
        """One score per passage.

        Raises:
            TurnAbortedError: the ranker raised.
        """
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(self._executor, self._ranker.rank, question, passages)
        except Exception as exc:
            raise TurnAbortedError(TurnFailure("ranker_failed", RANKER_FAILED)) from exc
