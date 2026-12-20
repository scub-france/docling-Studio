"""The library (#460): the analyses of each document summed up for the
documents list, and the choice of the current one, on a real database."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.documents import router as documents_router
from api.errors import install_error_handlers
from api.library import router
from api.state import AppState, get_app_state
from domain.authorization import AccessScope
from domain.models import AnalysisJob, AnalysisStatus, Document
from domain.page_review import PageReview
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from services.current_analysis import CurrentAnalysisResolver
from services.library_service import (
    AnalysisCannotBeCurrentError,
    LibraryNotFoundError,
    LibraryService,
)

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
_SCOPE = AccessScope.system_default()


async def _add_document(doc_id: str, *, minutes: int = 0) -> None:
    await SqliteDocumentRepository().insert(
        Document(
            id=doc_id,
            filename=f"{doc_id}.pdf",
            storage_path=f"/tmp/{doc_id}.pdf",
            created_at=T0 + timedelta(minutes=minutes),
        ),
        scope=_SCOPE,
    )


async def _add_analysis(
    analysis_id: str,
    doc_id: str,
    status: AnalysisStatus = AnalysisStatus.COMPLETED,
    *,
    minutes: int = 0,
    select: bool = True,
) -> None:
    analyses = SqliteAnalysisRepository()
    job = AnalysisJob(
        id=analysis_id,
        document_id=doc_id,
        status=status,
        document_json="{}" if status == AnalysisStatus.COMPLETED else None,
        pages_json="[]",
        error_message="boom" if status == AnalysisStatus.FAILED else None,
        created_at=T0 + timedelta(minutes=minutes),
    )
    await analyses.insert(job, scope=_SCOPE)
    if status == AnalysisStatus.COMPLETED and select:
        await analyses.complete_and_select(job, scope=_SCOPE)
    else:
        await analyses.update_status(job, scope=_SCOPE)


def _service(graph_writer=None, results=None) -> LibraryService:
    analyses = SqliteAnalysisRepository()
    return LibraryService(
        document_repo=SqliteDocumentRepository(),
        analysis_repo=analyses,
        current_analysis=CurrentAnalysisResolver(
            state_repo=SqliteDocumentAnalysisRepository(), analysis_repo=analyses
        ),
        review_repo=SqlitePageReviewRepository(),
        results=results or MagicMock(),
        graph_writer=graph_writer,
    )


@pytest.fixture
async def library(tmp_path, monkeypatch) -> LibraryService:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "library.db"))
    await database.init_db()
    return _service()


def _by_document(overview) -> dict:
    return {entry.document_id: entry for entry in overview}


async def test_an_empty_library_has_no_overview(library):
    assert await library.read_overview(scope=_SCOPE) == []


async def test_a_document_without_analysis_says_so(library):
    await _add_document("plain")

    [entry] = await library.read_overview(scope=_SCOPE)

    assert entry.document_id == "plain"
    assert entry.current_analysis_id is None
    assert entry.analysis_count == 0
    assert entry.latest is None
    assert entry.verified_page_count == 0


async def test_the_overview_follows_the_order_of_the_documents_list(library):
    await _add_document("old", minutes=0)
    await _add_document("new", minutes=5)

    assert [entry.document_id for entry in await library.read_overview(scope=_SCOPE)] == [
        "new",
        "old",
    ]


async def test_a_document_counts_its_analyses_and_names_the_current_and_the_latest(library):
    await _add_document("doc")
    await _add_analysis("first", "doc", minutes=1)
    await _add_analysis("second", "doc", minutes=2)
    await _add_analysis("failed", "doc", AnalysisStatus.FAILED, minutes=3)

    [entry] = await library.read_overview(scope=_SCOPE)

    assert entry.analysis_count == 3
    # The failed run is the latest; the last completed one stays current.
    assert entry.current_analysis_id == "second"
    assert entry.latest.id == "failed"
    assert entry.latest.status == AnalysisStatus.FAILED
    assert entry.latest.error_message == "boom"
    assert entry.latest.document_filename == "doc.pdf"
    # A summary: none of the content is loaded.
    assert entry.latest.pages_json is None
    assert entry.latest.document_json is None


async def test_a_running_analysis_shows_as_the_latest_of_a_document_with_no_current_one(library):
    await _add_document("doc")
    await _add_analysis("running", "doc", AnalysisStatus.RUNNING)

    [entry] = await library.read_overview(scope=_SCOPE)

    assert entry.current_analysis_id is None
    assert entry.latest.status == AnalysisStatus.RUNNING
    assert entry.analysis_count == 1


async def test_each_document_gets_its_own_figures(library):
    await _add_document("a", minutes=0)
    await _add_document("b", minutes=1)
    await _add_analysis("a1", "a")
    await _add_analysis("b1", "b", minutes=1)
    await _add_analysis("b2", "b", minutes=2)

    overview = _by_document(await library.read_overview(scope=_SCOPE))

    assert (overview["a"].analysis_count, overview["a"].latest.id) == (1, "a1")
    assert (overview["b"].analysis_count, overview["b"].latest.id) == (2, "b2")


async def test_verified_pages_are_those_of_the_current_analysis_and_unchanged(library):
    await _add_document("doc")
    await _add_analysis("first", "doc", minutes=1)
    await _add_analysis("second", "doc", minutes=2)
    reviews = SqlitePageReviewRepository()
    for analysis_id, page, modified in [
        ("first", 1, False),
        ("second", 1, False),
        ("second", 2, False),
        ("second", 3, True),
    ]:
        await reviews.save(
            PageReview(analysis_id, page, "hash", datetime.now(UTC), modified_since=modified),
            scope=_SCOPE,
        )

    [entry] = await library.read_overview(scope=_SCOPE)

    assert entry.current_analysis_id == "second"
    assert entry.verified_page_count == 2


async def test_selecting_makes_an_older_analysis_the_current_one(library):
    await _add_document("doc")
    await _add_analysis("first", "doc", minutes=1)
    await _add_analysis("second", "doc", minutes=2)

    assert await library.select_current("doc", "first", scope=_SCOPE) == "first"

    [entry] = await library.read_overview(scope=_SCOPE)
    assert entry.current_analysis_id == "first"
    # The latest run is still the latest.
    assert entry.latest.id == "second"


async def test_selecting_the_current_analysis_again_changes_nothing(library):
    await _add_document("doc")
    await _add_analysis("only", "doc")

    assert await library.select_current("doc", "only", scope=_SCOPE) == "only"
    assert (await library.read_overview(scope=_SCOPE))[0].current_analysis_id == "only"


@pytest.mark.parametrize("status", [AnalysisStatus.FAILED, AnalysisStatus.RUNNING])
async def test_an_analysis_that_did_not_complete_cannot_be_made_current(library, status):
    await _add_document("doc")
    await _add_analysis("done", "doc", minutes=1)
    await _add_analysis("other", "doc", status, minutes=2)

    with pytest.raises(AnalysisCannotBeCurrentError):
        await library.select_current("doc", "other", scope=_SCOPE)

    assert (await library.read_overview(scope=_SCOPE))[0].current_analysis_id == "done"


async def test_an_analysis_of_another_document_cannot_be_selected(library):
    await _add_document("mine", minutes=0)
    await _add_document("theirs", minutes=1)
    await _add_analysis("mine-1", "mine")
    await _add_analysis("theirs-1", "theirs")

    with pytest.raises(LibraryNotFoundError):
        await library.select_current("mine", "theirs-1", scope=_SCOPE)

    overview = _by_document(await library.read_overview(scope=_SCOPE))
    assert overview["mine"].current_analysis_id == "mine-1"
    assert overview["theirs"].current_analysis_id == "theirs-1"


async def test_selecting_in_an_unknown_document_or_an_unknown_analysis_is_not_found(library):
    await _add_document("doc")
    await _add_analysis("only", "doc")

    with pytest.raises(LibraryNotFoundError):
        await library.select_current("nope", "only", scope=_SCOPE)
    with pytest.raises(LibraryNotFoundError):
        await library.select_current("doc", "nope", scope=_SCOPE)


async def test_selecting_mirrors_the_analysis_into_the_graph_and_survives_its_failure(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "graph.db"))
    await database.init_db()
    await _add_document("doc")
    await _add_analysis("first", "doc", minutes=1)
    await _add_analysis("second", "doc", minutes=2)
    snapshot = MagicMock()
    snapshot.projection.document_json = '{"edited": true}'
    results = MagicMock(load_editor=AsyncMock(return_value=snapshot))
    graph = MagicMock(write_document_tree=AsyncMock(side_effect=RuntimeError("neo4j down")))
    library = _service(graph_writer=graph, results=results)

    await library.select_current("doc", "first", scope=_SCOPE)

    results.load_editor.assert_awaited_once_with("doc", "first", scope=_SCOPE)
    graph.write_document_tree.assert_awaited_once_with(
        doc_id="doc", filename="doc.pdf", document_json='{"edited": true}', org_id=_SCOPE.org_id
    )
    # The graph failed; the selection stands.
    assert (await library.read_overview(scope=_SCOPE))[0].current_analysis_id == "first"


# --- The routes --------------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "library-api.db"))

    async def seed() -> LibraryService:
        await database.init_db()
        await _add_document("plain", minutes=0)
        await _add_document("doc", minutes=1)
        await _add_analysis("first", "doc", minutes=1)
        await _add_analysis("second", "doc", minutes=2)
        await _add_analysis("failed", "doc", AnalysisStatus.FAILED, minutes=3)
        return _service()

    service = asyncio.run(seed())
    app = FastAPI()
    install_error_handlers(app)
    # As in main.py: the library router first.
    app.include_router(router)
    app.include_router(documents_router)
    app.dependency_overrides[get_app_state] = lambda: AppState(library_service=service)
    with TestClient(app) as test_client:
        yield test_client


def test_the_overview_route_is_not_taken_for_a_document_id(client):
    response = client.get("/api/documents/analysis-overview")

    assert response.status_code == 200
    doc, plain = response.json()
    assert doc == {
        "documentId": "doc",
        "currentAnalysisId": "second",
        "analysisCount": 3,
        "latestAnalysis": {
            "id": "failed",
            "documentId": "doc",
            "documentFilename": "doc.pdf",
            "status": "FAILED",
            "errorMessage": "boom",
            "progressCurrent": None,
            "progressTotal": None,
            "startedAt": None,
            "completedAt": None,
            "createdAt": doc["latestAnalysis"]["createdAt"],
            "verifiedPageCount": 0,
        },
        "verifiedPageCount": 0,
    }
    assert plain == {
        "documentId": "plain",
        "currentAnalysisId": None,
        "analysisCount": 0,
        "latestAnalysis": None,
        "verifiedPageCount": 0,
    }


def test_put_selects_the_current_analysis(client):
    response = client.put("/api/documents/doc/current-analysis", json={"analysisId": "first"})

    assert response.status_code == 200
    assert response.json() == {"documentId": "doc", "currentAnalysisId": "first"}
    assert client.get("/api/documents/analysis-overview").json()[0]["currentAnalysisId"] == "first"


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/api/documents/doc/current-analysis", {"analysisId": "failed"}, 409),
        ("/api/documents/doc/current-analysis", {"analysisId": "nope"}, 404),
        ("/api/documents/nope/current-analysis", {"analysisId": "first"}, 404),
        ("/api/documents/plain/current-analysis", {"analysisId": "first"}, 404),
        ("/api/documents/doc/current-analysis", {"analysisId": ""}, 422),
        ("/api/documents/doc/current-analysis", {}, 422),
    ],
)
def test_what_cannot_be_selected_is_refused(client, path, body, status):
    assert client.put(path, json=body).status_code == status
    assert client.get("/api/documents/analysis-overview").json()[0]["currentAnalysisId"] == "second"
