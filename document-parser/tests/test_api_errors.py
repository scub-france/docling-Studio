"""One translation of service and domain errors into HTTP (#396)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.errors import TRANSLATED_ERRORS, install_error_handlers, to_http_error
from domain.analysis_editing import (
    AnalysisEditConflictError,
    AnalysisEditError,
    AnalysisEditNotFoundError,
    AnalysisEditRevisionConflictError,
    AnalysisEditUnavailableError,
)
from domain.ask import (
    AskError,
    AskInvalidError,
    AskNotFoundError,
    AskOffError,
    AskUnavailableError,
)
from domain.identity import AuthenticationError, MissingOrganizationError
from domain.page_review import (
    PageReviewError,
    PageReviewNotFoundError,
    PageReviewUnavailableError,
)
from services.config_overrides import AppConfigReadOnlyError, AppConfigValidationError
from services.errors import ServiceError
from services.export_service import ExportNotFoundError
from services.store_service import StoreNotFoundError


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (AnalysisEditNotFoundError("Document not found: d"), 404),
        (AnalysisEditConflictError("stale sequence"), 409),
        (AnalysisEditUnavailableError("no canonical document"), 409),
        (AnalysisEditError("bad command"), 400),
        (StoreNotFoundError("Store not found"), 404),
        (AppConfigReadOnlyError("read-only"), 403),
        (ExportNotFoundError("nothing to export"), 404),
        (ServiceError("busy", http_status=503), 503),
        (AskNotFoundError("no analysis"), 404),
        (AskUnavailableError("not completed"), 409),
        (AskInvalidError("scope not in the document"), 422),
        (AskOffError("no ranker"), 503),
        (AskError("other"), 400),
        (MissingOrganizationError("no org"), 403),
        (AuthenticationError("bad token"), 401),
        (PageReviewNotFoundError("no page 9"), 404),
        (PageReviewUnavailableError("no result yet"), 409),
        (PageReviewError("other"), 400),
    ],
)
def test_errors_map_to_their_status_and_keep_their_message(error, status):
    http = to_http_error(error)

    assert http.status_code == status
    assert http.detail == str(error)
    expected_headers = (
        {"WWW-Authenticate": "Bearer"}
        if isinstance(error, AuthenticationError) and status == 401
        else None
    )
    assert http.headers == expected_headers


def test_revision_conflict_error_maps_to_409_with_structured_detail_and_etag():
    error = AnalysisEditRevisionConflictError(
        "Another editor saved a newer revision.",
        expected_head_edit_id="old-id",
        current_head_edit_id="new-id",
        expected_sequence=1,
        current_sequence=2,
    )

    http = to_http_error(error)

    assert http.status_code == 409
    assert http.headers == {"ETag": '"new-id"'}
    assert http.detail == {
        "message": "Another editor saved a newer revision.",
        "currentHeadEditId": "new-id",
        "expectedHeadEditId": "old-id",
        "currentSequence": 2,
        "expectedSequence": 1,
    }


def test_every_service_family_shares_the_base():
    from services.chunk_errors import ChunkServiceError
    from services.graph_service import GraphServiceError
    from services.navigation_errors import NavigationServiceError
    from services.store_service import StoreServiceError
    from services.version_service import VersionServiceError

    for family in (
        ChunkServiceError,
        VersionServiceError,
        GraphServiceError,
        NavigationServiceError,
        StoreServiceError,
        AppConfigReadOnlyError,
        ExportNotFoundError,
    ):
        assert issubclass(family, ServiceError)


# One route per error family, raising it: what a client gets must be what a
# router raising `to_http_error` gave before the handlers existed.
_RAISED = {
    "service": StoreNotFoundError("Store 'x' not found"),
    "service-hint": ServiceError("busy", http_status=503),
    "config": AppConfigValidationError("model must be 1 to 200 characters long"),
    "config-read-only": AppConfigReadOnlyError("read-only"),
    "edit": AnalysisEditConflictError("stale sequence"),
    "ask": AskInvalidError("scope not in the document"),
    "auth": AuthenticationError("bad token"),
    "missing-org": MissingOrganizationError("no org"),
    "page-review": PageReviewNotFoundError("no page 9"),
}


def _raising_app() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/raise/{name}")
    async def raise_error(name: str) -> None:
        raise _RAISED[name]

    @app.get("/raise-other")
    async def raise_other() -> None:
        raise ValueError("not translated")

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("name", sorted(_RAISED))
def test_the_app_answers_each_family_as_its_http_error(name):
    error = _RAISED[name]
    expected = to_http_error(error)

    response = _raising_app().get(f"/raise/{name}")

    assert response.status_code == expected.status_code
    assert response.json() == {"detail": str(error)}


def test_an_error_outside_the_families_stays_a_server_error():
    response = _raising_app().get("/raise-other")

    assert response.status_code == 500


def test_the_studio_app_installs_the_handlers():
    from main import app

    for family in TRANSLATED_ERRORS:
        assert family in app.exception_handlers


def _raises_http_exception(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Raise)
        and isinstance(node.exc, ast.Call)
        and isinstance(node.exc.func, ast.Name)
        and node.exc.func.id == "HTTPException"
    )


def test_no_router_translates_errors_itself():
    """The handlers are the one place: no router catches an error to re-raise
    it as an HTTP error, through `to_http_error` or an `HTTPException` of its
    own. A service raises a `ServiceError` carrying the status instead."""
    api = Path(__file__).resolve().parent.parent / "api"
    offenders = []
    for path in sorted(api.glob("*.py")):
        if path.name in {"errors.py", "middleware.py"}:
            # `errors.py` owns the mapping; `middleware.py` runs outside FastAPI's
            # exception handlers and reuses `to_http_error` for AuthN/AuthZ refusals.
            continue
        source = path.read_text()
        if "to_http_error" in source:
            offenders.append(path.name)
        for handler in ast.walk(ast.parse(source)):
            if isinstance(handler, ast.ExceptHandler):
                offenders.extend(
                    f"{path.name}:{node.lineno}"
                    for node in ast.walk(handler)
                    if _raises_http_exception(node)
                )
    assert offenders == []
