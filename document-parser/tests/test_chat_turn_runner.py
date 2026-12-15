"""Chat (#487): the runner of the turns, on a real database, with pipelines
the test writes. A pipeline waits where the test says (`asyncio.Event`): no
test waits for time to pass."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import replace

import pytest

from domain.chat import (
    Conversation,
    TurnFinishedError,
    TurnNotFoundError,
    TurnRunningError,
)
from domain.chat_budget import DEADLINE_EXCEEDED, ChatBudget
from domain.chat_events import TurnCancelled, TurnCompleted, TurnFailed, TurnStarted
from domain.chat_failures import TurnAbortedError
from domain.perimeter import Perimeter
from persistence import database
from persistence.chat_conversation_repo import SqliteConversationRepository
from persistence.chat_turn_repo import SqliteChatTurnRepository
from services.chat_turn_runner import INTERNAL_FAILURE, STORE_ATTEMPTS, ChatTurnRunner
from tests.chat_samples import (
    COMPLETED,
    DELTA,
    FAILURE,
    OPENED,
    PROGRESS,
    RANKED,
    SELECTED,
    SUMMARISED,
    T0,
    TickingClock,
    make_turn,
)

TERMINAL_EVENTS = (TurnCompleted, TurnFailed, TurnCancelled)


class Script:
    """A pipeline that sends what the test wrote: an event is sent, an
    `asyncio.Event` is waited for, an exception is raised."""

    def __init__(self, *steps) -> None:
        self._steps = steps
        self.runs = 0

    def __call__(self):
        self.runs += 1
        return self._play()

    async def _play(self):
        for step in self._steps:
            if isinstance(step, asyncio.Event):
                await step.wait()
            elif isinstance(step, Exception):
                raise step
            else:
                yield step


@pytest.fixture
async def turns(tmp_path, monkeypatch) -> SqliteChatTurnRepository:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "runner.db"))
    await database.init_db()
    return SqliteChatTurnRepository()


@pytest.fixture
async def runner(turns):
    runner = ChatTurnRunner(turns=turns, now=TickingClock())
    yield runner
    await runner.shutdown()


async def _conversation(conversation_id: str = "conv-1") -> Conversation:
    conversation = Conversation(
        id=conversation_id, perimeter=Perimeter("library"), created_at=T0, updated_at=T0
    )
    if await SqliteConversationRepository().find(conversation_id) is None:
        await SqliteConversationRepository().create(conversation)
    return conversation


async def _start(runner: ChatTurnRunner, pipeline, turn_id: str = "turn-1"):
    return await runner.start(make_turn(turn_id), await _conversation(), pipeline)


async def _read(runner: ChatTurnRunner, turn_id: str = "turn-1", after: int = 0) -> list:
    stream = await runner.subscribe(turn_id, after)
    return await asyncio.wait_for(_drain(stream), 10)


async def _drain(stream) -> list:
    return [record async for record in stream]


async def _take(stream, count: int) -> list:
    return [await asyncio.wait_for(anext(stream), 10) for _ in range(count)]


def _row(turn_id: str = "turn-1") -> tuple | None:
    with sqlite3.connect(database.DB_PATH) as db:
        return db.execute(
            "SELECT status, view_json IS NOT NULL, finished_at IS NOT NULL FROM chat_turns "
            "WHERE id = ?",
            (turn_id,),
        ).fetchone()


def _kinds(records: list) -> list[str]:
    return [type(record.event).__name__ for record in records]


# --- Accepted is stored ------------------------------------------------------------


async def test_a_turn_is_stored_running_before_its_first_event_is_sent(turns):
    """What the runner holds of the turn when the row is written, and what
    the row says when the first event exists."""
    seen: dict = {}

    class Watching(SqliteChatTurnRepository):
        async def start(self, turn, conversation):
            seen["sent before the row"] = runner.peek(turn.id)
            admission = await super().start(turn, conversation)
            seen["row"] = _row(turn.id)
            return admission

    runner = ChatTurnRunner(turns=Watching(), now=TickingClock())
    gate = asyncio.Event()

    admission = await _start(runner, Script(gate, COMPLETED))

    assert seen == {"sent before the row": None, "row": ("running", 0, 0)}
    assert (admission.created, admission.turn.status, admission.turn.position) == (
        True,
        "running",
        1,
    )
    assert _kinds(await _take(await runner.subscribe("turn-1"), 1)) == ["TurnStarted"]
    assert _row() == ("running", 0, 0)
    await runner.shutdown()


async def test_a_turn_that_cannot_be_stored_sends_nothing(runner, turns):
    await _start(runner, Script(asyncio.Event()), "turn-1")
    refused = Script(COMPLETED)

    with pytest.raises(TurnRunningError):
        await _start(runner, refused, "turn-2")

    assert (refused.runs, runner.peek("turn-2")) == (0, None)
    with pytest.raises(TurnNotFoundError):
        await runner.subscribe("turn-2")


async def test_the_same_turn_started_twice_runs_once(runner):
    gate = asyncio.Event()
    pipeline = Script(SELECTED, gate, COMPLETED)
    first = await _start(runner, pipeline)
    stream = await runner.subscribe("turn-1")
    await _take(stream, 2)

    again = await _start(runner, pipeline)

    assert (first.created, again.created, pipeline.runs) == (True, False, 1)
    # The turn as it is by then: what its two events have built.
    assert (again.turn.status, again.turn.view.last_event_id) == ("running", 2)
    assert again.turn.view.documents == SELECTED.documents


# --- The stream --------------------------------------------------------------------


async def test_a_turn_runs_to_its_end_with_nobody_watching(runner):
    await _start(runner, Script(*PROGRESS, COMPLETED))

    await runner.settle("turn-1")

    assert _row() == ("completed", 1, 1)


async def test_a_reader_who_comes_late_gets_every_event_once(runner):
    await _start(runner, Script(*PROGRESS, COMPLETED))
    await runner.settle("turn-1")

    records = await _read(runner)

    assert [record.id for record in records] == [1, 2, 3, 4, 5, 6, 7]
    assert _kinds(records)[0] == "TurnStarted"
    assert _kinds(records)[-1] == "TurnCompleted"


async def test_every_reader_of_a_turn_receives_the_same_events(runner):
    """Whenever they come: from the start, in the middle, after the end."""
    gate = asyncio.Event()
    await _start(runner, Script(SELECTED, RANKED, gate, OPENED, SUMMARISED, COMPLETED))
    from_the_start = asyncio.create_task(_read(runner))
    early = await runner.subscribe("turn-1")
    await _take(early, 3)
    in_the_middle = asyncio.create_task(_read(runner))

    gate.set()
    await runner.settle("turn-1")
    afterwards = await _read(runner)

    assert [record.id for record in afterwards] == [1, 2, 3, 4, 5, 6]
    assert await from_the_start == afterwards
    assert await in_the_middle == afterwards
    assert await _read(runner) == afterwards


async def test_closing_the_stream_does_not_stop_the_turn(runner):
    gate = asyncio.Event()
    await _start(runner, Script(SELECTED, gate, RANKED, OPENED, SUMMARISED, COMPLETED))
    stream = await runner.subscribe("turn-1")
    seen = await _take(stream, 2)

    await stream.aclose()
    gate.set()
    await runner.settle("turn-1")

    assert [record.id for record in seen] == [1, 2]
    assert _row() == ("completed", 1, 1)
    assert runner.peek("turn-1").view.last_event_id == 6


@pytest.mark.parametrize("seen", range(7))
async def test_reconnecting_after_n_delivers_the_events_past_n_exactly_once(runner, seen: int):
    gate = asyncio.Event()
    steps = [SELECTED, RANKED, OPENED, SUMMARISED, COMPLETED]
    # The turn waits after the events the reader saw, while it is away.
    await _start(runner, Script(*steps[: max(seen - 1, 0)], gate, *steps[max(seen - 1, 0) :]))
    stream = await runner.subscribe("turn-1")
    before = await _take(stream, seen)
    await stream.aclose()

    resumed = asyncio.create_task(_read(runner, after=seen))
    gate.set()
    after = await resumed

    assert [record.id for record in [*before, *after]] == [1, 2, 3, 4, 5, 6]
    assert [*before, *after] == await _read(runner)


async def test_a_reader_who_stops_reading_does_not_hold_the_turn_back(runner):
    await _start(runner, Script(*PROGRESS, COMPLETED))
    idle = await runner.subscribe("turn-1")
    await _take(idle, 1)

    await asyncio.wait_for(runner.settle("turn-1"), 10)

    assert _row() == ("completed", 1, 1)
    assert [record.id for record in await _drain(idle)] == [2, 3, 4, 5, 6, 7]


async def test_the_turn_is_read_as_its_events_so_far_have_built_it(runner):
    gate = asyncio.Event()
    await _start(runner, Script(SELECTED, OPENED, gate, COMPLETED))
    await _take(await runner.subscribe("turn-1"), 3)

    turn = runner.peek("turn-1")

    assert (turn.status, turn.view.last_event_id) == ("running", 3)
    assert turn.view.reads == (OPENED.read,)


# --- The end -----------------------------------------------------------------------


async def test_cancelling_ends_the_stream_and_keeps_what_the_turn_had_shown(runner, turns):
    await _start(runner, Script(SELECTED, OPENED, asyncio.Event(), COMPLETED))
    stream = await runner.subscribe("turn-1")
    seen = await _take(stream, 3)

    asked = await runner.cancel("turn-1")
    rest = await asyncio.wait_for(_drain(stream), 10)
    await runner.settle("turn-1")

    assert asked == "running"
    assert _kinds([*seen, *rest]) == [
        "TurnStarted",
        "DocumentsSelected",
        "SectionOpened",
        "TurnCancelled",
    ]
    stored = await turns.find("turn-1")
    assert (stored.status, stored.failure, stored.finished_at) == (
        "cancelled",
        None,
        rest[-1].event.finished_at,
    )
    assert stored.view.documents == SELECTED.documents
    assert stored.view.reads == (OPENED.read,)
    assert stored.view.last_event_id == 4
    assert stored.view == runner.peek("turn-1").view


async def test_a_turn_cancelled_before_it_ran_at_all_still_ends_cancelled(runner, turns):
    await _start(runner, Script(*PROGRESS, COMPLETED))

    await runner.cancel("turn-1")

    assert _kinds(await _read(runner)) == ["TurnStarted", "TurnCancelled"]
    assert (await turns.find("turn-1")).status == "cancelled"


async def test_cancelling_a_turn_that_is_over_changes_nothing(runner, turns):
    await _start(runner, Script(*PROGRESS, COMPLETED))
    await runner.settle("turn-1")
    before = await turns.find("turn-1")

    assert await runner.cancel("turn-1") == "completed"
    assert await runner.cancel("turn-1") == "completed"

    assert await turns.find("turn-1") == before
    assert _kinds(await _read(runner))[-1] == "TurnCompleted"


async def test_a_turn_of_another_process_is_cancelled_by_nobody(turns):
    """The row is there, nothing runs it here: its status is said as stored."""
    first = ChatTurnRunner(turns=turns, now=TickingClock())
    await _start(first, Script(*PROGRESS, COMPLETED))
    await first.settle("turn-1")

    other = ChatTurnRunner(turns=turns, now=TickingClock())

    assert await other.cancel("turn-1") == "completed"
    with pytest.raises(TurnNotFoundError):
        await other.cancel("no-such-turn")
    await first.shutdown()


async def test_a_turn_that_cannot_go_on_fails_with_the_reason_given(runner, turns):
    await _start(runner, Script(SELECTED, TurnAbortedError(FAILURE)))

    records = await _read(runner)

    assert _kinds(records) == ["TurnStarted", "DocumentsSelected", "TurnFailed"]
    assert records[-1].event.failure == FAILURE
    stored = await turns.find("turn-1")
    assert (stored.status, stored.failure) == ("failed", FAILURE)
    assert stored.view.documents == SELECTED.documents


async def test_a_pipeline_that_no_longer_moves_is_stopped_at_the_hard_deadline(turns):
    """A model that never answers: nothing marks the time of the turn any
    more, and the runner ends it. A deadline of no time at all falls at the
    first moment the pipeline waits."""
    never = asyncio.Event()
    runner = ChatTurnRunner(turns=turns, now=TickingClock(), budget=ChatBudget(deadline_seconds=0))
    await _start(runner, Script(SELECTED, DELTA, never, SUMMARISED))

    records = await _read(runner)

    assert _kinds(records) == ["TurnStarted", "DocumentsSelected", "AnswerDelta", "TurnFailed"]
    failure = records[-1].event.failure
    assert (failure.code, failure.message, failure.retryable) == (
        "deadline_exceeded",
        DEADLINE_EXCEEDED,
        True,
    )
    stored = await turns.find("turn-1")
    assert (stored.status, stored.view.answer) == ("failed", DELTA.text)
    await runner.shutdown()


async def test_a_time_out_of_the_pipeline_s_own_is_not_taken_for_the_deadline(runner, turns):
    await _start(runner, Script(SELECTED, TimeoutError("a call inside timed out")))

    records = await _read(runner)

    assert records[-1].event.failure.code == "internal"


@pytest.mark.parametrize(
    "steps",
    [(SELECTED, RuntimeError("boom")), (SELECTED,)],
    ids=["the pipeline breaks", "the pipeline stops without completing"],
)
async def test_a_pipeline_that_breaks_fails_its_turn_with_a_fixed_message(runner, turns, steps):
    await _start(runner, Script(*steps))

    records = await _read(runner)

    assert _kinds(records) == ["TurnStarted", "DocumentsSelected", "TurnFailed"]
    failure = (await turns.find("turn-1")).failure
    assert (failure.code, failure.message, failure.retryable) == (
        "internal",
        INTERNAL_FAILURE,
        False,
    )
    assert records[-1].event.failure == failure


class _FailsToStore(SqliteChatTurnRepository):
    """A database that refuses the first `failures` ends it is given."""

    def __init__(self, failures: int) -> None:
        self.failures = failures

    async def finish(self, turn):
        if self.failures:
            self.failures -= 1
            raise sqlite3.OperationalError("database is locked")
        return await super().finish(turn)


async def test_an_end_the_database_refuses_once_is_stored_as_it_went(turns):
    runner = ChatTurnRunner(turns=_FailsToStore(1), now=TickingClock(), store_retry=0)
    await _start(runner, Script(*PROGRESS, COMPLETED))

    records = await _read(runner)

    assert _kinds(records)[-1] == "TurnCompleted"
    assert _row() == ("completed", 1, 1)
    await runner.shutdown()


async def test_an_end_that_cannot_be_stored_is_announced_and_stored_as_a_failure(turns):
    runner = ChatTurnRunner(turns=_FailsToStore(STORE_ATTEMPTS), now=TickingClock(), store_retry=0)
    await _start(runner, Script(*PROGRESS, COMPLETED))

    records = await _read(runner)

    assert _kinds(records)[-2:] == ["SourcesSummarised", "TurnFailed"]
    assert records[-1].event.failure.code == "internal"
    stored = await turns.find("turn-1")
    assert (stored.status, stored.view.found, stored.durations) == ("failed", None, None)
    assert (stored.failure, stored.finished_at) == (
        records[-1].event.failure,
        records[-1].event.finished_at,
    )
    # What it had shown is kept.
    assert len(stored.view.reads) == 2
    assert stored == runner.peek("turn-1")
    await runner.shutdown()


async def test_a_turn_no_end_of_which_can_be_stored_is_still_ended_for_who_watches(turns):
    runner = ChatTurnRunner(
        turns=_FailsToStore(2 * STORE_ATTEMPTS), now=TickingClock(), store_retry=0
    )
    await _start(runner, Script(*PROGRESS, COMPLETED))

    records = await _read(runner)

    assert _kinds(records)[-1] == "TurnFailed"
    assert runner.peek("turn-1").status == "failed"
    assert _row() == ("running", 0, 0)
    await runner.shutdown()


async def test_an_end_refused_every_time_is_stored_once_the_database_takes_it(turns):
    """Its log is not dropped while its end is not stored: it is offered
    again each time it would be, and dropped once it is taken."""
    runner = ChatTurnRunner(
        turns=_FailsToStore(3 * STORE_ATTEMPTS), now=TickingClock(), log_retention=0, store_retry=0
    )
    await _start(runner, Script(*PROGRESS, COMPLETED))
    await runner.settle("turn-1")
    assert _row() == ("running", 0, 0)

    while runner.peek("turn-1") is not None:
        await asyncio.sleep(0)

    stored = await turns.find("turn-1")
    assert (stored.status, stored.failure.code) == ("failed", "internal")
    await runner.shutdown()


async def test_a_turn_over_here_but_running_in_the_database_is_released_at_once(turns):
    """No waiting for its log to drop: whoever needs the conversation
    stores its end, and a second turn is admitted."""
    failing = _FailsToStore(2 * STORE_ATTEMPTS)
    runner = ChatTurnRunner(turns=failing, now=TickingClock(), store_retry=0)
    await _start(runner, Script(*PROGRESS, COMPLETED))
    await runner.settle("turn-1")
    assert _row() == ("running", 0, 0)
    with pytest.raises(TurnRunningError):
        await _start(runner, Script(COMPLETED), "turn-2")

    assert await runner.release("turn-1") is True

    assert _row() == ("failed", 1, 1)
    assert (await _start(runner, Script(COMPLETED), "turn-2")).created
    await runner.shutdown()


async def test_a_turn_running_in_the_database_that_nothing_runs_is_released(runner, turns):
    """Lost by this process, or run by one that is gone: interrupted, as a
    restart would, and cancelling it says so."""
    await turns.start(make_turn("turn-1"), await _conversation())

    assert await runner.cancel("turn-1") == "interrupted"
    assert _row()[0] == "interrupted"
    assert (await _start(runner, Script(COMPLETED), "turn-2")).created


async def test_a_turn_that_runs_or_is_being_admitted_is_never_released(turns):
    gate, seen = asyncio.Event(), {}

    class Watching(SqliteChatTurnRepository):
        async def start(self, turn, conversation):
            admission = await super().start(turn, conversation)
            seen["while admitting"] = await runner.release(turn.id)
            return admission

    runner = ChatTurnRunner(turns=Watching(), now=TickingClock())
    await _start(runner, Script(gate, COMPLETED))

    assert (seen["while admitting"], await runner.release("turn-1")) == (False, False)
    assert _row()[0] == "running"
    gate.set()
    await runner.settle("turn-1")
    await runner.shutdown()


async def test_a_turn_whose_conversation_was_deleted_stores_nothing(runner, turns):
    gate = asyncio.Event()
    await _start(runner, Script(SELECTED, gate, COMPLETED))

    await SqliteConversationRepository().delete("conv-1")
    gate.set()
    await runner.settle("turn-1")

    assert _row() is None
    assert _kinds(await _read(runner))[-1] == "TurnCompleted"


SCRIPTS = {
    "completed": (*PROGRESS, COMPLETED, OPENED, COMPLETED),
    "failed": (SELECTED, TurnAbortedError(FAILURE)),
    "broken": (SELECTED, ValueError("x")),
    "cancelled": (SELECTED, asyncio.Event),
}


@pytest.mark.parametrize("ending", sorted(SCRIPTS))
async def test_every_turn_ends_with_exactly_one_terminal_event_and_nothing_follows(
    runner, turns, ending: str
):
    steps = [step() if step is asyncio.Event else step for step in SCRIPTS[ending]]
    await _start(runner, Script(*steps))
    if ending == "cancelled":
        await _take(await runner.subscribe("turn-1"), 2)
        await runner.cancel("turn-1")

    records = await _read(runner)
    await runner.settle("turn-1")

    terminal = [r for r in records if isinstance(r.event, TERMINAL_EVENTS)]
    assert len(terminal) == 1
    assert records[-1] is terminal[0]
    assert isinstance(records[0].event, TurnStarted)
    assert [r.id for r in records] == list(range(1, len(records) + 1))
    assert await _read(runner) == records
    assert (await turns.find("turn-1")).view.last_event_id == len(records)


# --- After a restart, and once the log is dropped ----------------------------------


async def test_after_a_restart_a_turn_that_was_running_reads_interrupted(turns):
    before = ChatTurnRunner(turns=turns, now=TickingClock())
    gate = asyncio.Event()
    await _start(before, Script(SELECTED, gate, COMPLETED))
    await _take(await before.subscribe("turn-1"), 2)

    # A second process over the same database: nothing of the first is in it.
    after = ChatTurnRunner(turns=SqliteChatTurnRepository(), now=TickingClock())
    interrupted = await after.recover()

    stored = await turns.find("turn-1")
    assert interrupted == 1
    assert (stored.status, stored.is_over, stored.question) == (
        "interrupted",
        True,
        make_turn().question,
    )
    assert stored.finished_at is not None
    assert await after.cancel("turn-1") == "interrupted"
    with pytest.raises(TurnFinishedError):
        await after.subscribe("turn-1")
    assert await after.recover() == 0

    # What the first process still does changes nothing to the row.
    gate.set()
    await before.settle("turn-1")
    assert (await turns.find("turn-1")).status == "interrupted"
    await before.shutdown()


async def test_a_process_that_stops_leaves_its_turns_running_in_the_database(turns):
    runner = ChatTurnRunner(turns=turns, now=TickingClock())
    await _start(runner, Script(SELECTED, asyncio.Event(), COMPLETED))
    await _take(await runner.subscribe("turn-1"), 2)

    await runner.shutdown()

    assert _row() == ("running", 0, 0)
    assert runner.peek("turn-1") is None


async def test_once_its_events_are_dropped_a_turn_is_read_with_its_conversation(turns):
    runner = ChatTurnRunner(turns=turns, now=TickingClock(), log_retention=0)
    await _start(runner, Script(*PROGRESS, COMPLETED))
    await runner.settle("turn-1")
    while runner.peek("turn-1") is not None:
        await asyncio.sleep(0)

    with pytest.raises(TurnFinishedError):
        await runner.subscribe("turn-1")
    with pytest.raises(TurnNotFoundError):
        await runner.subscribe("no-such-turn")
    assert (await turns.find("turn-1")).view.last_event_id == 7


async def test_the_events_of_a_turn_that_is_over_stay_readable_for_a_while(runner):
    await _start(runner, Script(*PROGRESS, COMPLETED))
    await runner.settle("turn-1")
    await asyncio.sleep(0)

    assert len(await _read(runner)) == 7


async def test_a_copy_of_the_turn_is_given_not_the_turn_itself(runner):
    await _start(runner, Script(asyncio.Event()))
    peeked = runner.peek("turn-1")

    replace(peeked).close(COMPLETED)
    peeked.close(COMPLETED)

    assert runner.peek("turn-1").status == "running"
