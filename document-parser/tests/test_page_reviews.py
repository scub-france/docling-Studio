"""Verified pages (#459): the fingerprint rule, the service on a real editor
and database, and the routes."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict

import pytest
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.errors import install_error_handlers
from api.page_reviews import router
from api.state import AppState, get_app_state
from domain.analysis_editing import CommandActivation, EditCommand
from domain.models import AnalysisJob, AnalysisStatus, Document
from domain.page_review import (
    PageReviewNotFoundError,
    PageReviewUnavailableError,
    hash_page,
    hash_pages,
)
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_pages import extract_pages_detail
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from services.analysis_edit_service import AnalysisEditService
from services.current_analysis import CurrentAnalysisResolver
from services.page_review_service import PageReviewService
from tests.analysis_state_helpers import set_selection

DOC = "doc-1"
ANALYSIS = "analysis-1"

# --- The fingerprint ---------------------------------------------------------


def _page(*elements: dict) -> dict:
    return {"page_number": 1, "width": 600.0, "height": 800.0, "elements": list(elements)}


def _element(content: str, **overrides) -> dict:
    return {
        "type": "text",
        "bbox": [10.0, 20.0, 110.0, 40.0],
        "content": content,
        "level": 0,
        "self_ref": "#/texts/0",
        **overrides,
    }


def test_the_fingerprint_ignores_references_renumbered_elsewhere():
    assert hash_page(_page(_element("A", self_ref="#/texts/4"))) == hash_page(
        _page(_element("A", self_ref="#/texts/3"))
    )


def test_the_fingerprint_survives_a_json_round_trip_of_the_coordinates():
    drifted = _element("A", bbox=[10.0000001, 20.0, 110.0, 39.9999999])
    assert hash_page(_page(drifted)) == hash_page(_page(_element("A")))


@pytest.mark.parametrize(
    "changed",
    [
        _element("B"),
        _element("A", type="section_header"),
        _element("A", level=2),
        _element("A", bbox=[10.0, 20.0, 110.0, 44.0]),
    ],
    ids=["text", "kind", "heading level", "place"],
)
def test_the_fingerprint_changes_with_what_a_reader_checks(changed):
    assert hash_page(_page(changed)) != hash_page(_page(_element("A")))


def test_the_fingerprint_changes_with_the_reading_order():
    first, second = _element("A"), _element("B")
    assert hash_page(_page(first, second)) != hash_page(_page(second, first))


def test_a_removed_element_changes_the_fingerprint():
    assert hash_page(_page(_element("A"), _element("B"))) != hash_page(_page(_element("A")))


def test_hash_pages_keys_by_page_number_and_reads_no_result_as_no_page():
    pages = [{**_page(_element("A")), "page_number": 2}]
    assert list(hash_pages(json.dumps(pages))) == [2]
    assert hash_pages(None) == {}
    assert hash_pages("") == {}


# --- The service, on a real editor -------------------------------------------


def _docling_document() -> DoclingDocument:
    """Two pages: a heading and two paragraphs on the first, one paragraph on
    the second."""
    document = DoclingDocument(name="fixture")
    for page_no in (1, 2):
        document.add_page(page_no=page_no, size=Size(width=600, height=800))

    def prov(page_no: int, top: float) -> ProvenanceItem:
        return ProvenanceItem(
            page_no=page_no,
            bbox=BoundingBox(l=50, t=top, r=550, b=top + 30),
            charspan=(0, 1),
        )

    document.add_heading(text="Heading", level=1, prov=prov(1, 50))
    document.add_text(label=DocItemLabel.TEXT, text="First", prov=prov(1, 100))
    document.add_text(label=DocItemLabel.TEXT, text="Second", prov=prov(1, 150))
    document.add_text(label=DocItemLabel.TEXT, text="Third", prov=prov(2, 50))
    return document


async def _seed(*, status=AnalysisStatus.COMPLETED, with_docling=True):
    await database.init_db()
    documents = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    state = SqliteDocumentAnalysisRepository()
    await documents.insert(Document(id=DOC, filename="fixture.pdf", storage_path="/tmp/f.pdf"))
    document = _docling_document()
    pages, _ = extract_pages_detail(document)
    job = AnalysisJob(
        id=ANALYSIS,
        document_id=DOC,
        status=status,
        content_markdown="First",
        content_html="<p>First</p>",
        pages_json=json.dumps([asdict(page) for page in pages]),
        document_json=document.model_dump_json() if with_docling else None,
    )
    await analyses.insert(job)
    await analyses.update_status(job)
    if status == AnalysisStatus.COMPLETED:
        await set_selection(DOC, ANALYSIS)
    edits = AnalysisEditService(
        analysis_repo=analyses,
        document_repo=documents,
        analysis_state_repo=state,
        current_analysis=CurrentAnalysisResolver(state_repo=state, analysis_repo=analyses),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )
    reviews = PageReviewService(
        analysis_repo=analyses, review_repo=SqlitePageReviewRepository(), results=edits
    )
    edits.add_result_listener(reviews)
    return edits, reviews, analyses


@pytest.fixture
async def wired(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "reviews.db"))
    return await _seed()


async def _id_of(edits: AnalysisEditService, text: str) -> str:
    snapshot = await edits.load_editor(DOC, ANALYSIS)
    return next(element.id for element in snapshot.projection.elements if element.text == text)


def _states(state) -> dict[int, bool]:
    return {review.page_number: review.modified_since for review in state.reviews}


async def test_nothing_is_verified_at_first(wired):
    _, reviews, _ = wired

    state = await reviews.read(ANALYSIS)

    assert state.page_count == 2
    assert state.reviews == ()
    assert state.verified_count == 0


async def test_verifying_a_page_marks_it_and_counts_it(wired):
    _, reviews, _ = wired

    state = await reviews.verify(ANALYSIS, 2)

    assert _states(state) == {2: False}
    assert state.verified_count == 1
    assert _states(await reviews.read(ANALYSIS)) == {2: False}


async def test_unverifying_takes_the_mark_off_and_is_idempotent(wired):
    _, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)

    assert (await reviews.unverify(ANALYSIS, 1)).reviews == ()
    assert (await reviews.unverify(ANALYSIS, 1)).reviews == ()


async def test_a_saved_edit_on_a_verified_page_reads_modified_since(wired):
    edits, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)
    await reviews.verify(ANALYSIS, 2)

    await edits.save(
        DOC,
        [EditCommand("replaceText", {"elementId": await _id_of(edits, "First"), "text": "Fixed"})],
        0,
    )
    state = await reviews.read(ANALYSIS)

    assert _states(state) == {1: True, 2: False}
    assert state.verified_count == 1


async def test_the_flag_is_stored_as_soon_as_the_edit_is_saved(wired):
    """Listings count verified pages from the stored flags, without a read."""
    edits, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)
    await reviews.verify(ANALYSIS, 2)
    assert await reviews.count_verified([ANALYSIS, "other"]) == {ANALYSIS: 2}

    await edits.save(
        DOC,
        [EditCommand("replaceText", {"elementId": await _id_of(edits, "Third"), "text": "3rd"})],
        0,
    )

    assert await reviews.count_verified([ANALYSIS]) == {ANALYSIS: 1}


async def test_every_listener_hears_of_a_saved_edit_even_after_one_that_fails(wired):
    """The edit service tells a list (#486): a listener added later does not
    take the place of the page reviews, and one that fails silences nobody."""
    edits, reviews, _ = wired
    heard: list[str] = []

    class _Failing:
        async def on_result_saved(self, analysis_id: str, pages_json: str) -> None:
            raise RuntimeError("boom")

    class _Recording:
        async def on_result_saved(self, analysis_id: str, pages_json: str) -> None:
            heard.append(analysis_id)

    edits.add_result_listener(_Failing())
    edits.add_result_listener(_Recording())
    await reviews.verify(ANALYSIS, 1)

    await edits.save(
        DOC,
        [EditCommand("replaceText", {"elementId": await _id_of(edits, "First"), "text": "Fixed"})],
        0,
    )

    assert heard == [ANALYSIS]
    assert await reviews.count_verified([ANALYSIS]) == {}


async def test_reverting_the_edit_gives_the_verified_mark_back(wired):
    edits, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)
    await edits.save(
        DOC,
        [EditCommand("replaceText", {"elementId": await _id_of(edits, "First"), "text": "Fixed"})],
        0,
    )
    assert _states(await reviews.read(ANALYSIS)) == {1: True}

    await edits.set_command_active(DOC, CommandActivation(target_sequence=1, active=False), 1)

    assert _states(await reviews.read(ANALYSIS)) == {1: False}
    assert await reviews.count_verified([ANALYSIS]) == {ANALYSIS: 1}


async def test_verifying_again_accepts_the_page_as_edited(wired):
    edits, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)
    await edits.save(
        DOC,
        [EditCommand("replaceText", {"elementId": await _id_of(edits, "First"), "text": "Fixed"})],
        0,
    )

    state = await reviews.verify(ANALYSIS, 1)

    assert _states(state) == {1: False}


async def test_deleting_an_element_touches_its_page_only(wired):
    """Deleting renumbers references in the Docling document: a page nobody
    touched must keep its mark."""
    edits, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)
    await reviews.verify(ANALYSIS, 2)

    await edits.save(
        DOC, [EditCommand("deleteElement", {"elementId": await _id_of(edits, "First")})], 0
    )

    assert _states(await reviews.read(ANALYSIS)) == {1: True, 2: False}


async def test_moving_an_element_changes_the_reading_order_of_its_page(wired):
    edits, reviews, _ = wired
    await reviews.verify(ANALYSIS, 1)
    await reviews.verify(ANALYSIS, 2)

    await edits.save(
        DOC,
        [
            EditCommand(
                "moveElement",
                {
                    "elementId": await _id_of(edits, "Second"),
                    "targetElementId": await _id_of(edits, "First"),
                    "placement": "before",
                },
            )
        ],
        0,
    )

    assert _states(await reviews.read(ANALYSIS)) == {1: True, 2: False}


@pytest.mark.parametrize("page_number", [0, 3, 99])
async def test_a_page_the_analysis_does_not_have_cannot_be_marked(wired, page_number):
    _, reviews, _ = wired

    with pytest.raises(PageReviewNotFoundError):
        await reviews.verify(ANALYSIS, page_number)
    with pytest.raises(PageReviewNotFoundError):
        await reviews.unverify(ANALYSIS, page_number)


async def test_an_unknown_analysis_is_not_found(wired):
    _, reviews, _ = wired

    with pytest.raises(PageReviewNotFoundError):
        await reviews.read("nope")
    with pytest.raises(PageReviewNotFoundError):
        await reviews.verify("nope", 1)


async def test_deleting_the_analysis_deletes_its_marks(wired):
    _, reviews, analyses = wired
    await reviews.verify(ANALYSIS, 1)

    await analyses.delete_by_document(DOC)

    assert await SqlitePageReviewRepository().list_for_analysis(ANALYSIS) == []


async def test_an_analysis_that_is_not_completed_cannot_be_verified(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "running.db"))
    _, reviews, _ = await _seed(status=AnalysisStatus.RUNNING)

    assert (await reviews.read(ANALYSIS)).page_count == 0
    with pytest.raises(PageReviewUnavailableError):
        await reviews.verify(ANALYSIS, 1)


async def test_an_analysis_without_docling_document_is_verified_as_converted(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "plain.db"))
    _, reviews, _ = await _seed(with_docling=False)

    state = await reviews.verify(ANALYSIS, 2)

    assert state.page_count == 2
    assert _states(state) == {2: False}


# --- The routes --------------------------------------------------------------

BASE = f"/api/analyses/{ANALYSIS}/page-reviews"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "reviews-api.db"))
    _, reviews, _ = asyncio.run(_seed())
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_app_state] = lambda: AppState(page_review_service=reviews)
    with TestClient(app) as test_client:
        yield test_client


def test_get_answers_the_state_of_an_analysis(client):
    assert client.get(BASE).json() == {
        "analysisId": ANALYSIS,
        "pageCount": 2,
        "verifiedCount": 0,
        "pages": [],
    }


def test_put_then_delete_mark_and_unmark_a_page(client):
    marked = client.put(f"{BASE}/2")

    assert marked.status_code == 200
    body = marked.json()
    assert body["verifiedCount"] == 1
    assert [(page["pageNumber"], page["modifiedSince"]) for page in body["pages"]] == [(2, False)]
    assert body["pages"][0]["verifiedAt"]
    assert client.get(BASE).json() == body

    unmarked = client.delete(f"{BASE}/2")

    assert unmarked.status_code == 200
    assert unmarked.json()["pages"] == []
    assert client.delete(f"{BASE}/2").status_code == 200


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("put", f"{BASE}/3", 404),
        ("delete", f"{BASE}/3", 404),
        ("put", f"{BASE}/0", 422),
        ("put", f"{BASE}/first", 422),
        ("get", "/api/analyses/nope/page-reviews", 404),
        ("put", "/api/analyses/nope/page-reviews/1", 404),
    ],
)
def test_what_does_not_exist_is_refused(client, method, path, status):
    assert getattr(client, method)(path).status_code == status


def test_an_analysis_still_running_answers_409(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "running-api.db"))
    _, reviews, _ = asyncio.run(_seed(status=AnalysisStatus.RUNNING))
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_app_state] = lambda: AppState(page_review_service=reviews)
    with TestClient(app) as test_client:
        response = test_client.put(f"{BASE}/1")

    assert response.status_code == 409
    assert response.json() == {"detail": "Only a completed analysis can be verified"}
