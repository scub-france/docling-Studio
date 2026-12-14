"""Chat API (#487) — the turns of a conversation, and their event stream.

    POST /api/chat/conversations/{id}/turns   ask: 201 started, 200 already asked
    GET  /api/chat/turns/{turnId}/events      the events of the turn, as they come
    POST /api/chat/turns/{turnId}/cancel      stop it: 202 asked, 200 already over
    POST /api/chat/turns/{turnId}/recheck     look for its passages again (#493)

Asking does not answer: it stores the turn and returns. The turn then runs
on the server whoever listens. Its events are read with `GET …/events`,
from the start or from a number on (`?after=17`, or the `Last-Event-ID`
header a browser sends when it reconnects; the query wins). Closing that
stream changes nothing for the turn: only `cancel` stops it.

A question that cannot be a turn is refused by the `POST` (404, 409, 422,
503, as `{detail, code}`), never by an event.
"""

from __future__ import annotations

from contextlib import aclosing
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import StreamingResponse

from api import deps  # noqa: TC001
from api.chat_event_schemas import encode_record
from api.chat_schemas import (
    AskTurnRequest,
    TurnAdmissionResponse,
    TurnRecheckResponse,
    TurnResponse,
    TurnStatusResponse,
)
from api.sse import STREAM_HEADERS, HeartbeatDep, keep_alive

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post(
    "/conversations/{conversation_id}/turns",
    status_code=201,
    response_model=TurnAdmissionResponse,
    responses={200: {"model": TurnAdmissionResponse}},
)
async def ask_turn(
    conversation_id: str,
    body: AskTurnRequest,
    service: deps.ChatServiceDep,
    response: Response,
) -> TurnAdmissionResponse:
    """Ask a question. The same `turnId` sent again starts nothing and
    answers 200 with the turn as it is."""
    admission = await service.ask(conversation_id, body.turn_id, body.question)
    if not admission.created:
        response.status_code = 200
    return TurnAdmissionResponse(turn=TurnResponse.from_turn(admission.turn))


@router.get(
    "/turns/{turn_id}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def follow_turn(
    turn_id: str,
    runner: deps.ChatTurnRunnerDep,
    heartbeat: HeartbeatDep,
    after: Annotated[int | None, Query(ge=0)] = None,
    last_event_id: Annotated[int | None, Header(alias="Last-Event-ID", ge=0)] = None,
) -> StreamingResponse:
    """The events of a turn numbered above `after`, then those that come,
    until its last. 410 once the turn is over and its events dropped."""
    cursor = after if after is not None else last_event_id or 0
    records = await runner.subscribe(turn_id, cursor)

    async def stream() -> AsyncGenerator[str, None]:
        async with aclosing(records):
            async for record in records:
                yield encode_record(record)

    return StreamingResponse(
        keep_alive(stream(), heartbeat), media_type="text/event-stream", headers=STREAM_HEADERS
    )


@router.post(
    "/turns/{turn_id}/cancel",
    status_code=202,
    response_model=TurnStatusResponse,
    responses={200: {"model": TurnStatusResponse}},
)
async def cancel_turn(
    turn_id: str, runner: deps.ChatTurnRunnerDep, response: Response
) -> TurnStatusResponse:
    """Ask a running turn to stop: its stream ends with `turn.cancelled`.
    A turn already over is left as it is, and answers 200."""
    status = await runner.cancel(turn_id)
    if status != "running":
        response.status_code = 200
    return TurnStatusResponse(status=status)


@router.post("/turns/{turn_id}/recheck", response_model=TurnRecheckResponse)
async def recheck_turn(turn_id: str, service: deps.ChatServiceDep) -> TurnRecheckResponse:
    """Look for the passage of each citation of a turn again, in its
    document as it is now: `unchanged`, `moved` (with where), or `changed`,
    which makes the citation uncertain. The quote a citation shows stays the
    one its turn read. What is found is kept: reading the conversation shows
    it until the document moves again, and asking twice costs nothing.

    404 `turn_not_found`; 409 `turn_running` while the turn runs."""
    return TurnRecheckResponse.from_turn(await service.recheck(turn_id))
