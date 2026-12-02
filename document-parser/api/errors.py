"""Translate service and editor errors into HTTP responses, in one place (#396)."""

from __future__ import annotations

from fastapi import HTTPException

from domain.analysis_editing import (
    AnalysisEditConflictError,
    AnalysisEditError,
    AnalysisEditNotFoundError,
    AnalysisEditUnavailableError,
)
from domain.google_drive import DriveError, InvalidByteRangeError
from services.errors import ServiceError

# Editor errors live in the domain, which knows nothing about HTTP: their
# status is decided here. Most specific class first.
_EDIT_ERROR_STATUS: tuple[tuple[type[AnalysisEditError], int], ...] = (
    (AnalysisEditNotFoundError, 404),
    (AnalysisEditConflictError, 409),
    (AnalysisEditUnavailableError, 409),
    (AnalysisEditError, 400),
)


def to_http_error(error: ServiceError | AnalysisEditError | DriveError) -> HTTPException:
    """The HTTPException a router raises for a service, editor, or Drive error."""
    if isinstance(error, InvalidByteRangeError):
        total_size = getattr(error, "total_size", None)
        headers = (
            {"Content-Range": f"bytes */{total_size}"}
            if isinstance(total_size, int) and not isinstance(total_size, bool)
            else None
        )
        return HTTPException(status_code=error.http_status, detail=str(error), headers=headers)
    if isinstance(error, ServiceError | DriveError):
        status = error.http_status
    else:
        status = next(code for kind, code in _EDIT_ERROR_STATUS if isinstance(error, kind))
    return HTTPException(status_code=status, detail=str(error))
