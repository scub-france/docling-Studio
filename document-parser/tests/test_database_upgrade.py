"""Booting on a database created by 0.7.3 (#391) or by 0.7.4."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from domain.authorization import AccessScope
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
from persistence.ask_thread_repo import SqliteAskThreadRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_version_repo import SqliteDocumentVersionRepository
from tests.analysis_state_helpers import set_selection

_DEFAULT_SCOPE = AccessScope.system_default()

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
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)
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
    old = await versions.find_by_id("v-old", scope=_DEFAULT_SCOPE)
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
        ),
        scope=_DEFAULT_SCOPE,
    )
    assert (await versions.find_by_id("v-new", scope=_DEFAULT_SCOPE)).chunks_source_result_hash == (
        "a" * 64
    )


@pytest.mark.asyncio
async def test_upgrade_adds_the_confidence_column_and_old_analyses_have_no_scores(db_path):
    assert "confidence_json" not in _columns(db_path, "analysis_jobs")

    await database.init_db()

    assert "confidence_json" in _columns(db_path, "analysis_jobs")
    analyses = SqliteAnalysisRepository()
    jobs = await analyses.find_all(scope=_DEFAULT_SCOPE)
    assert jobs
    assert all(job.confidence_json is None for job in jobs)

    # A new conversion on the upgraded database keeps its scores.
    job = AnalysisJob(document_id=jobs[0].document_id)
    await analyses.insert(job, scope=_DEFAULT_SCOPE)
    job.mark_running()
    job.mark_completed(
        AnalysisOutput(markdown="", html="", pages_json="[]", confidence_json='{"mean": 0.9}')
    )
    await analyses.update_status(job, scope=_DEFAULT_SCOPE)
    assert (await analyses.find_by_id(job.id, scope=_DEFAULT_SCOPE)).confidence_json == (
        '{"mean": 0.9}'
    )


@pytest.mark.asyncio
async def test_upgrade_adds_the_sample_marker_and_no_old_document_is_a_sample(db_path):
    await database.init_db()

    assert "is_sample" in _columns(db_path, "documents")
    documents = SqliteDocumentRepository()
    assert [doc.is_sample for doc in await documents.find_all(scope=_DEFAULT_SCOPE)] == [False] * 4
    assert await documents.find_sample(scope=_DEFAULT_SCOPE) is None
    await documents.insert(
        Document(id="doc-sample", filename="s.pdf", storage_path="/tmp/s.pdf", is_sample=True),
        scope=_DEFAULT_SCOPE,
    )
    assert (await documents.find_sample(scope=_DEFAULT_SCOPE)).id == "doc-sample"


@pytest.mark.asyncio
async def test_upgrade_selects_the_latest_completed_analysis_with_a_docling_document(db_path):
    await database.init_db()

    assert _current(db_path) == {
        "doc-json": "json-new",
        # The newer batched run kept no Docling document; 0.7.3 chunked the older one.
        "doc-batched": "batched-with-json",
    }
    state = await SqliteDocumentAnalysisRepository().find_state("doc-json", scope=_DEFAULT_SCOPE)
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


@pytest.mark.asyncio
async def test_fresh_database_needs_no_upgrade(tmp_path, monkeypatch):
    path = str(tmp_path / "fresh.db")
    monkeypatch.setattr(database, "DB_PATH", path)
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)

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
    state = await states.find_state("doc-json", scope=_DEFAULT_SCOPE)
    assert state.current_analysis_id == "json-old"
    assert state.chunk_source.result_hash == "a" * 64
    assert (
        await states.find_state("doc-batched", scope=_DEFAULT_SCOPE)
    ).current_analysis_id is None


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
    await analyses.select_as_current("doc-batched", "batched-without-json", scope=_DEFAULT_SCOPE)
    assert _current(db_0_7_4)["doc-batched"] == "batched-without-json"
    with pytest.raises(AnalysisNotSelectableError):
        await analyses.select_as_current("doc-batched", "json-new", scope=_DEFAULT_SCOPE)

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


@pytest.mark.asyncio
async def test_upgrade_externalizes_0_7_3_inline_blobs_and_clears_columns(db_path):
    doc_json = '{"schema_name": "DoclingDocument", "name": "a"}'
    with sqlite3.connect(db_path) as db:
        db.execute(
            "UPDATE analysis_jobs "
            "SET content_markdown = '# Title', content_html = '<h1>Title</h1>', "
            "pages_json = '[{\"page_number\":1}]', document_json = ?, chunks_json = '[]' "
            "WHERE id = 'json-new'",
            (doc_json,),
        )

    await database.init_db()
    await database.init_db()  # idempotent

    inline_cols = ", ".join(col for col, _ in database.INLINE_PAYLOAD_COLUMNS)
    with sqlite3.connect(db_path) as db:
        row = db.execute(
            f"SELECT {inline_cols}, has_document_json, result_hash "
            "FROM analysis_jobs WHERE id = 'json-new'"
        ).fetchone()
        artifacts = dict(
            db.execute(
                "SELECT kind, storage_uri FROM analysis_artifacts WHERE analysis_id = 'json-new'"
            ).fetchall()
        )

    assert row[:6] == (None, None, None, None, None, None)
    assert row[6] == 1
    assert row[7] == hashlib.sha256(doc_json.encode("utf-8")).hexdigest()
    assert set(artifacts) == {"markdown", "html", "pages", "canonical_document", "chunks"}

    artifacts_dir = Path(db_path).parent / "artifacts"
    assert (artifacts_dir / artifacts["canonical_document"]).read_text() == doc_json

    repo = SqliteAnalysisRepository()
    summary = await repo.find_summary_by_id("json-new", scope=_DEFAULT_SCOPE)
    assert summary is not None
    assert summary.has_document_json is True
    assert summary.document_json is None

    full = await repo.find_by_id("json-new", scope=_DEFAULT_SCOPE)
    assert full is not None
    assert full.content_markdown == "# Title"
    assert full.content_html == "<h1>Title</h1>"
    assert full.pages_json == '[{"page_number":1}]'
    assert full.document_json == doc_json
    assert full.chunks_json == "[]"

    assert await repo.delete("json-new", scope=_DEFAULT_SCOPE)
    assert not (artifacts_dir / "json-new").exists()
    with sqlite3.connect(db_path) as db:
        remaining = db.execute(
            "SELECT COUNT(*) FROM analysis_artifacts WHERE analysis_id = 'json-new'"
        ).fetchone()[0]
    assert remaining == 0


@pytest.mark.asyncio
async def test_upgrade_externalizes_0_7_4_inline_blobs_including_confidence(tmp_path, monkeypatch):
    path = str(tmp_path / "studio-0.7.4.db")
    doc_json = '{"name": "v074"}'
    with sqlite3.connect(path) as db:
        db.executescript(_SCHEMA_0_7_3)
        db.execute("ALTER TABLE analysis_jobs ADD COLUMN confidence_json TEXT")
        db.execute(
            "INSERT INTO documents (id, filename, storage_path) VALUES ('d1', 'a.pdf', '/tmp/a.pdf')"
        )
        db.execute(
            "INSERT INTO analysis_jobs "
            "(id, document_id, status, content_markdown, content_html, pages_json, "
            "document_json, chunks_json, confidence_json, completed_at) "
            "VALUES ('a-074', 'd1', 'COMPLETED', '# M', '<h1>M</h1>', '[]', ?, '[]', "
            "'{\"mean\": 0.88}', '2026-12-01T10:00:00')",
            (doc_json,),
        )
    monkeypatch.setattr(database, "DB_PATH", path)
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)

    await database.init_db()

    inline_cols = ", ".join(col for col, _ in database.INLINE_PAYLOAD_COLUMNS)
    with sqlite3.connect(path) as db:
        row = db.execute(
            f"SELECT {inline_cols}, has_document_json FROM analysis_jobs WHERE id = 'a-074'"
        ).fetchone()
    assert row[:6] == (None, None, None, None, None, None)
    assert row[6] == 1

    repo = SqliteAnalysisRepository()
    full = await repo.find_by_id("a-074", scope=_DEFAULT_SCOPE)
    assert full is not None
    assert full.content_markdown == "# M"
    assert full.confidence_json == '{"mean": 0.88}'
    assert full.document_json == doc_json

    assert await repo.delete("a-074", scope=_DEFAULT_SCOPE)
    assert not (tmp_path / "artifacts" / "a-074").exists()


def _indexes(path: str) -> set[str]:
    with sqlite3.connect(path) as db:
        return {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name IS NOT NULL"
            )
        }


@pytest.mark.asyncio
async def test_upgrade_adds_tenant_columns_and_indexes_idempotently_with_zero_data_loss(db_path):
    """Single-tenant DBs upgrade cleanly with org_id='default', preserving all rows."""
    # Pre-seed an old-format ask_threads + ask_messages table without org_id / user_id.
    with sqlite3.connect(db_path) as db:
        db.executescript(
            """
            CREATE TABLE ask_threads (
                id          TEXT PRIMARY KEY,
                analysis_id TEXT NOT NULL UNIQUE REFERENCES analysis_jobs(id) ON DELETE CASCADE,
                created_at  TEXT NOT NULL
            );
            CREATE TABLE ask_messages (
                id          TEXT PRIMARY KEY,
                thread_id   TEXT NOT NULL REFERENCES ask_threads(id) ON DELETE CASCADE,
                position    INTEGER NOT NULL,
                role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content     TEXT NOT NULL,
                scope_json  TEXT,
                level       TEXT,
                found       INTEGER,
                confidence  TEXT,
                section_count INTEGER,
                candidates_json TEXT,
                reads_json  TEXT,
                citations_json TEXT,
                sources_json TEXT,
                applied_sequence INTEGER,
                model_id    TEXT,
                created_at  TEXT NOT NULL,
                UNIQUE (thread_id, position)
            );
            INSERT INTO ask_threads (id, analysis_id, created_at)
            VALUES ('thread-old', 'json-new', '2026-10-02T11:00:00+00:00');
            INSERT INTO ask_messages (id, thread_id, position, role, content, created_at)
            VALUES ('msg-1', 'thread-old', 1, 'user', 'What is this?', '2026-10-02T11:00:01+00:00');
            """
        )

    assert "org_id" not in _columns(db_path, "documents")
    assert "org_id" not in _columns(db_path, "analysis_jobs")
    assert "org_id" not in _columns(db_path, "ask_threads")

    await database.init_db()
    await database.init_db()  # idempotent on repeated boot

    # Columns added once each.
    doc_cols = _columns(db_path, "documents")
    job_cols = _columns(db_path, "analysis_jobs")
    thread_cols = _columns(db_path, "ask_threads")
    assert {"org_id", "created_by_user_id", "visibility"} <= set(doc_cols)
    assert {"org_id", "created_by_user_id"} <= set(job_cols)
    assert {"org_id", "user_id"} <= set(thread_cols)
    assert doc_cols.count("org_id") == 1
    assert job_cols.count("org_id") == 1
    assert thread_cols.count("org_id") == 1

    # Deprecated tables intentionally skipped.
    assert "org_id" not in _columns(db_path, "stores")
    assert "org_id" not in _columns(db_path, "chunks")
    assert "org_id" not in _columns(db_path, "chunk_pushes")

    # Tenant indexes created.
    indexes = _indexes(db_path)
    assert {
        "idx_documents_org_created",
        "idx_analysis_jobs_org_id",
        "idx_analysis_jobs_org_created",
    } <= indexes

    # Every pre-existing row survived with default tenant ownership.
    docs = await SqliteDocumentRepository().find_all(scope=_DEFAULT_SCOPE)
    assert len(docs) == 4
    assert all(d.org_id == "default" for d in docs)
    assert all(d.created_by_user_id == "system" for d in docs)
    assert all(d.visibility == "org" for d in docs)

    jobs = await SqliteAnalysisRepository().find_all_summaries(scope=_DEFAULT_SCOPE)
    assert len(jobs) == 6
    assert all(j.org_id == "default" for j in jobs)
    assert all(j.created_by_user_id == "system" for j in jobs)

    threads = SqliteAskThreadRepository()
    messages = await threads.list_messages("json-new", scope=_DEFAULT_SCOPE)
    assert [m.content for m in messages] == ["What is this?"]
    with sqlite3.connect(db_path) as db:
        row = db.execute(
            "SELECT org_id, user_id FROM ask_threads WHERE id = 'thread-old'"
        ).fetchone()
    assert row == ("default", "system")

    # Another org sees none of the upgraded single-tenant rows.
    other_org = AccessScope.system_default(org_id="org-other", user_id="user-other")
    assert await SqliteDocumentRepository().find_all(scope=other_org) == []
    assert await SqliteAnalysisRepository().find_all_summaries(scope=other_org) == []
    assert await threads.list_messages("json-new", scope=other_org) == []
