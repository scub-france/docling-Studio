"""HTTP contract of the analysis editor routes, on a real service and database (#399)."""

from __future__ import annotations

import asyncio

import pytest
from docling_core.types.doc import DocItemLabel, DoclingDocument
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.analysis_edits import router
from api.errors import install_error_handlers
from api.schemas import (
    MAX_ELEMENT_ID_LENGTH,
    MAX_ELEMENT_TEXT_LENGTH,
    AnalysisEditHistoryEntryResponse,
)
from api.state import AppState, get_app_state
from domain.models import AnalysisJob, AnalysisStatus, Document
from infra.docling_analysis_engine import DoclingAnalysisEngine
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.analysis_edit_service import AnalysisEditService
from services.current_analysis import CurrentAnalysisResolver
from tests.analysis_state_helpers import set_selection

BASE = "/api/documents/doc-1"


def _docling_json() -> str:
    document = DoclingDocument(name="fixture")
    document.add_heading(text="Heading", level=1)
    document.add_text(label=DocItemLabel.TEXT, text="First")
    document.add_text(label=DocItemLabel.TEXT, text="Second")
    document.add_text(label=DocItemLabel.TEXT, text="Third")
    return document.model_dump_json()


async def _seed_service() -> AnalysisEditService:
    await database.init_db()
    documents = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    state = SqliteDocumentAnalysisRepository()
    await documents.insert(
        Document(id="doc-1", filename="fixture.pdf", storage_path="/tmp/fixture.pdf")
    )
    job = AnalysisJob(
        id="analysis-1",
        document_id="doc-1",
        status=AnalysisStatus.COMPLETED,
        content_markdown="First",
        content_html="<p>First</p>",
        pages_json="[]",
        document_json=_docling_json(),
    )
    await analyses.insert(job)
    await analyses.update_status(job)
    await set_selection("doc-1", "analysis-1")
    return AnalysisEditService(
        analysis_repo=analyses,
        document_repo=documents,
        analysis_state_repo=state,
        current_analysis=CurrentAnalysisResolver(state_repo=state, analysis_repo=analyses),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "editor-api.db"))
    service = asyncio.run(_seed_service())
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_app_state] = lambda: AppState(analysis_edit_service=service)
    with TestClient(app) as test_client:
        yield test_client


def _first_text_id(client: TestClient) -> str:
    return _ids_by_text(client)["First"]


def _ids_by_text(client: TestClient) -> dict[str, str]:
    model = client.get(f"{BASE}/analysis-editor").json()["model"]
    return {element["text"]: element["id"] for element in model["elements"] if element["text"]}


def _texts_in_reading_order(body: dict) -> list[str]:
    by_id = {element["id"]: element for element in body["model"]["elements"]}
    return [by_id[i]["text"] for i in body["readingOrder"] if by_id[i]["text"] is not None]


def _element_with_text(body: dict, text: str) -> dict:
    return next(element for element in body["model"]["elements"] if element["text"] == text)


def _preview(client: TestClient, *commands: dict):
    return client.post(f"{BASE}/analysis-edits/preview", json={"commands": list(commands)})


def _replace(element_id: str, text: str) -> dict:
    return {"type": "replaceText", "elementId": element_id, "text": text}


# --- Happy paths: one per route ---------------------------------------------


def test_load_returns_the_current_analysis_with_its_editor_model(client):
    response = client.get(f"{BASE}/analysis-editor")

    assert response.status_code == 200
    body = response.json()
    assert body["model"]["baseAnalysisId"] == "analysis-1"
    assert body["appliedThroughSequence"] == 0
    assert body["readingOrder"] == [element["id"] for element in body["model"]["elements"]]
    assert "First" in body["result"]["contentMarkdown"]


