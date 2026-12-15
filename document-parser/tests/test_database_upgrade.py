"""Booting on a database created by 0.7.3 (#391) or by 0.7.4."""

from __future__ import annotations

import sqlite3

import pytest

from domain.exceptions import AnalysisNotSelectableError
from domain.models import (
    AnalysisJob,
    AnalysisOutput,
    Document,
    DocumentVersion,
    DocumentVersionKind,
)
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_version_repo import SqliteDocumentVersionRepository
from tests.analysis_state_helpers import set_selection

# The three 0.7.3 tables the upgrade reads or changes, copied from the 0.7.3
# schema. `init_db()` creates every other table, as it would on that install.
_SCHEMA_0_7_3 = """
CREATE TABLE documents (
    id                  TEXT PRIMARY KEY,
    filename            TEXT NOT NULL,
    content_type        TEXT,
    file_size           INTEGER,
    page_count          INTEGER,
    storage_path        TEXT NOT NULL,
    lifecycle_state     TEXT NOT NULL DEFAULT 'Uploaded'
                        CHECK (lifecycle_state IN
                            ('Uploaded','Parsed','Chunked','Ingested','Stale','Failed')),
    lifecycle_state_at  TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE analysis_jobs (
    id                TEXT PRIMARY KEY,
    document_id       TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    status            TEXT NOT NULL DEFAULT 'PENDING'
                      CHECK (status IN ('PENDING','RUNNING','COMPLETED','FAILED')),
    content_markdown  TEXT,
    content_html      TEXT,
    pages_json        TEXT,
    document_json     TEXT,
    chunks_json       TEXT,
    progress_current  INTEGER,
    progress_total    INTEGER,
    error_message     TEXT,
    started_at        TEXT,
    completed_at      TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE document_versions (
    id              TEXT PRIMARY KEY,
    document_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL
                    CHECK (kind IN ('analysis','chunks')),
    analysis_id     TEXT,
    chunks_snapshot TEXT,
    summary         TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL
);
"""

_ROWS_0_7_3 = """
INSERT INTO documents (id, filename, storage_path) VALUES
    ('doc-json', 'a.pdf', '/tmp/a.pdf'),
    ('doc-batched', 'b.pdf', '/tmp/b.pdf'),
    ('doc-failed', 'c.pdf', '/tmp/c.pdf'),
    ('doc-new', 'd.pdf', '/tmp/d.pdf');
INSERT INTO analysis_jobs (id, document_id, status, document_json, completed_at) VALUES
    ('json-old', 'doc-json', 'COMPLETED', '{}', '2026-10-01T10:00:00'),
    ('json-new', 'doc-json', 'COMPLETED', '{}', '2026-10-02T10:00:00'),
    ('json-failed', 'doc-json', 'FAILED', NULL, '2026-10-03T10:00:00'),
    ('batched-with-json', 'doc-batched', 'COMPLETED', '{}', '2026-10-01T10:00:00'),
    ('batched-without-json', 'doc-batched', 'COMPLETED', NULL, '2026-10-02T10:00:00'),
    ('only-failed', 'doc-failed', 'FAILED', NULL, '2026-10-01T10:00:00');
INSERT INTO document_versions (id, document_id, kind, analysis_id, summary, created_at) VALUES
    ('v-old', 'doc-json', 'analysis', 'json-new', 'Analysis', '2026-10-02T10:00:00');
"""


@pytest.fixture
def db_path(tmp_path, monkeypatch) -> str:
    path = str(tmp_path / "studio-0.7.3.db")
    with sqlite3.connect(path) as db:
        db.executescript(_SCHEMA_0_7_3)
        db.executescript(_ROWS_0_7_3)
    monkeypatch.setattr(database, "DB_PATH", path)
    return path


def _columns(path: str, table: str) -> list[str]:
    with sqlite3.connect(path) as db:
        return [row[1] for row in db.execute(f"PRAGMA table_info({table})")]


