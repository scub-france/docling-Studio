"""A turn the chat runner holds (#487): its state, the log of its events,
and the line the server log gets once it is over."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from typing import TYPE_CHECKING

from domain.chat_events import PROTOCOL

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
    """One line per turn that ended, of a closed schema (docs/design/
    chat-tab.md §11.4): counts, ids and times, never a question, a title, a
    tag or the text of a document."""
    logger.info("chat.turn %s", " ".join(f"{key}={value}" for key, value in describe_turn(turn)))


def describe_turn(turn: ChatTurn) -> list[tuple[str, object]]:
    """The fields of the `chat.turn` line, in their order."""
    view = turn.view
    anchorings = Counter(citation.proof.passage.anchoring for citation in view.citations)
    durations = turn.durations
    stages = ("selection", "ranking", "reading", "answering", "proving", "total")
    return [
        ("id", turn.id),
        ("status", turn.status),
        ("failure", turn.failure.code if turn.failure else None),
        ("level", turn.level),
        ("contract", PROTOCOL),
        ("model", turn.model_id),
        ("ranker", turn.ranker_id),
        ("hosted", view.sent.provider if view.sent else None),
        ("perimeter", turn.perimeter.kind),
        ("size", turn.perimeter.size),
        ("cards_ranked", view.ranked),
        ("documents", len(turn.pins)),
        ("documents_read", len({read.document_id for read in view.reads})),
        ("sections", len(view.reads)),
        ("rounds", max((read.round for read in view.reads), default=0)),
        ("citations", len(view.citations)),
        ("relocated", anchorings["relocated"]),
        ("selected", anchorings["selected"]),
        ("mismatch", anchorings["mismatch"]),
        ("uncertain", sum(1 for c in view.citations if c.certainty.level == "uncertain")),
        ("unsourced", sum(1 for claim in view.claims if not claim.cites)),
        ("dropped_markers", view.summary.dropped_markers if view.summary else 0),
        ("events", view.last_event_id),
        *((f"{stage}_ms", getattr(durations, stage) if durations else None) for stage in stages),
    ]