def test_load_answers_the_full_typed_editor_shape(client):
    # 07-7.4.2: the response models forbid unknown keys, so a key the
    # projector adds or drops without the contract fails here.
    body = client.get(f"{BASE}/analysis-editor").json()

    assert set(body) == {
        "model",
        "tree",
        "readingOrder",
        "result",
        "appliedThroughSequence",
        "headEditId",
        "chunksStale",
    }
    assert set(body["model"]) == {"baseAnalysisId", "elements"}
    by_id = {element["id"]: element for element in body["model"]["elements"]}
    assert by_id["analysis-1:#/texts/1"] == {
        "id": "analysis-1:#/texts/1",
        "selfRef": "#/texts/1",
        "parentId": "analysis-1:#/body",
        "type": "text",
        "text": "First",
        "headingLevel": None,
        "children": [],
        "provenance": [],
        "editable": True,
        "supportedOperations": [
            "replaceText",
            "mergeText",
            "moveElement",
            "deleteElement",
            "deleteElements",
        ],
        "nonEditableReason": None,
        "table": None,
    }
    assert by_id["analysis-1:#/texts/0"]["headingLevel"] == 1
    assert by_id["analysis-1:#/texts/0"]["supportedOperations"] == [
        "replaceText",
        "setHeadingLevel",
        "deleteElement",
    ]
    body_group = by_id["analysis-1:#/body"]
    assert body_group["text"] is None
    assert body_group["parentId"] is None
    assert body_group["editable"] is False
    assert body_group["nonEditableReason"] == "Unspecified elements are not editable yet."
    assert body["tree"] == [
        {
            "elementId": "analysis-1:#/texts/0",
            "type": "section_header",
            "label": "Heading",
            "children": [
                {
                    "elementId": f"analysis-1:#/texts/{n}",
                    "type": "text",
                    "label": text,
                    "children": [],
                }
                for n, text in ((1, "First"), (2, "Second"), (3, "Third"))
            ],
        }
    ]
    assert body["chunksStale"] is False


def test_history_answers_each_payload_with_its_command_keys(client):
    element_id = _first_text_id(client)
    client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Saved")], "expectedAppliedThroughSequence": 0},
    )
    client.patch(
        f"{BASE}/analysis-edits/history/1",
        json={"active": False, "expectedAppliedThroughSequence": 1},
    )

    entries = client.get(f"{BASE}/analysis-edits/history").json()

    assert [entry["payload"] for entry in entries] == [
        {"elementId": element_id, "text": "Saved"},
        {"targetSequence": 1, "active": False},
    ]


def test_move_payload_reads_back_with_its_target_and_placement(client):
    ids = _ids_by_text(client)
    move = {
        "type": "moveElement",
        "elementId": ids["Third"],
        "targetElementId": ids["First"],
        "placement": "before",
    }
    client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [move], "expectedAppliedThroughSequence": 0},
    )

    [entry] = client.get(f"{BASE}/analysis-edits/history").json()

    assert entry["payload"] == {
        "elementId": ids["Third"],
        "targetElementId": ids["First"],
        "placement": "before",
    }


def test_a_stored_payload_over_the_request_bounds_still_reads_back():
    # Rows written before the bounds existed: only requests are bounded.
    long_id = "x" * (MAX_ELEMENT_ID_LENGTH + 1)
    entry = AnalysisEditHistoryEntryResponse(
        id="e",
        sequence=1,
        command_version=1,
        command_type="replaceText",
        payload={"elementId": long_id, "text": "t" * (MAX_ELEMENT_TEXT_LENGTH + 1)},
        command_hash="h",
        created_at="2026-01-01",
    )

    assert entry.model_dump(by_alias=True)["payload"]["elementId"] == long_id


def test_preview_projects_pending_commands_without_saving(client):
    element_id = _first_text_id(client)

    response = client.post(
        f"{BASE}/analysis-edits/preview",
        json={"commands": [_replace(element_id, "Previewed")]},
    )

    assert response.status_code == 200
    assert response.json()["appliedThroughSequence"] == 1
    assert "Previewed" in response.json()["result"]["contentMarkdown"]
    assert client.get(f"{BASE}/analysis-edits/history").json() == []


def test_save_appends_the_commands_and_returns_the_edited_result(client):
    element_id = _first_text_id(client)

    response = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Saved")], "expectedAppliedThroughSequence": 0},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["baseAnalysisId"] == "analysis-1"
    assert body["appliedThroughSequence"] == 1
    assert "Saved" in body["result"]["contentMarkdown"]


def _without_completed_at(editor: dict) -> dict:
    """An editor response without the time its working result was built."""
    return editor | {"result": editor["result"] | {"completedAt": None}}


