"""The sample document (#458): the shipped files, the service and its routes,
on a real database and the real importer."""

from __future__ import annotations

import asyncio
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.documents import router as documents_router
from api.errors import install_error_handlers
from api.sample_document import router
from api.state import AppState, get_app_state
from infra.docling_importer import DoclingDocumentImporter
from infra.document_file_store import LocalDocumentFileStore
from infra.pdf_inspector import PdfiumInspector
from infra.sample_document_source import SAMPLE_DIRECTORY, BundledSampleDocument
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from persistence.store_repo import SqliteStoreRepository
from persistence.tag_repo import SqliteTagRepository
from services.analysis_service import AnalysisService
from services.current_analysis import CurrentAnalysisResolver
from services.document_service import DocumentConfig, DocumentService, UploadRefusedError
from services.sample_document_service import SampleDocumentService, SampleUnavailableError
from services.tag_service import TagService


class _NoConversion:
    """A converter that fails the test when the sample triggers a conversion."""

    async def convert(self, *args, **kwargs):  # pragma: no cover - must not run
        raise AssertionError("Opening the sample must not convert anything")


class _BrokenAnalysis(BundledSampleDocument):
    def load_docling_document(self) -> dict:
        return {"not": "a docling document"}


@pytest.fixture
async def wired(tmp_path, monkeypatch):
    """The services of the sample over a fresh database and upload directory,
    with limits a visitor's own 23-page upload would not pass."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "sample.db"))
    await database.init_db()
    documents_repo = SqliteDocumentRepository()
    analyses_repo = SqliteAnalysisRepository()
    state_repo = SqliteDocumentAnalysisRepository()
    documents = DocumentService(
        document_repo=documents_repo,
        analysis_repo=analyses_repo,
        config=DocumentConfig(max_file_size_mb=1, max_page_count=5),
        link_repo=SqliteDocumentStoreLinkRepository(),
        store_repo=SqliteStoreRepository(),
        pdf_inspector=PdfiumInspector(),
        file_store=LocalDocumentFileStore(upload_dir=str(tmp_path / "uploads")),
    )
    analyses = AnalysisService(
        converter=_NoConversion(),
        analysis_repo=analyses_repo,
        document_repo=documents_repo,
        docling_importer=DoclingDocumentImporter(),
    )
    current = CurrentAnalysisResolver(state_repo=state_repo, analysis_repo=analyses_repo)

    def build(source=None) -> SampleDocumentService:
        return SampleDocumentService(
            source=source or BundledSampleDocument(),
            documents=documents,
            analyses=analyses,
            current_analysis=current,
        )

    return {
        "build": build,
        "documents": documents,
        "analyses": analyses_repo,
        "uploads": tmp_path / "uploads",
    }


# --- The shipped files -------------------------------------------------------


def test_the_manifest_describes_the_shipped_files():
    source = BundledSampleDocument()
    description = source.describe()
    document = source.load_docling_document()

    assert description.filename.endswith(".pdf")
    assert description.title
    assert description.page_count == len(document["pages"])
    assert description.table_count == len(document["tables"])
    assert description.picture_count == len(document["pictures"])
    with source.open_pdf() as pdf:
        assert pdf.read(4) == b"%PDF"
    # RIFF....WEBP
    thumbnail = source.read_thumbnail()
    assert thumbnail[:4] == b"RIFF"
    assert thumbnail[8:12] == b"WEBP"


def test_the_shipped_analysis_carries_no_page_image():
    """Page images would multiply the size of every install for nothing: the
    viewer rasterizes the PDF itself."""
    document = BundledSampleDocument().load_docling_document()
    assert all(not page.get("image") for page in document["pages"].values())
    assert (SAMPLE_DIRECTORY / "analysis.json.gz").stat().st_size < 1_000_000


# --- The service -------------------------------------------------------------


async def test_opening_creates_the_document_and_its_analysis_without_converting(wired):
    service = wired["build"]()

    opened = await service.open()

    assert opened.created is True
    document = opened.document
    assert document.is_sample is True
    assert document.filename == "tetra-leech-lattice-2.7-bits.pdf"
    assert document.content_type == "application/pdf"
    assert len(list(wired["uploads"].iterdir())) == 1

    job = await wired["analyses"].find_by_id(opened.analysis_id)
    assert job.status.value == "COMPLETED"
    assert job.document_id == document.id
    assert job.document_json is not None
    assert "Leech" in job.content_markdown
    assert len(json.loads(job.pages_json)) == 23
    stored = await wired["documents"].find_by_id(document.id)
    assert stored.page_count == 23
    assert stored.is_sample is True


async def test_opening_twice_returns_the_same_document(wired):
    service = wired["build"]()

    first = await service.open()
    second = await service.open()

    assert second.created is False
    assert second.document.id == first.document.id
    assert second.analysis_id == first.analysis_id
    assert len(await wired["documents"].find_all()) == 1


async def test_two_visitors_opening_at_once_create_one_document(wired):
    service = wired["build"]()

    first, second = await asyncio.gather(service.open(), service.open())

    assert first.document.id == second.document.id
    assert sorted([first.created, second.created]) == [False, True]
    assert len(await wired["documents"].find_all()) == 1


async def test_the_limits_on_uploads_do_not_apply_to_the_sample(wired):
    """The fixture allows 5 pages and 1 MB; the same PDF sent as an upload is
    refused, the sample is not."""
    with BundledSampleDocument().open_pdf() as pdf, pytest.raises(UploadRefusedError):
        await wired["documents"].upload("mine.pdf", "application/pdf", io.BytesIO(pdf.read()))

    opened = await wired["build"]().open()

    assert opened.document.page_count == 23


async def test_the_offer_names_the_document_once_it_exists(wired):
    service = wired["build"]()

    before = await service.describe()
    opened = await service.open()
    after = await service.describe()

    assert before.document_id is None
    assert before.description.page_count == 23
    assert after.document_id == opened.document.id


async def test_a_deleted_sample_is_created_again(wired):
    service = wired["build"]()
    first = await service.open()
    await wired["documents"].delete(first.document.id)

    second = await service.open()

    assert second.created is True
    assert second.document.id != first.document.id
    assert (await service.describe()).document_id == second.document.id


async def test_a_sample_that_lost_its_analysis_gets_it_back(wired):
    service = wired["build"]()
    first = await service.open()
    await wired["analyses"].delete_by_document(first.document.id)

    second = await service.open()

    assert second.created is False
    assert second.document.id == first.document.id
    assert second.analysis_id != first.analysis_id
    assert (await wired["analyses"].find_by_id(second.analysis_id)).status.value == "COMPLETED"


async def test_a_broken_analysis_leaves_no_document_behind(wired):
    service = wired["build"](_BrokenAnalysis())

    with pytest.raises(SampleUnavailableError):
        await service.open()

    assert await wired["documents"].find_all() == []
    assert list(wired["uploads"].iterdir()) == []


async def test_an_upload_is_not_a_sample(wired):
    document = await wired["documents"].upload(
        "mine.pdf", "application/pdf", io.BytesIO(b"%PDF-1.4\n%%EOF\n")
    )

    assert document.is_sample is False
    assert await wired["documents"].find_sample() is None


# --- The routes --------------------------------------------------------------


@pytest.fixture
def client(wired):
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    app.include_router(documents_router)
    state = AppState(
        sample_document_service=wired["build"](),
        document_service=wired["documents"],
        tag_service=TagService(
            tag_repo=SqliteTagRepository(), document_repo=SqliteDocumentRepository()
        ),
    )
    app.dependency_overrides[get_app_state] = lambda: state
    with TestClient(app) as test_client:
        yield test_client


def test_get_describes_the_sample(client):
    response = client.get("/api/sample-document")

    assert response.status_code == 200
    assert response.json() == {
        "filename": "tetra-leech-lattice-2.7-bits.pdf",
        "title": "Tetra: Serving Leech-Lattice Quantized LLMs at 2.7 Bits per Parameter",
        "pageCount": 23,
        "tableCount": 14,
        "pictureCount": 10,
        "documentId": None,
    }


def test_post_creates_then_returns_the_sample(client):
    created = client.post("/api/sample-document")
    again = client.post("/api/sample-document")

    assert created.status_code == 201
    assert again.status_code == 200
    assert again.json() == created.json()
    assert set(created.json()) == {"documentId", "analysisId"}
    assert client.get("/api/sample-document").json()["documentId"] == created.json()["documentId"]


def test_the_document_list_marks_the_sample(client):
    document_id = client.post("/api/sample-document").json()["documentId"]

    listed = client.get("/api/documents").json()

    assert [(d["id"], d["isSample"]) for d in listed] == [(document_id, True)]


def test_the_thumbnail_is_a_cacheable_webp(client):
    response = client.get("/api/sample-document/thumbnail")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert "max-age" in response.headers["cache-control"]
    assert response.content[8:12] == b"WEBP"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/sample-document"),
        ("get", "/api/sample-document/thumbnail"),
        ("post", "/api/sample-document"),
    ],
)
def test_switched_off_the_sample_has_no_route(wired, method, path):
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    state = AppState(sample_document_service=wired["build"](), sample_document_enabled=False)
    app.dependency_overrides[get_app_state] = lambda: state
    with TestClient(app) as test_client:
        response = getattr(test_client, method)(path)

    assert response.status_code == 404
    assert response.json() == {"detail": "Sample document is disabled"}