def _current(path: str) -> dict[str, str | None]:
    with sqlite3.connect(path) as db:
        return dict(
            db.execute("SELECT document_id, current_analysis_id FROM document_analysis_state")
        )


@pytest.mark.asyncio
async def test_upgrade_adds_the_document_version_columns_and_keeps_old_rows(db_path):
    await database.init_db()

    columns = _columns(db_path, "document_versions")
    assert "chunks_source_analysis_id" in columns
    assert "chunks_source_result_hash" in columns
    versions = SqliteDocumentVersionRepository()
    old = await versions.find_by_id("v-old")
    assert old is not None
    assert old.chunks_source_analysis_id is None
    await versions.insert(
        DocumentVersion(
            id="v-new",
            document_id="doc-json",
            kind=DocumentVersionKind.CHUNKS,
            analysis_id="json-new",
            chunks_source_analysis_id="json-new",
            chunks_source_result_hash="a" * 64,
            chunks_snapshot="[]",
            summary="Chunks generated",
        )
    )
    assert (await versions.find_by_id("v-new")).chunks_source_result_hash == "a" * 64


@pytest.mark.asyncio
async def test_upgrade_adds_the_confidence_column_and_old_analyses_have_no_scores(db_path):
    assert "confidence_json" not in _columns(db_path, "analysis_jobs")

    await database.init_db()

    assert "confidence_json" in _columns(db_path, "analysis_jobs")
    analyses = SqliteAnalysisRepository()
    jobs = await analyses.find_all()
    assert jobs
    assert all(job.confidence_json is None for job in jobs)

    # A new conversion on the upgraded database keeps its scores.
    job = AnalysisJob(document_id=jobs[0].document_id)
    await analyses.insert(job)
    job.mark_running()
    job.mark_completed(
        AnalysisOutput(markdown="", html="", pages_json="[]", confidence_json='{"mean": 0.9}')
    )
    await analyses.update_status(job)
    assert (await analyses.find_by_id(job.id)).confidence_json == '{"mean": 0.9}'


@pytest.mark.asyncio
async def test_upgrade_adds_the_sample_marker_and_no_old_document_is_a_sample(db_path):
    await database.init_db()

    assert "is_sample" in _columns(db_path, "documents")
    documents = SqliteDocumentRepository()
    assert [doc.is_sample for doc in await documents.find_all()] == [False] * 4
    assert await documents.find_sample() is None
    await documents.insert(
        Document(id="doc-sample", filename="s.pdf", storage_path="/tmp/s.pdf", is_sample=True)
    )
    assert (await documents.find_sample()).id == "doc-sample"


@pytest.mark.asyncio
async def test_upgrade_selects_the_latest_completed_analysis_with_a_docling_document(db_path):
    await database.init_db()

    assert _current(db_path) == {
        "doc-json": "json-new",
        # The newer batched run kept no Docling document; 0.7.3 chunked the older one.
        "doc-batched": "batched-with-json",
    }
    state = await SqliteDocumentAnalysisRepository().find_state("doc-json")
    assert state is not None
    assert state.current_analysis_id == "json-new"


@pytest.mark.asyncio
async def test_upgrade_falls_back_to_a_completed_analysis_without_docling_document(db_path):
    with sqlite3.connect(db_path) as db:
        db.execute("DELETE FROM analysis_jobs WHERE id = 'batched-with-json'")

    await database.init_db()

    assert _current(db_path)["doc-batched"] == "batched-without-json"


@pytest.mark.asyncio
async def test_upgrade_is_idempotent_and_keeps_user_choices(db_path):
    await database.init_db()
    await set_selection("doc-json", None)

    await database.init_db()

    assert _current(db_path) == {"doc-json": None, "doc-batched": "batched-with-json"}
    assert _columns(db_path, "document_versions").count("chunks_source_analysis_id") == 1


