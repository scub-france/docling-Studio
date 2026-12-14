"""A turn the chat runner holds (#487): its state, the log of its events,
and the line the server log gets once it is over."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.chat import ChatTurn
    from domain.chat_events import EventRecord, TurnCompleted

logger = logging.getLogger("services.chat_turn_runner")


class LiveTurn:
    """A turn this process runs, or has just run: its state, its log, and
    the task that feeds it."""

    def __init__(self, turn: ChatTurn) -> None:
        self.turn = turn
        self.log: list[EventRecord] = []
        self.work: asyncio.Task[TurnCompleted] | None = None
        self.supervisor: asyncio.Task[None] | None = None
        self.cancel_asked = False
        # Whether its end is in the database.
        self.stored = False
        self.expiry: asyncio.TimerHandle | None = None
        self.retry: asyncio.Task[None] | None = None
        self._news = asyncio.Event()

    def publish(self, record: EventRecord) -> None:
        self.log.append(record)
        news, self._news = self._news, asyncio.Event()
        news.set()

    async def follow(self, after: int) -> AsyncIterator[EventRecord]:
        """The events numbered above `after`: those in the log, then each
        new one as it is published, until the turn is over."""
        cursor = after
        while True:
            while cursor < len(self.log):
                cursor += 1
                yield self.log[cursor - 1]
            if self.turn.is_over:
                return
            await self._news.wait()


def log_turn(turn: ChatTurn) -> None:
    """One line per turn that ended: counts and times, never a question, a
    title or the text of a document."""
    view = turn.view
    anchorings = Counter(citation.proof.passage.anchoring for citation in view.citations)
    uncertain = sum(1 for citation in view.citations if citation.certainty.level == "uncertain")
    logger.info(
        "chat.turn id=%s status=%s failure=%s level=%s model=%s perimeter=%s size=%d "
        "documents=%d sections=%d citations=%d relocated=%d selected=%d mismatch=%d "
        "uncertain=%d unsourced=%d events=%d total_ms=%s",
        turn.id,
        turn.status,
        turn.failure.code if turn.failure else None,
        turn.level,
        turn.model_id,
        turn.perimeter.kind,
        turn.perimeter.size,
        len(turn.pins),
        len(view.reads),
        len(view.citations),
        anchorings["relocated"],
        anchorings["selected"],
        anchorings["mismatch"],
        uncertain,
        sum(1 for claim in view.claims if not claim.cites),
        view.last_event_id,
        turn.durations.total if turn.durations else None,
    )
