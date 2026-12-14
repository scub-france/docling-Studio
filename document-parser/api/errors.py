"""Translate service and domain errors into HTTP responses, in one place (#396).

Routers do not catch these errors: `install_error_handlers` registers one
handler per error family on the app, and the handler answers exactly what a
router raising `to_http_error(error)` would — same status, same `detail`.
A streaming route is only covered until its response starts: past that, a
failure has to travel inside the stream.

A refusal of Chat (#487) also says which one it is, for a client to act on:
`{detail, code}`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse

from domain.analysis_editing import (
    AnalysisEditConflictError,
    AnalysisEditError,
    AnalysisEditNotFoundError,
    AnalysisEditUnavailableError,
)
from domain.ask import (
    AskError,
    AskInvalidError,
    AskNotFoundError,
    AskOffError,
    AskUnavailableError,
)
from domain.chat import (
    ChatError,
    ChatOffError,
    ConversationFullError,
    ConversationNotFoundError,
    PerimeterEmptyError,
    QuestionInvalidError,
    TitleInvalidError,
    TurnFinishedError,
    TurnNotFoundError,
    TurnRunningError,
)
from domain.page_review import (
    PageReviewError,
    PageReviewNotFoundError,
    PageReviewUnavailableError,
)
from domain.perimeter import PerimeterError
from domain.tags import TagError
from services.errors import ServiceError

if TYPE_CHECKING:
    from fastapi import FastAPI, Request, Response

# Domain errors know nothing about HTTP: their status is decided here.
# Most specific class first; each family ends on its base.
_DOMAIN_ERROR_STATUS: tuple[tuple[type[Exception], int], ...] = (
    (AnalysisEditNotFoundError, 404),
    (AnalysisEditConflictError, 409),
    (AnalysisEditUnavailableError, 409),
    (AnalysisEditError, 400),
    (AskNotFoundError, 404),
    (AskUnavailableError, 409),
    (AskInvalidError, 422),
    (AskOffError, 503),
    (AskError, 400),
    (PageReviewNotFoundError, 404),
    (PageReviewUnavailableError, 409),
    (PageReviewError, 400),
    (TagError, 422),
)

TranslatedError = ServiceError | AnalysisEditError | AskError | PageReviewError | TagError

# The bases the app translates: a service error carries its own status, a
# domain error gets the one above.
TRANSLATED_ERRORS: tuple[type[Exception], ...] = (
    ServiceError,
    AnalysisEditError,
    AskError,
    PageReviewError,
    TagError,
)


def to_http_error(error: TranslatedError) -> HTTPException:
    """The HTTPException a service or domain error stands for."""
    if isinstance(error, ServiceError):
        status = error.http_status
    else:
        status = next(code for kind, code in _DOMAIN_ERROR_STATUS if isinstance(error, kind))
    return HTTPException(status_code=status, detail=str(error))


async def _handle_translated_error(request: Request, exc: TranslatedError) -> Response:
    # Answered by FastAPI's own HTTPException handler: the body and headers
    # are the ones a raised HTTPException gets.
    return await http_exception_handler(request, to_http_error(exc))


# What Chat refuses: the status, and the code a client reads.
CHAT_ERRORS: tuple[tuple[type[Exception], int, str], ...] = (
    (ChatOffError, 503, "chat_off"),
    (ConversationNotFoundError, 404, "conversation_not_found"),
    (TurnNotFoundError, 404, "turn_not_found"),
    (TurnFinishedError, 410, "turn_finished"),
    (TurnRunningError, 409, "turn_running"),
    (ConversationFullError, 409, "conversation_full"),
    (PerimeterEmptyError, 409, "perimeter_empty"),
    (QuestionInvalidError, 422, "question_invalid"),
    (TitleInvalidError, 422, "title_invalid"),
    (PerimeterError, 422, "perimeter_invalid"),
)


async def _handle_chat_error(request: Request, exc: ChatError | PerimeterError) -> Response:
    status, code = next((s, c) for kind, s, c in CHAT_ERRORS if isinstance(exc, kind))
    body = {"detail": str(exc), "code": code}
    if isinstance(exc, TurnRunningError):
        body["runningTurnId"] = exc.turn_id
    if isinstance(exc, PerimeterEmptyError):
        body["reason"] = exc.reason
    return JSONResponse(body, status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    """Answer every translated error raised by a route of `app`."""
    for family in TRANSLATED_ERRORS:
        app.add_exception_handler(family, _handle_translated_error)
    for family in (ChatError, PerimeterError):
        app.add_exception_handler(family, _handle_chat_error)