def _documents(path: str) -> list[tuple]:
    with sqlite3.connect(path) as db:
        return db.execute("SELECT * FROM documents ORDER BY id").fetchall()


@pytest.mark.asyncio
async def test_upgrade_adds_the_tags_table_and_leaves_the_documents_untagged(db_path):
    await database.init_db()
    documents = _documents(db_path)
    assert _columns(db_path, "document_tags") == ["document_id", "tag_key", "label", "created_at"]
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM document_tags").fetchone() == (0,)
        db.execute(
            "INSERT INTO document_tags VALUES ('doc-json', 'contrats', 'Contrats', '2026-12-14')"
        )

    # A second boot keeps the tags put on since, and touches no document.
    await database.init_db()

    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT document_id, label FROM document_tags").fetchall() == [
            ("doc-json", "Contrats")
        ]
    assert _documents(db_path) == documents


@pytest.mark.asyncio
async def test_upgrade_adds_the_cards_table_empty_and_touches_no_document(db_path):
    """Cards (#486) are built later, in the background: the upgrade writes none."""
    await database.init_db()
    documents = _documents(db_path)
    assert _columns(db_path, "document_cards") == [
        "analysis_id",
        "document_id",
        "applied_sequence",
        "builder_version",
        "title",
        "passage",
        "page_count",
        "section_count",
        "est_tokens",
        "unreadable_sections",
        "built_at",
    ]
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM document_cards").fetchone() == (0,)

    await database.init_db()

    assert _documents(db_path) == documents


@pytest.mark.asyncio
async def test_upgrade_adds_the_chat_tables_and_leaves_what_was_there(db_path):
    await database.init_db()
    documents = _documents(db_path)
    assert _columns(db_path, "chat_conversations") == [
        "id",
        "title",
        "perimeter_json",
        "labels_json",
        "created_at",
        "updated_at",
    ]
    assert _columns(db_path, "chat_turns")[:6] == [
        "id",
        "conversation_id",
        "position",
        "status",
        "level",
        "question",
    ]
    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT INTO chat_conversations VALUES ('c1', 'Upkeep', '{}', '{}', '2026', '2026')"
        )
        db.execute(
            "INSERT INTO chat_turns (id, conversation_id, position, status, level, question, "
            "perimeter_json, created_at) VALUES ('t1', 'c1', 1, 'completed', 'find', 'Why?', "
            "'{}', '2026')"
        )

    # A second boot keeps the conversations held since, and touches no document.
    await database.init_db()

    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT id, title FROM chat_conversations").fetchall() == [
            ("c1", "Upkeep")
        ]
        assert db.execute("SELECT id, status, answer, contract FROM chat_turns").fetchall() == [
            ("t1", "completed", "", 1)
        ]
    assert _documents(db_path) == documents


@pytest.mark.asyncio
async def test_fresh_database_needs_no_upgrade(tmp_path, monkeypatch):
    path = str(tmp_path / "fresh.db")
    monkeypatch.setattr(database, "DB_PATH", path)

    await database.init_db()
    await database.init_db()

    assert _current(path) == {}
    assert "current_analysis_id" in _columns(path, "document_analysis_state")
    assert "active_analysis_id" not in _columns(path, "document_analysis_state")


