"""A ranker as a chat turn calls it (#488).

Off the event loop, on the one thread Ask ranks on too, so that two rankings
never run at once; and a ranker that fails stops the turn with a reason the
reader can act on, whatever it was ranking: the cards of the documents or
the sections of those kept.

A follow-up is ranked under two wordings, as asked and as rewritten to stand
alone, and each passage keeps its better score: a rewrite can add what the
question lacked, it cannot lose what the question said.
"""

from __future__ import annotations

import asyncio
from functools import reduce
from typing import TYPE_CHECKING

from domain.ask_ranking import merge_rankings
from domain.chat_failures import TurnAbortedError, TurnFailure

if TYPE_CHECKING:
    from collections.abc import Sequence
    from concurrent.futures import Executor

    from domain.ask import Ranking
    from domain.ports import SectionRanker

RANKER_FAILED = "The sections could not be ranked. Ask again."


class TurnRanker:
    def __init__(self, ranker: SectionRanker, executor: Executor | None = None) -> None:
        self._ranker = ranker
        # None: the default executor of the loop.
        self._executor = executor

    async def rank(self, wordings: Sequence[str], passages: list[str]) -> Ranking:
        """One score per passage: its best under the wordings of a question.

        Raises:
            TurnAbortedError: the ranker raised.
        """
        loop = asyncio.get_running_loop()
        try:
            rankings = [
                await loop.run_in_executor(self._executor, self._ranker.rank, wording, passages)
                for wording in wordings
            ]
        except Exception as exc:
            raise TurnAbortedError(TurnFailure("ranker_failed", RANKER_FAILED)) from exc
        return reduce(merge_rankings, rankings)
