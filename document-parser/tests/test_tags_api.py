"""The tag routes (#485), and the tags of the documents list."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.documents import router as documents_router
from api.errors import install_error_handlers
from api.state import AppState, get_app_state
from api.tags import router
from domain.models import Document
from persistence import database
from persistence.document_repo import SqliteDocumentRepository
from persistence.tag_repo import SqliteTagRepository
from services.document_service import DocumentConfig, DocumentService
from services.tag_service import TagService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "tags-api.db"))
    documents = SqliteDocumentRepository()

    async def seed() -> None:
        await database.init_db()
        for doc_id in ("a", "b"):
            await documents.insert(
                Document(id=doc_id, filename=f"{doc_id}.pdf", storage_path=f"/tmp/{doc_id}.pdf")
            )

    asyncio.run(seed())
    app = FastAPI()
    install_error_handlers(app)
    # As in main.py: the tags router before the documents one.
    app.include_router(router)
    app.include_router(documents_router)
    state = AppState(
        tag_service=TagService(tag_repo=SqliteTagRepository(), document_repo=documents),
        document_service=DocumentService(
            documents,
            MagicMock(),
            DocumentConfig(),
            link_repo=MagicMock(),
            store_repo=MagicMock(),
            pdf_inspector=MagicMock(),
            file_store=MagicMock(),
        ),
    )
    app.dependency_overrides[get_app_state] = lambda: state
    with TestClient(app) as test_client:
        yield test_client


def _tag(client: TestClient, document_ids: list[str], tag: str, path: str = ""):
    return client.post(f"/api/documents/tags{path}", json={"documentIds": document_ids, "tag": tag})


def test_tags_are_put_on_listed_and_taken_off(client):
    assert _tag(client, ["a", "b"], "Contrats").status_code == 204
    assert _tag(client, ["a", "b"], "contrâts").status_code == 204
    assert _tag(client, ["a"], "Annexes").status_code == 204

    assert client.get("/api/tags").json() == [
        {"key": "annexes", "label": "Annexes", "count": 1},
        {"key": "contrats", "label": "Contrats", "count": 2},
    ]

    assert _tag(client, ["a", "b"], "CONTRATS", "/remove").status_code == 204
    assert _tag(client, ["a", "b"], "CONTRATS", "/remove").status_code == 204
    assert client.get("/api/tags").json() == [{"key": "annexes", "label": "Annexes", "count": 1}]


def test_the_documents_list_carries_the_labels_of_each_document(client):
    _tag(client, ["a"], "Contrats")
    _tag(client, ["a"], "Annexes")

    listed = {doc["id"]: doc["tags"] for doc in client.get("/api/documents").json()}

    assert listed == {"a": ["Annexes", "Contrats"], "b": []}


@pytest.mark.parametrize("path", ["", "/remove"])
@pytest.mark.parametrize(
    "body",
    [
        {"documentIds": ["a", "ghost"], "tag": "Contrats"},
        {"documentIds": ["a"], "tag": "   "},
        {"documentIds": ["a"], "tag": "x" * 41},
        {"documentIds": [], "tag": "Contrats"},
        {"documentIds": ["a"]},
    ],
    ids=["unknown document", "empty tag", "tag too long", "no document", "no tag"],
)
def test_what_cannot_be_tagged_is_refused_and_nothing_is_written(client, path: str, body: dict):
    response = client.post(f"/api/documents/tags{path}", json=body)

    assert response.status_code == 422
    assert client.get("/api/tags").json() == []


def test_the_refusal_names_the_unknown_document(client):
    response = _tag(client, ["ghost"], "Contrats")

    assert response.json() == {"detail": "Unknown document: ghost"}