def test_save_answers_the_editor_and_the_history_a_reload_would_read(client):
    """One request: the client needs no reload of the editor or the history."""
    ids = _ids_by_text(client)
    client.post(
        f"{BASE}/analysis-edits",
        json={
            "commands": [{"type": "deleteElement", "elementId": ids["First"]}],
            "expectedAppliedThroughSequence": 0,
        },
    )

    body = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(ids["Third"], "Saved")], "expectedAppliedThroughSequence": 1},
    ).json()

    editor = body["editor"]
    assert set(editor) == {
        "model",
        "tree",
        "readingOrder",
        "result",
        "appliedThroughSequence",
        "headEditId",
        "chunksStale",
    }
    assert set(editor["model"]) == {"baseAnalysisId", "elements"}
    assert editor["appliedThroughSequence"] == body["appliedThroughSequence"] == 2
    assert _texts_in_reading_order(editor) == ["Heading", "Second", "Saved"]
    assert _without_completed_at(editor) == _without_completed_at(
        client.get(f"{BASE}/analysis-editor").json()
    )
    assert body["history"] == client.get(f"{BASE}/analysis-edits/history").json()
    assert [(entry["sequence"], entry["active"]) for entry in body["history"]] == [
        (1, True),
        (2, True),
    ]


def test_history_lists_saved_commands_with_their_state(client):
    element_id = _first_text_id(client)
    client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Saved")], "expectedAppliedThroughSequence": 0},
    )

    response = client.get(f"{BASE}/analysis-edits/history")

    assert response.status_code == 200
    [entry] = response.json()
    assert (entry["sequence"], entry["commandType"], entry["active"]) == (1, "replaceText", True)


def test_set_active_reverts_a_saved_command(client):
    element_id = _first_text_id(client)
    client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Saved")], "expectedAppliedThroughSequence": 0},
    )

    response = client.patch(
        f"{BASE}/analysis-edits/history/1",
        json={"active": False, "expectedAppliedThroughSequence": 1},
    )

    assert response.status_code == 200
    assert response.json()["appliedThroughSequence"] == 2
    assert "Saved" not in response.json()["result"]["contentMarkdown"]


def test_history_marks_a_reverted_command_and_its_toggle(client):
    element_id = _first_text_id(client)
    client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Saved")], "expectedAppliedThroughSequence": 0},
    )
    client.patch(
        f"{BASE}/analysis-edits/history/1",
        json={"active": False, "expectedAppliedThroughSequence": 1},
    )

    entries = client.get(f"{BASE}/analysis-edits/history").json()

    assert [(e["sequence"], e["commandType"], e["active"]) for e in entries] == [
        (1, "replaceText", False),
        (2, "setCommandActive", None),
    ]


# --- Every command type the request schema accepts, through HTTP -------------


def test_set_heading_level_changes_the_heading_level(client):
    ids = _ids_by_text(client)

    response = _preview(
        client, {"type": "setHeadingLevel", "elementId": ids["Heading"], "level": 3}
    )

    assert response.status_code == 200
    assert _element_with_text(response.json(), "Heading")["headingLevel"] == 3
    assert "### Heading" in response.json()["result"]["contentMarkdown"]


def test_merge_text_joins_the_paragraphs_with_the_separator(client):
    ids = _ids_by_text(client)

    response = _preview(
        client,
        {"type": "mergeText", "elementIds": [ids["First"], ids["Second"]], "separator": " + "},
    )

    assert response.status_code == 200
    assert _texts_in_reading_order(response.json()) == ["Heading", "First + Second", "Third"]


def test_delete_element_removes_one_element(client):
    ids = _ids_by_text(client)

    response = _preview(client, {"type": "deleteElement", "elementId": ids["Second"]})

    assert response.status_code == 200
    assert _texts_in_reading_order(response.json()) == ["Heading", "First", "Third"]


def test_delete_elements_removes_every_listed_element(client):
    ids = _ids_by_text(client)

    response = _preview(
        client, {"type": "deleteElements", "elementIds": [ids["First"], ids["Third"]]}
    )

    assert response.status_code == 200
    assert _texts_in_reading_order(response.json()) == ["Heading", "Second"]


def test_move_element_before_another_element(client):
    ids = _ids_by_text(client)

    response = _preview(
        client,
        {
            "type": "moveElement",
            "elementId": ids["Third"],
            "targetElementId": ids["First"],
            "placement": "before",
        },
    )

    assert response.status_code == 200
    assert _texts_in_reading_order(response.json()) == ["Heading", "Third", "First", "Second"]


