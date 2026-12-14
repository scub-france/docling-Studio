"""Ask API (#462) — a question about an analysis, answered as a stream.

    POST   /api/analyses/{id}/ask          one turn, as server-sent events
    GET    /api/analyses/{id}/ask/thread   the conversation kept with the analysis
    DELETE /api/analyses/{id}/ask/thread   forget it

A turn is refused before the stream opens (404, 409, 422, 503) or not at all:
once the first event has gone, a failure is an `error` event and the end of
the stream. Event names and shapes: docs/design/462-ask-local-chat.md §8.

The frames and the comment line that keeps a silent stream open are
`api/sse.py`'s, shared with the other streams of the API.
"""

from __future__ import annotations

from contextlib import aclosing
from dataclasses import asdict
from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException, Response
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

# The two names below are not used here: the contract of the Ask stream has
# been read from this module since #462.
from api.sse import HEARTBEAT as HEARTBEAT
from api.sse import STREAM_HEADERS, HeartbeatDep, encode_frame, keep_alive
from api.sse import get_heartbeat_seconds as get_heartbeat_seconds
from domain.ask_events import (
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
    from collections.abc import AsyncGenerator

    from pydantic import BaseModel

    from domain.ask_events import AskEvent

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
    """An event of a turn as the stream carries it."""
    return encode_frame(*_to_wire(event))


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
    turn = await service.prepare(
        analysis_id, body.question, scope_ref=body.scope_ref, also_read=body.also_read
    )

    async def stream() -> AsyncGenerator[str, None]:
        async with aclosing(service.run(turn)) as events:
            async for event in events:
                yield encode_event(event)

    return StreamingResponse(
        keep_alive(stream(), heartbeat), media_type="text/event-stream", headers=STREAM_HEADERS
    )


@router.get("/{analysis_id}/ask/thread", response_model=AskThreadResponse)
async def read_thread(analysis_id: str, service: deps.AskServiceDep) -> AskThreadResponse:
    """The questions asked of this analysis and their answers, oldest first."""
    return AskThreadResponse.from_thread(await service.read_thread(analysis_id))


@router.delete("/{analysis_id}/ask/thread", status_code=204)
async def clear_thread(analysis_id: str, service: deps.AskServiceDep) -> Response:
    """Forget the conversation. Answers the same when there was none."""
    await service.clear_thread(analysis_id)
    return Response(status_code=204)
