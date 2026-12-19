"""The analysis editor flag disables every editing API endpoint."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.analysis_edits import router
from api.errors import install_error_handlers
from api.state import AppState, get_app_state


def test_all_editor_endpoints_return_not_found_when_disabled():
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_app_state] = lambda: AppState(analysis_editor_enabled=False)

    with TestClient(app) as client:
        responses = [
            client.get("/api/documents/doc-1/analysis-editor"),
            client.post("/api/documents/doc-1/analysis-edits/preview", json={"commands": []}),
            client.get("/api/documents/doc-1/analysis-edits/history"),
            client.patch(
                "/api/documents/doc-1/analysis-edits/history/1",
                json={"active": False, "expectedAppliedThroughSequence": 1},
            ),
            client.post("/api/documents/doc-1/analysis-edits", json={"commands": []}),
        ]

    assert [response.status_code for response in responses] == [404] * 5