# The analysis state of 0.7.4, copied from its schema: the current analysis was
# then named `active_analysis_id`, in the column and in both triggers.
_STATE_0_7_4 = """
CREATE TABLE document_analysis_state (
    document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    active_analysis_id TEXT REFERENCES analysis_jobs(id) ON DELETE SET NULL,
    chunks_source_analysis_id TEXT,
    chunks_source_result_hash TEXT,
    CHECK ((chunks_source_analysis_id IS NULL) = (chunks_source_result_hash IS NULL))
);
CREATE TRIGGER document_analysis_state_validate_insert
BEFORE INSERT ON document_analysis_state
WHEN NEW.active_analysis_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM analysis_jobs
    WHERE id = NEW.active_analysis_id AND document_id = NEW.document_id
)
BEGIN
    SELECT RAISE(ABORT, 'Active analysis must belong to the document');
END;
CREATE TRIGGER document_analysis_state_validate_update
BEFORE UPDATE OF active_analysis_id ON document_analysis_state
WHEN NEW.active_analysis_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM analysis_jobs
    WHERE id = NEW.active_analysis_id AND document_id = NEW.document_id
)
BEGIN
    SELECT RAISE(ABORT, 'Active analysis must belong to the document');
END;
INSERT INTO document_analysis_state
    (document_id, active_analysis_id, chunks_source_analysis_id, chunks_source_result_hash)
VALUES
    ('doc-json', 'json-old', 'json-old', '{hash}'),
    ('doc-batched', NULL, NULL, NULL);
""".replace("{hash}", "a" * 64)


@pytest.fixture
def db_0_7_4(db_path) -> str:
    """A 0.7.4 database: the 0.7.3 tables and the analysis state with its old
    column. `doc-json` keeps an older analysis than the backfill would pick,
    `doc-batched` a cleared selection: both are choices the upgrade keeps."""
    with sqlite3.connect(db_path) as db:
        db.executescript(_STATE_0_7_4)
    return db_path


def _state_triggers(path: str) -> dict[str, str]:
    with sqlite3.connect(path) as db:
        return dict(
            db.execute(
                "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' "
                "AND tbl_name = 'document_analysis_state'"
            )
        )


@pytest.mark.asyncio
async def test_upgrade_from_0_7_4_renames_the_column_and_keeps_the_selections(db_0_7_4):
    await database.init_db()

    columns = _columns(db_0_7_4, "document_analysis_state")
    assert "current_analysis_id" in columns
    assert "active_analysis_id" not in columns
    assert _current(db_0_7_4) == {"doc-json": "json-old", "doc-batched": None}
    states = SqliteDocumentAnalysisRepository()
    state = await states.find_state("doc-json")
    assert state.current_analysis_id == "json-old"
    assert state.chunk_source.result_hash == "a" * 64
    assert (await states.find_state("doc-batched")).current_analysis_id is None


@pytest.mark.asyncio
async def test_upgrade_from_0_7_4_keeps_the_rules_of_the_column(db_0_7_4, tmp_path, monkeypatch):
    await database.init_db()

    # The triggers name the new column, exactly as on a new database.
    upgraded_triggers = _state_triggers(db_0_7_4)
    fresh = str(tmp_path / "fresh.db")
    monkeypatch.setattr(database, "DB_PATH", fresh)
    await database.init_db()
    assert upgraded_triggers == _state_triggers(fresh)
    assert all("active" not in sql.lower() for sql in upgraded_triggers.values())
    monkeypatch.setattr(database, "DB_PATH", db_0_7_4)

    analyses = SqliteAnalysisRepository()
    await analyses.select_as_current("doc-batched", "batched-without-json")
    assert _current(db_0_7_4)["doc-batched"] == "batched-without-json"
    with pytest.raises(AnalysisNotSelectableError):
        await analyses.select_as_current("doc-batched", "json-new")

    # The foreign key still clears the column when its analysis goes.
    with sqlite3.connect(db_0_7_4) as db:
        keys = {
            (row[2], row[3], row[6])
            for row in db.execute("PRAGMA foreign_key_list(document_analysis_state)")
        }
    assert ("analysis_jobs", "current_analysis_id", "SET NULL") in keys


@pytest.mark.asyncio
async def test_upgrade_from_0_7_4_twice_is_harmless(db_0_7_4):
    await database.init_db()
    triggers = _state_triggers(db_0_7_4)

    await database.init_db()

    assert _columns(db_0_7_4, "document_analysis_state").count("current_analysis_id") == 1
    assert _current(db_0_7_4) == {"doc-json": "json-old", "doc-batched": None}
    assert _state_triggers(db_0_7_4) == triggers
