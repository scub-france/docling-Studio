"""Tags on documents (#485): the service and its SQLite adapter, on a real database."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from domain.models import Document
from domain.tags import Tag, TagCount, TagError
from persistence import database
from persistence.document_repo import SqliteDocumentRepository
from persistence.tag_repo import SqliteTagRepository
from services.document_service import DocumentConfig, DocumentService
from services.tag_service import TagService, UnknownDocumentError

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@pytest.fixture
async def service(tmp_path, monkeypatch) -> TagService:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "tags.db"))
    await database.init_db()
    documents = SqliteDocumentRepository()
    for minutes, doc_id in enumerate(("a", "b", "c")):
        await documents.insert(
            Document(
                id=doc_id,
                filename=f"{doc_id}.pdf",
                storage_path=f"/tmp/{doc_id}.pdf",
                created_at=T0 + timedelta(minutes=minutes),
            )
        )
    return TagService(tag_repo=SqliteTagRepository(), document_repo=documents)


def _rows() -> list[tuple]:
    with sqlite3.connect(database.DB_PATH) as db:
        return db.execute(
            "SELECT document_id, tag_key, label, created_at FROM document_tags ORDER BY 1, 2"
        ).fetchall()


def _document_columns() -> list[tuple]:
    with sqlite3.connect(database.DB_PATH) as db:
        return db.execute(
            "SELECT id, lifecycle_state, lifecycle_state_at, updated_at FROM documents ORDER BY id"
        ).fetchall()


async def test_a_tag_is_put_on_several_documents_at_once(service: TagService):
    await service.tag_documents(["a", "b"], "Contrats")

    assert await service.list_labels(["a", "b", "c"]) == {"a": ("Contrats",), "b": ("Contrats",)}
    assert await service.list_tags() == [TagCount(tag=Tag("contrats", "Contrats"), count=2)]


async def test_tagging_again_changes_nothing(service: TagService):
    await service.tag_documents(["a", "b"], "Contrats")
    before = _rows()

    await service.tag_documents(["a", "b", "b"], "Contrats")

    assert _rows() == before


async def test_tagging_reaches_the_documents_that_did_not_carry_the_tag(service: TagService):
    await service.tag_documents(["a"], "Contrats")

    await service.tag_documents(["a", "c"], "Contrats")

    assert [row[0] for row in _rows()] == ["a", "c"]


async def test_untagging_several_documents_at_once_and_again_changes_nothing(service: TagService):
    await service.tag_documents(["a", "b", "c"], "Contrats")

    await service.untag_documents(["a", "b"], "Contrats")
    after_first = _rows()
    await service.untag_documents(["a", "b"], "Contrats")

    assert [row[0] for row in after_first] == ["c"]
    assert _rows() == after_first


async def test_untagging_a_document_that_does_not_carry_the_tag_is_not_an_error(
    service: TagService,
):
    await service.untag_documents(["a"], "Jamais posé")

    assert _rows() == []


async def test_three_writings_are_one_tag_shown_under_the_first_label_typed(service: TagService):
    await service.tag_documents(["a"], "Contrats")
    await service.tag_documents(["b"], "contrats")
    await service.tag_documents(["c"], "Contrâts")

    assert await service.list_tags() == [TagCount(tag=Tag("contrats", "Contrats"), count=3)]
    assert set((await service.list_labels(["a", "b", "c"])).values()) == {("Contrats",)}


async def test_a_tag_is_taken_off_under_any_of_its_writings(service: TagService):
    await service.tag_documents(["a"], "Contrats")

    await service.untag_documents(["a"], "CONTRÂTS")

    assert _rows() == []


async def test_two_first_uses_at_the_same_time_agree_on_one_label(service: TagService):
    await asyncio.gather(
        service.tag_documents(["a"], "Contrats"),
        service.tag_documents(["b"], "contrats"),
        service.tag_documents(["c"], "CONTRATS"),
    )

    assert len({row[2] for row in _rows()}) == 1


async def test_a_tag_taken_off_its_last_document_is_no_longer_listed(service: TagService):
    await service.tag_documents(["a", "b"], "Contrats")
    await service.tag_documents(["a"], "Annexes")

    await service.untag_documents(["a"], "Contrats")
    still_carried = await service.list_tags()
    await service.untag_documents(["b"], "Contrats")

    assert still_carried == [
        TagCount(tag=Tag("annexes", "Annexes"), count=1),
        TagCount(tag=Tag("contrats", "Contrats"), count=1),
    ]
    assert await service.list_tags() == [TagCount(tag=Tag("annexes", "Annexes"), count=1)]


async def test_a_tag_that_comes_back_takes_the_label_then_typed(service: TagService):
    await service.tag_documents(["a"], "Contrats")
    await service.untag_documents(["a"], "Contrats")

    await service.tag_documents(["a"], "contrats")

    assert await service.list_labels(["a"]) == {"a": ("contrats",)}


async def test_deleting_a_document_deletes_its_tag_rows(service: TagService):
    await service.tag_documents(["a", "b"], "Contrats")
    await service.tag_documents(["a"], "Annexes")
    documents = DocumentService(
        SqliteDocumentRepository(),
        MagicMock(delete_by_document=AsyncMock()),
        DocumentConfig(),
        link_repo=MagicMock(),
        store_repo=MagicMock(),
        pdf_inspector=MagicMock(),
        file_store=MagicMock(),
    )

    assert await documents.delete("a") is True

    assert [(row[0], row[1]) for row in _rows()] == [("b", "contrats")]
    assert await service.list_tags() == [TagCount(tag=Tag("contrats", "Contrats"), count=1)]


async def test_tagging_changes_neither_the_lifecycle_state_nor_updated_at(service: TagService):
    with sqlite3.connect(database.DB_PATH) as db:
        # Dated in the past: a touch of the row would show.
        db.execute("UPDATE documents SET updated_at = '2026-01-01 00:00:00'")
    before = _document_columns()

    await service.tag_documents(["a", "b"], "Contrats")
    await service.untag_documents(["a"], "Contrats")

    assert _document_columns() == before
    assert {row[3] for row in before} == {"2026-01-01 00:00:00"}


async def test_the_labels_of_a_document_come_in_the_order_of_their_keys(service: TagService):
    for label in ("Zèbre", "annexes", "Écrit"):
        await service.tag_documents(["a"], label)

    assert await service.list_labels(["a"]) == {"a": ("annexes", "Écrit", "Zèbre")}


async def test_the_documents_of_a_tag_are_those_that_carry_it_under_any_writing(
    service: TagService,
):
    await service.tag_documents(["c", "a"], "Contrats")
    await service.tag_documents(["b"], "Factures")
    tags = SqliteTagRepository()

    assert await tags.list_document_ids("contrats") == ["a", "c"]
    assert await tags.list_document_ids("factures") == ["b"]
    assert await tags.list_document_ids("nulle-part") == []


async def test_no_document_listed_reads_no_label(service: TagService):
    assert await service.list_labels([]) == {}


@pytest.mark.parametrize("act", ["tag_documents", "untag_documents"])
async def test_an_unknown_document_refuses_the_whole_request(service: TagService, act: str):
    await service.tag_documents(["a", "b"], "Contrats")
    before = _rows()

    with pytest.raises(UnknownDocumentError, match="ghost"):
        await getattr(service, act)(["a", "ghost"], "Contrats")

    assert _rows() == before
    assert UnknownDocumentError.http_status == 422


@pytest.mark.parametrize("act", ["tag_documents", "untag_documents"])
@pytest.mark.parametrize("text", ["   ", "x" * 41])
async def test_a_text_that_is_not_a_tag_is_refused(service: TagService, act: str, text: str):
    with pytest.raises(TagError):
        await getattr(service, act)(["a"], text)

    assert _rows() == []