def test_move_element_after_a_target(client):
    ids = _ids_by_text(client)

    response = _preview(
        client,
        {
            "type": "moveElement",
            "elementId": ids["First"],
            "targetElementId": ids["Third"],
            "placement": "after",
        },
    )

    assert response.status_code == 200
    assert _texts_in_reading_order(response.json()) == ["Heading", "Second", "Third", "First"]


def test_move_element_inside_a_heading(client):
    ids = _ids_by_text(client)

    response = _preview(
        client,
        {
            "type": "moveElement",
            "elementId": ids["Third"],
            "targetElementId": ids["Heading"],
            "placement": "inside",
        },
    )

    assert response.status_code == 200
    body = response.json()
    heading = _element_with_text(body, "Heading")
    assert _element_with_text(body, "Third")["parentId"] == heading["id"]
    assert heading["children"] == [_element_with_text(body, "Third")["id"]]


def test_merge_of_a_heading_with_a_paragraph_is_a_bad_request(client):
    ids = _ids_by_text(client)

    response = _preview(client, {"type": "mergeText", "elementIds": [ids["Heading"], ids["First"]]})

    assert response.status_code == 400
    assert "merged" in response.json()["detail"]


# --- Error cases --------------------------------------------------------------


def test_missing_document_is_not_found(client):
    response = client.get("/api/documents/missing/analysis-editor")

    assert response.status_code == 404
    assert "Document not found" in response.json()["detail"]


def test_missing_analysis_is_not_found(client):
    response = client.get(f"{BASE}/analysis-editor", params={"analysisId": "missing"})

    assert response.status_code == 404
    assert "Analysis not found" in response.json()["detail"]


def test_save_against_a_stale_sequence_is_a_conflict(client):
    element_id = _first_text_id(client)

    response = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Late")], "expectedAppliedThroughSequence": 5},
    )

    assert response.status_code == 409
    assert client.get(f"{BASE}/analysis-edits/history").json() == []


def test_command_on_an_unknown_element_is_a_bad_request(client):
    response = client.post(
        f"{BASE}/analysis-edits/preview",
        json={"commands": [_replace("analysis-1:#/texts/99", "Nope")]},
    )

    assert response.status_code == 400
    assert "Unknown editor element" in response.json()["detail"]


def test_unknown_command_type_is_rejected_by_validation(client):
    response = client.post(
        f"{BASE}/analysis-edits/preview",
        json={"commands": [{"type": "rewriteEverything", "elementId": "x"}]},
    )

    assert response.status_code == 422


# --- Request bounds (08 MIN) --------------------------------------------------


def test_an_oversized_replacement_text_is_rejected_by_validation(client):
    element_id = _first_text_id(client)

    response = _preview(client, _replace(element_id, "x" * (MAX_ELEMENT_TEXT_LENGTH + 1)))

    assert response.status_code == 422


def test_an_oversized_element_id_is_rejected_by_validation(client):
    oversized_id = "x" * (MAX_ELEMENT_ID_LENGTH + 1)

    response = _preview(client, {"type": "deleteElement", "elementId": oversized_id})

    assert response.status_code == 422


def test_a_text_at_the_bound_is_accepted(client):
    element_id = _first_text_id(client)

    response = _preview(client, _replace(element_id, "x" * MAX_ELEMENT_TEXT_LENGTH))

    assert response.status_code == 200


# --- Optimistic edit concurrency (ETag / If-Match / expectedHeadEditId) -------


def test_editor_and_save_emit_head_edit_id_and_etag(client):
    initial = client.get(f"{BASE}/analysis-editor")
    assert initial.status_code == 200
    assert initial.json()["headEditId"] is None
    assert initial.headers["etag"] == '"0"'

    element_id = _first_text_id(client)
    saved = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "First edit")]},
    )
    assert saved.status_code == 200
    body = saved.json()
    head_id = body["headEditId"]
    assert isinstance(head_id, str) and head_id
    assert body["editor"]["headEditId"] == head_id
    assert body["history"][-1]["id"] == head_id
    assert saved.headers["etag"] == f'"{head_id}"'

    reloaded = client.get(f"{BASE}/analysis-editor")
    assert reloaded.status_code == 200
    assert reloaded.json()["headEditId"] == head_id
    assert reloaded.headers["etag"] == f'"{head_id}"'


