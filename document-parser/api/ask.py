"""Ask API (#462) — a question about an analysis, answered as a stream.

    POST   /api/analyses/{id}/ask          one turn, as server-sent events
    GET    /api/analyses/{id}/ask/thread   the conversation kept with the analysis
    DELETE /api/analyses/{id}/ask/thread   forget it

A turn is refused before the stream opens (404, 409, 422, 503) or not at all:
once the first event has gone, a failure is an `error` event and the end of
the stream. Event names and shapes: docs/design/462-ask-local-chat.md §8.
"""

from __future__ import annotations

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
    from collections.abc import AsyncIterator

    from pydantic import BaseModel

    from domain.ask import AskEvent

router = APIRouter(prefix="/api/analyses", tags=["ask"])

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


@router.post(
    "/{analysis_id}/ask",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def ask(analysis_id: str, body: AskRequest, service: deps.AskServiceDep) -> StreamingResponse:
    """Ask a question about an analysis, read with its saved edits."""
    try:
        turn = await service.prepare(
            analysis_id, body.question, scope_ref=body.scope_ref, also_read=body.also_read
        )
    except AskError as exc:
        raise _to_http_error(exc) from exc

    async def stream() -> AsyncIterator[str]:
        async for event in service.run(turn):
            yield encode_event(event)

    return StreamingResponse(stream(), media_type="text/event-stream", headers=_STREAM_HEADERS)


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
