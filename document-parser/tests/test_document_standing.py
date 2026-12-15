"""What documents are now, for the citations made of them (#493): read from
the library in a few queries, without loading a document."""

from __future__ import annotations

import sqlite3

import pytest

from domain.analysis_editing import EditCommand
from domain.proof import DocumentStanding
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.document_standing import DocumentStandingService
from tests.chat_library import (
    BLANK,
    BLANK_ANALYSIS,
    MANUAL,
    MANUAL_ANALYSIS,
    add_analysis,
    build_current_analysis,
    build_edits,
    read_manual,
    seed_library,
)


@pytest.fixture
async def standings(tmp_path, monkeypatch) -> DocumentStandingService:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "standing.db"))
    await seed_library()
    return DocumentStandingService(
        current_analysis=build_current_analysis(), edits=SqliteAnalysisEditRepository()
    )


async def _edit(text: str, after: int) -> None:
    command = EditCommand(
        "replaceText", {"elementId": f"{MANUAL_ANALYSIS}:#/texts/1", "text": text}
    )
    await build_edits().save(MANUAL, [command], after)


async def test_a_document_stands_on_its_current_analysis_and_its_last_saved_edit(standings):
    assert await standings.read_standings([MANUAL, BLANK]) == {
        MANUAL: DocumentStanding(MANUAL_ANALYSIS, 0),
        BLANK: DocumentStanding(BLANK_ANALYSIS, 0),
    }

    await _edit("First.", 0)
    await _edit("Second.", 1)

    assert await standings.read_standings([BLANK, MANUAL, MANUAL]) == {
        MANUAL: DocumentStanding(MANUAL_ANALYSIS, 2),
        BLANK: DocumentStanding(BLANK_ANALYSIS, 0),
    }


async def test_an_analysis_that_becomes_current_starts_from_no_edit(standings):
    await _edit("First.", 0)

    await add_analysis(MANUAL, "analysis-manual-again", "manual.pdf", read_manual())

    assert await standings.read_standings([MANUAL]) == {
        MANUAL: DocumentStanding("analysis-manual-again", 0)
    }


async def test_a_document_that_is_gone_or_was_never_there_has_no_standing(standings):
    await SqliteAnalysisRepository().delete_by_document(MANUAL)
    await SqliteDocumentRepository().delete(MANUAL)

    assert await standings.read_standings([MANUAL, "no-such-document"]) == {}
    assert await standings.read_standings([]) == {}


async def test_a_document_whose_analyses_are_all_gone_has_no_standing(standings):
    await SqliteAnalysisRepository().delete_by_document(MANUAL)

    assert await standings.read_standings([MANUAL]) == {}


async def test_the_standing_of_many_documents_costs_the_queries_of_one(standings, monkeypatch):
    for number in range(12):
        await add_document_copy(number)
    asked = [MANUAL, BLANK, *(f"doc-copy-{number}" for number in range(12))]
    statements: list[str] = []
    connect = database.get_connection

    def counting():
        connection = connect()
        enter = connection.__aenter__

        async def traced():
            db = await enter()
            await db.set_trace_callback(statements.append)
            return db

        connection.__aenter__ = traced
        return connection

    for module in ("persistence.analysis_edit_repo", "persistence.analysis_repo"):
        monkeypatch.setattr(f"{module}.get_connection", counting, raising=True)

    found = await standings.read_standings(asked)

    assert len(found) == 14
    selects = [text for text in statements if text.lstrip().upper().startswith("SELECT")]
    assert not any("document_json" in text for text in selects)
    assert len(selects) <= 4


async def add_document_copy(number: int) -> None:
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute(
            "INSERT INTO documents (id, filename, storage_path, page_count, created_at) "
            "SELECT ?, filename, storage_path, page_count, created_at FROM documents WHERE id = ?",
            (f"doc-copy-{number}", MANUAL),
        )
    await add_analysis(f"doc-copy-{number}", f"analysis-copy-{number}", "manual.pdf", read_manual())
