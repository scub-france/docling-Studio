"""Ranking a question, whoever asks it (#462, #484).

A ranker knows nothing of the conversation: a follow-up ("and for the other
one?") is first rewritten by the model into a question that stands alone.
The rewrite only helps the ranking. It is never what the reader asked, and
a turn is not lost for it: without a model, on a first question, or when the
rewrite fails or takes too long, the question is ranked as typed.

Each use case says how it asks for the rewrite (`RewriteCall`); the reply
is read one way.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import aclosing
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask import QUESTION_MAX_CHARS, ChatModelError
from services.ask_prompt import read_rewritten

if TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor

    from domain.ask import AskHistoryEntry, ChatMessage, Ranking
    from domain.ports import ChatModel, SectionRanker

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RewriteCall:
    """How a use case has its model make a follow-up stand alone."""

    # The messages for a question and what was said before it.
    build_messages: Callable[[str, list[AskHistoryEntry]], list[ChatMessage]]
    # How long the model may take: past it, the question is ranked as typed.
    timeout: float
    # The window asked for: the one of every other call of the turn, or a
    # host reloads its model between them.
    context_tokens: int


class QuestionRanker:
    def __init__(
        self,
        *,
        ranker: SectionRanker,
        chat: ChatModel | None,
        rewrite: RewriteCall,
        executor: Executor | None = None,
    ) -> None:
        self._ranker = ranker
        self._chat = chat
        self._rewrite = rewrite
        # Where the ranker runs. One worker of its own in the application:
        # a cross-encoder over a long outline must not take the threads the
        # database and the page reads share. None: the loop's default.
        self._executor = executor

    async def rank(self, question: str, passages: list[str]) -> Ranking:
        """One call of the ranker, off the event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self._ranker.rank, question, passages)

    async def make_standalone(self, question: str, history: list[AskHistoryEntry]) -> str:
        """A follow-up rewritten to stand alone, or the question as asked."""
        if self._chat is None or not history:
            return question
        rewrite = self._rewrite
        messages = rewrite.build_messages(question, history)
        reply = ""
        try:
            async with (
                asyncio.timeout(rewrite.timeout),
                aclosing(
                    self._chat.stream(messages, context_tokens=rewrite.context_tokens)
                ) as stream,
            ):
                async for piece in stream:
                    reply += piece
                    # The question is the first line: nothing is read past it.
                    if "\n" in reply.lstrip() or len(reply) > QUESTION_MAX_CHARS:
                        break
        except ChatModelError:
            logger.warning("Could not rewrite a follow-up question; asked as written")
            return question
        except TimeoutError:
            logger.warning("Rewriting a follow-up question took too long; asked as written")
            return question
        return read_rewritten(reply, question)
