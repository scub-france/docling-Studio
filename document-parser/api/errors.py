"""Translate service and domain errors into HTTP responses, in one place (#396).

Routers do not catch these errors: `install_error_handlers` registers one
handler per error family on the app, and the handler answers exactly what a
router raising `to_http_error(error)` would — same status, same `detail`.
A streaming route is only covered until its response starts: past that, a
failure has to travel inside the stream.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException
from fastapi.exception_handlers import http_exception_handler

from domain.analysis_editing import (
    AnalysisEditConflictError,
    AnalysisEditError,
    AnalysisEditNotFoundError,
    AnalysisEditRevisionConflictError,
    AnalysisEditUnavailableError,
    format_head_etag,
)
from domain.ask import (
    AskError,
    AskInvalidError,
    AskNotFoundError,
    AskOffError,
    AskUnavailableError,
)
from domain.authorization import AdminTokenRequiredError, AuthorizationError
from domain.identity import AuthenticationError, MissingOrganizationError
from domain.page_review import (
    PageReviewError,
    PageReviewNotFoundError,
    PageReviewUnavailableError,
)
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
    (MissingOrganizationError, 403),
    (AdminTokenRequiredError, 401),
    (AuthenticationError, 401),
    (AuthorizationError, 403),
    (PageReviewNotFoundError, 404),
    (PageReviewUnavailableError, 409),
    (PageReviewError, 400),
)

TranslatedError = (
    ServiceError
    | AnalysisEditError
    | AskError
    | AuthenticationError
    | AuthorizationError
    | PageReviewError
)

# The bases the app translates: a service error carries its own status, a
# domain error gets the one above.
TRANSLATED_ERRORS: tuple[type[Exception], ...] = (
    ServiceError,
    AnalysisEditError,
    AskError,
    AuthenticationError,
    AuthorizationError,
    PageReviewError,
)


def to_http_error(error: TranslatedError) -> HTTPException:
    """The HTTPException a service or domain error stands for."""
    if isinstance(error, ServiceError):
        status = error.http_status
    else:
        status = next(code for kind, code in _DOMAIN_ERROR_STATUS if isinstance(error, kind))
    headers = (
        {"WWW-Authenticate": "Bearer"}
        if (
            isinstance(error, AuthenticationError)
            and not isinstance(error, AdminTokenRequiredError)
            and status == 401
        )
        else None
    )
    if isinstance(error, AnalysisEditRevisionConflictError):
        detail: dict[str, object] = {
            "message": str(error),
            "currentHeadEditId": error.current_head_edit_id,
            "expectedHeadEditId": error.expected_head_edit_id,
        }
        if error.current_sequence is not None:
            detail["currentSequence"] = error.current_sequence
        if error.expected_sequence is not None:
            detail["expectedSequence"] = error.expected_sequence
        return HTTPException(
            status_code=status,
            detail=detail,
            headers={"ETag": format_head_etag(error.current_head_edit_id)},
        )
    return HTTPException(status_code=status, detail=str(error), headers=headers)


async def _handle_translated_error(request: Request, exc: TranslatedError) -> Response:
    # Answered by FastAPI's own HTTPException handler: the body and headers
    # are the ones a raised HTTPException gets.
    return await http_exception_handler(request, to_http_error(exc))


def install_error_handlers(app: FastAPI) -> None:
    """Answer every translated error raised by a route of `app`."""
    for family in TRANSLATED_ERRORS:
        app.add_exception_handler(family, _handle_translated_error)
