"""Server-sent events, as every stream of the API writes them.

One frame per event: its name, and one JSON object on one line; before
them, the number of the event when its stream can be taken up again from
one. While a stream has nothing to say (a model loading, a reasoning model
thinking), a comment line goes out every few seconds: a proxy or a browser
that sees nothing for a while takes the stream for dead.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

    from pydantic import BaseModel

STREAM_HEADERS = {
    "Cache-Control": "no-cache",
    # Tells nginx not to hold the events back until its buffer fills.
    "X-Accel-Buffering": "no",
}

# A line a client ignores (it opens with a colon): sent when nothing else was
# for this long.
HEARTBEAT = ": ping\n\n"
HEARTBEAT_SECONDS = 15.0


def get_heartbeat_seconds() -> float:
    """How long the stream may stay silent before a comment line is sent."""
    return HEARTBEAT_SECONDS


HeartbeatDep = Annotated[float, Depends(get_heartbeat_seconds)]


def encode_frame(name: str, data: BaseModel, *, event_id: int | None = None) -> str:
    """One server-sent event: its name, and one JSON object on one line.
    With `event_id`, its number in a stream a reader can take up again."""
    numbered = "" if event_id is None else f"id: {event_id}\n"
    return f"{numbered}event: {name}\ndata: {data.model_dump_json(by_alias=True)}\n\n"


async def keep_alive(frames: AsyncGenerator[str, None], interval: float) -> AsyncIterator[str]:
    """`frames`, with a comment line whenever `interval` seconds pass without
    one. What writes the frames is not disturbed: the next frame is waited
    for, not asked again. Closing this closes `frames`, which is how a reader
    who left stops what was writing them."""
    pending: asyncio.Task[str] | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(anext(frames))
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield HEARTBEAT
                continue
            task, pending = pending, None
            try:
                frame = task.result()
            except StopAsyncIteration:
                return
            yield frame
    finally:
        if pending is not None and not pending.done():
            # The writer is in the middle of something, a model's reply most
            # likely: cancelled there, it closes what it holds on its way out.
            pending.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await pending
        else:
            if pending is not None and not pending.cancelled():
                pending.exception()  # read, so that it is not reported as lost
            await frames.aclose()
