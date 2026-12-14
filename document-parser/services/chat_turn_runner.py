"""Who runs the chat turns (#483): accepted, run, watched, cancelled, stored.

A turn does not belong to the request that asked for it. `start` stores it
as running, sends its first event and hands its pipeline to a task of this
process; the request returns at once. From there the runner numbers each
event the pipeline sends, keeps it in the log of the turn and wakes whoever
watches. A turn goes on with nobody watching, and a watcher that is slow or
gone never holds it back.

Watching is reading the log from a number on (`subscribe`): what was
already sent, then what comes, through the same code. So a reader who comes
late, one who comes back, and two readers at once all get the same events.

A turn ends once: when its pipeline completes, when it fails, when it runs
past its hard deadline (`domain.chat_budget`), or when `cancel` is asked. A
pipeline marks its own time as it goes; the limit set here is for one that
no longer moves at all, a model that never answers. The end is stored before it is announced, so what a
reader is told is what a reload shows. The log is kept a little while for
those still reading, then dropped: the stored turn holds what it showed.

One process. The log and the list of running turns are in memory, which is
right for the single server process Studio runs as: a turn found running
when a process starts was running in one that is gone, and `recover` marks
it interrupted. Several worker processes would need the log in the database.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from contextlib import aclosing
from dataclasses import replace
from typing import TYPE_CHECKING

from domain.chat import Admission, TurnFinishedError, TurnNotFoundError
from domain.chat_budget import DEFAULT_BUDGET
from domain.chat_events import TurnCancelled, TurnCompleted, TurnFailed
from domain.chat_failures import TurnAbortedError, TurnFailure

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable
    from datetime import datetime

    from domain.chat import ChatTurn, Conversation, TurnStatus
    from domain.chat_budget import ChatBudget
    from domain.chat_events import EventRecord, ProgressEvent, TerminalEvent
    from domain.ports import ChatTurnRepository

logger = logging.getLogger(__name__)

# How long the events of a turn that is over stay readable.
LOG_RETENTION_SECONDS = 120.0
INTERNAL_FAILURE = "Chat could not finish this turn. See the server log."

# What makes the events of a turn after its first, ending with its completion.
type Pipeline = Callable[[], AsyncIterator[ProgressEvent | TurnCompleted]]


class _LiveTurn:
    """A turn this process runs, or has just run: its state, its log, and
    the task that feeds it."""

    def __init__(self, turn: ChatTurn) -> None:
        self.turn = turn
        self.log: list[EventRecord] = []
        self.work: asyncio.Task[TurnCompleted] | None = None
        self.supervisor: asyncio.Task[None] | None = None
        self.cancel_asked = False
        self.expiry: asyncio.TimerHandle | None = None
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


class ChatTurnRunner:
    def __init__(
        self,
        *,
        turns: ChatTurnRepository,
        now: Callable[[], datetime],
        log_retention: float = LOG_RETENTION_SECONDS,
        budget: ChatBudget = DEFAULT_BUDGET,
    ) -> None:
        self._turns = turns
        self._now = now
        self._log_retention = log_retention
        self._budget = budget
        self._live: dict[str, _LiveTurn] = {}

    async def recover(self) -> int:
        """Called once when the process starts: the turns stored as running
        were run by a process that is gone. How many were interrupted."""
        return await self._turns.interrupt_running(self._now())

    async def start(
        self, turn: ChatTurn, conversation: Conversation, pipeline: Pipeline
    ) -> Admission:
        """Store the turn as running, then run it. A turn of that id that
        exists already is returned as it is, and nothing is started.

        Raises what `ChatTurnRepository.start` raises."""
        admission = await self._turns.start(turn, conversation)
        if not admission.created:
            return Admission(self.peek(turn.id) or admission.turn, created=False)
        live = _LiveTurn(admission.turn)
        self._live[live.turn.id] = live
        live.publish(live.turn.open())
        live.work = asyncio.create_task(self._follow(live, pipeline))
        live.supervisor = asyncio.create_task(self._supervise(live))
        return Admission(replace(live.turn), created=True)

    def peek(self, turn_id: str) -> ChatTurn | None:
        """The turn as its events so far have made it, while this process
        holds it."""
        live = self._live.get(turn_id)
        return replace(live.turn) if live else None

    async def subscribe(self, turn_id: str, after: int = 0) -> AsyncIterator[EventRecord]:
        """The events of a turn numbered above `after`, until its last.

        Raises:
            TurnNotFoundError: no such turn.
            TurnFinishedError: the turn is over and its events are dropped.
        """
        live = self._live.get(turn_id)
        if live is not None:
            return live.follow(after)
        if await self._turns.find(turn_id) is None:
            raise TurnNotFoundError(f"Turn not found: {turn_id}")
        raise TurnFinishedError("This turn is over: read its conversation")

    async def cancel(self, turn_id: str) -> TurnStatus:
        """Ask a running turn to stop: it ends `cancelled`, keeping what it
        had shown. The status the turn has now; one that is over is left as
        it is.

        Raises:
            TurnNotFoundError: no such turn.
        """
        live = self._live.get(turn_id)
        if live is None:
            stored = await self._turns.find(turn_id)
            if stored is None:
                raise TurnNotFoundError(f"Turn not found: {turn_id}")
            return stored.status
        if not live.turn.is_over and not live.work.done():
            live.cancel_asked = True
            live.work.cancel()
        return live.turn.status

    async def settle(self, turn_id: str) -> None:
        """Wait until a turn this process runs is over and stored."""
        live = self._live.get(turn_id)
        if live is not None:
            await asyncio.shield(live.supervisor)

    async def shutdown(self) -> None:
        """Stop what runs, storing nothing: the turns stay `running` in the
        database, and the next process marks them interrupted."""
        tasks = [live.supervisor for live in self._live.values()]
        for live in self._live.values():
            live.work.cancel()
            if live.expiry is not None:
                live.expiry.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._live.clear()

    async def _follow(self, live: _LiveTurn, pipeline: Pipeline) -> TurnCompleted:
        """Publish each event of the pipeline; its last is returned, not
        published: the turn is not over until it is stored. A pipeline still
        running at the hard deadline is stopped there."""
        try:
            async with (
                asyncio.timeout(self._budget.deadline_seconds) as limit,
                aclosing(pipeline()) as events,
            ):
                async for event in events:
                    if isinstance(event, TurnCompleted):
                        return event
                    live.publish(live.turn.advance(event))
        except TimeoutError:
            if not limit.expired():
                raise
            raise self._budget.fail() from None
        raise RuntimeError("The pipeline stopped without completing its turn")

    async def _supervise(self, live: _LiveTurn) -> None:
        """Wait for the pipeline, then end the turn the way it went."""
        ending: TerminalEvent
        try:
            ending = await live.work
        except TurnAbortedError as exc:
            ending = TurnFailed(exc.failure, self._now())
        except asyncio.CancelledError:
            if not live.cancel_asked:
                raise
            ending = TurnCancelled(self._now())
        except Exception:
            logger.exception("Chat turn %s failed", live.turn.id)
            ending = TurnFailed(TurnFailure("internal", INTERNAL_FAILURE), self._now())
        await self._end(live, ending)

    async def _end(self, live: _LiveTurn, ending: TerminalEvent) -> None:
        """Store the end of the turn, then announce it. An end that cannot
        be stored is not announced: the turn failed, and that is stored if
        the database lets it."""
        closed = replace(live.turn)
        record = closed.close(ending)
        if not await self._store(closed):
            closed = replace(live.turn)
            failure = TurnFailure("internal", INTERNAL_FAILURE)
            record = closed.close(TurnFailed(failure, self._now()))
            await self._store(closed)
        live.turn = closed
        live.publish(record)
        _log_turn(closed)
        loop = asyncio.get_running_loop()
        live.expiry = loop.call_later(self._log_retention, self._live.pop, closed.id, None)

    async def _store(self, turn: ChatTurn) -> bool:
        try:
            await self._turns.finish(turn)
        except Exception:
            logger.exception("Chat turn %s could not be stored as %s", turn.id, turn.status)
            return False
        return True


def _log_turn(turn: ChatTurn) -> None:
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