def test_save_without_expected_revision_is_backwards_compatible(client):
    element_id = _first_text_id(client)
    first = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Edit 1")]},
    )
    assert first.status_code == 200
    first_head = first.json()["headEditId"]

    second = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Edit 2")]},
    )
    assert second.status_code == 200
    second_head = second.json()["headEditId"]
    assert second_head != first_head
    assert second.json()["appliedThroughSequence"] == 2
    assert len(client.get(f"{BASE}/analysis-edits/history").json()) == 2


def test_save_with_matching_expected_head_edit_id_succeeds_and_advances_head(client):
    element_id = _first_text_id(client)
    first = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Edit 1")], "expectedHeadEditId": None},
    )
    assert first.status_code == 200
    first_head = first.json()["headEditId"]
    assert first_head is not None

    second = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Edit 2")], "expectedHeadEditId": first_head},
    )
    assert second.status_code == 200
    second_head = second.json()["headEditId"]
    assert second_head is not None and second_head != first_head
    assert second.headers["etag"] == f'"{second_head}"'


def test_save_with_matching_if_match_succeeds_and_advances_head(client):
    element_id = _first_text_id(client)
    initial_etag = client.get(f"{BASE}/analysis-editor").headers["etag"]
    assert initial_etag == '"0"'

    first = client.post(
        f"{BASE}/analysis-edits",
        headers={"If-Match": initial_etag},
        json={"commands": [_replace(element_id, "Via If-Match 1")]},
    )
    assert first.status_code == 200
    first_etag = first.headers["etag"]
    first_head = first.json()["headEditId"]
    assert first_etag == f'"{first_head}"'

    second = client.post(
        f"{BASE}/analysis-edits",
        headers={"If-Match": f"W/{first_etag}"},
        json={"commands": [_replace(element_id, "Via If-Match 2")]},
    )
    assert second.status_code == 200
    assert second.json()["headEditId"] != first_head


def test_save_with_stale_expected_head_edit_id_returns_409_without_mutating_history(client):
    element_id = _first_text_id(client)
    first = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "Collaborator A")]},
    )
    assert first.status_code == 200
    current_head = first.json()["headEditId"]

    stale = client.post(
        f"{BASE}/analysis-edits",
        json={
            "commands": [_replace(element_id, "Collaborator B stale")],
            "expectedHeadEditId": "0",
            "expectedAppliedThroughSequence": 0,
        },
    )
    assert stale.status_code == 409
    assert stale.headers["etag"] == f'"{current_head}"'
    detail = stale.json()["detail"]
    assert detail["currentHeadEditId"] == current_head
    assert detail["expectedHeadEditId"] is None
    assert "newer revision" in detail["message"]

    history = client.get(f"{BASE}/analysis-edits/history").json()
    assert len(history) == 1
    assert history[0]["id"] == current_head
    assert (
        "Collaborator A"
        in client.get(f"{BASE}/analysis-editor").json()["result"]["contentMarkdown"]
    )


def test_save_with_stale_if_match_returns_409_without_mutating_history(client):
    element_id = _first_text_id(client)
    first = client.post(
        f"{BASE}/analysis-edits",
        json={"commands": [_replace(element_id, "First edit")]},
    )
    first_head = first.json()["headEditId"]
    second = client.post(
        f"{BASE}/analysis-edits",
        headers={"If-Match": f'"{first_head}"'},
        json={"commands": [_replace(element_id, "Second edit")]},
    )
    assert second.status_code == 200
    second_head = second.json()["headEditId"]

    conflict = client.post(
        f"{BASE}/analysis-edits",
        headers={"If-Match": f'"{first_head}"'},
        json={"commands": [_replace(element_id, "Stale edit")]},
    )
    assert conflict.status_code == 409
    assert conflict.headers["etag"] == f'"{second_head}"'
    detail = conflict.json()["detail"]
    assert detail["currentHeadEditId"] == second_head
    assert detail["expectedHeadEditId"] == first_head
    assert len(client.get(f"{BASE}/analysis-edits/history").json()) == 2


def test_save_with_conflicting_if_match_and_expected_head_returns_400(client):
    element_id = _first_text_id(client)
    response = client.post(
        f"{BASE}/analysis-edits",
        headers={"If-Match": '"head-a"'},
        json={
            "commands": [_replace(element_id, "Ambiguous")],
            "expectedHeadEditId": "head-b",
        },
    )
    assert response.status_code == 400
    assert "do not match" in response.json()["detail"]
