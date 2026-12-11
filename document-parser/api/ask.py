"""Ask API (#462) — a question about an analysis, answered as a stream.

    POST   /api/analyses/{id}/ask          one turn, as server-sent events
    GET    /api/analyses/{id}/ask/thread   the conversation kept with the analysis
    DELETE /api/analyses/{id}/ask/thread   forget it

A turn is refused before the stream opens (404, 409, 422, 503) or not at all:
once the first event has gone, a failure is an `error` event and the end of
the stream. Event names and shapes: docs/design/462-ask-local-chat.md §8.

While a turn has nothing to say (a model loading, a reasoning model
thinking), a comment line goes out every few seconds: a proxy or a browser
that sees nothing for a while takes the stream for dead.
"""

from __future__ import annotations

import asyncio
from contextlib import aclosing, suppress
from dataclasses import asdict
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse

from api import deps  # noqa: TC001
from api.schemas import (
    AskCitationResponse,
    AskDeltaData,
    AskDoneData,
    AskErrorData,
    AskReadResponse,
    AskRequest,
    AskRoundData,
    AskSelectionData,
    AskSourcesResponse,
    AskThreadResponse,
)
from domain.ask import (
    AskError,
    AskInvalidError,
    AskNotFoundError,
    AskOffError,
    AskUnavailableError,
    CitationEvent,
    DeltaEvent,
    DoneEvent,
    ErrorEvent,
    ReadEvent,
    RoundEvent,
    SelectionEvent,
    SourcesEvent,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

    from pydantic import BaseModel

    from domain.ask import AskEvent

router = APIRouter(prefix="/api/analyses", tags=["ask"])
# Where the reasoning agent answered until 0.7.4. Kept as an address that says
# what replaced it, so a client written for 0.7.4 reads more than "not found".
retired_router = APIRouter(tags=["ask"])
REASONING_RETIRED = (
    "The reasoning agent was removed in 0.7.5. Ask replaces it: "
    "POST /api/analyses/{analysis_id}/ask."
)


@retired_router.post("/api/documents/{document_id}/reasoning", status_code=410, deprecated=True)
async def reasoning_retired(document_id: str) -> None:
    raise HTTPException(status_code=410, detail=REASONING_RETIRED)


# Most specific first.
_STATUS: tuple[tuple[type[AskError], int], ...] = (
    (AskNotFoundError, 404),
    (AskUnavailableError, 409),
    (AskInvalidError, 422),
    (AskOffError, 503),
)

_STREAM_HEADERS = {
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


def _to_http_error(error: AskError) -> HTTPException:
    status = next((code for kind, code in _STATUS if isinstance(error, kind)), 400)
    return HTTPException(status_code=status, detail=str(error))


def _to_wire(event: AskEvent) -> tuple[str, BaseModel]:
    """The name an event is sent under, and its data."""
    match event:
        case SelectionEvent():
            return "selection", AskSelectionData(**asdict(event))
        case ReadEvent():
            return "read", AskReadResponse(**asdict(event.read))
        case RoundEvent():
            return "round", AskRoundData(round=event.round)
        case DeltaEvent():
            return "delta", AskDeltaData(text=event.text)
        case CitationEvent():
            return "citation", AskCitationResponse(**asdict(event.citation))
        case SourcesEvent():
            return "sources", AskSourcesResponse(**asdict(event.sources))
        case DoneEvent():
            return "done", AskDoneData(**asdict(event))
        case ErrorEvent():
            return "error", AskErrorData(message=event.message)


def encode_event(event: AskEvent) -> str:
    """One server-sent event: its name, and one JSON object on one line."""
    name, data = _to_wire(event)
    return f"event: {name}\ndata: {data.model_dump_json(by_alias=True)}\n\n"


async def keep_alive(frames: AsyncGenerator[str, None], interval: float) -> AsyncIterator[str]:
    """`frames`, with a comment line whenever `interval` seconds pass without
    one. The turn is not disturbed: the next frame is waited for, not asked
    again. Closing this closes `frames`, which is how a reader who left
    stops the turn."""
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
            # The turn is in the middle of something, a model's reply most
            # likely: cancelled there, it closes what it holds on its way out.
            pending.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await pending
        else:
            if pending is not None and not pending.cancelled():
                pending.exception()  # read, so that it is not reported as lost
            await frames.aclose()


@router.post(
    "/{analysis_id}/ask",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def ask(
    analysis_id: str,
    body: AskRequest,
    service: deps.AskServiceDep,
    heartbeat: HeartbeatDep,
) -> StreamingResponse:
    """Ask a question about an analysis, read with its saved edits."""
    try:
        turn = await service.prepare(
            analysis_id, body.question, scope_ref=body.scope_ref, also_read=body.also_read
        )
    except AskError as exc:
        raise _to_http_error(exc) from exc

    async def stream() -> AsyncGenerator[str, None]:
        async with aclosing(service.run(turn)) as events:
            async for event in events:
                yield encode_event(event)

    return StreamingResponse(
        keep_alive(stream(), heartbeat), media_type="text/event-stream", headers=_STREAM_HEADERS
    )


@router.get("/{analysis_id}/ask/thread", response_model=AskThreadResponse)
async def read_thread(analysis_id: str, service: deps.AskServiceDep) -> AskThreadResponse:
    """The questions asked of this analysis and their answers, oldest first."""
    try:
        return AskThreadResponse.from_thread(await service.read_thread(analysis_id))
    except AskError as exc:
        raise _to_http_error(exc) from exc


@router.delete("/{analysis_id}/ask/thread", status_code=204)
async def clear_thread(analysis_id: str, service: deps.AskServiceDep) -> Response:
    """Forget the conversation. Answers the same when there was none."""
    try:
        await service.clear_thread(analysis_id)
    except AskError as exc:
        raise _to_http_error(exc) from exc
    return Response(status_code=204)
