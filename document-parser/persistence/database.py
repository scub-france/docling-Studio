"""SQLite database management — async via aiosqlite.

The schema is authoritative for new databases. `init_db()` also upgrades a
database created by 0.7.3 in place (#391): `CREATE TABLE IF NOT EXISTS` adds
the new tables but never touches an existing one, so the columns 0.7.4 added
to an existing table are added here, and the new per-document analysis state
is backfilled. Every step is idempotent, so it runs on each boot.
Databases older than 0.6.1 are not upgraded: delete the file and re-boot.

Since #451 the payloads of an analysis (Markdown, HTML, pages, confidence,
chunks, Docling document) live in an `ArtifactStore`, indexed by
`analysis_artifacts`. The six inline columns of `analysis_jobs` stay, always
NULL: `analysis_jobs` is never rebuilt, since four tables cascade from it.
`init_db()` moves the payloads an older database still holds inline out.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import aiosqlite

from domain.access_context import system_access_scope
from domain.models import AnalysisOutput
from domain.value_objects import ArtifactKind

if TYPE_CHECKING:
    from domain.ports import ArtifactStore
    from domain.value_objects import StoredArtifact

logger = logging.getLogger(__name__)

# Set at boot by `configure_database()` from `infra.settings`: persistence does
# not read the environment. Module attributes, so tests point them elsewhere
# with `monkeypatch.setattr`.
DB_PATH = "./data/docling_studio.db"
_DEFAULT_EMBEDDER = "bge-m3"
# Where the analysis payloads go (#451); None: `artifacts` beside DB_PATH.
ARTIFACT_DIR: str | None = None


def configure_database(
    db_path: str, default_embedder: str, artifact_dir: str | None = None
) -> None:
    """Point the module at the database file, the default store's embedder
    and the directory of the analysis artifacts (None: beside the database).

    Called once by the composition root before `init_db()`.
    """
    global DB_PATH, _DEFAULT_EMBEDDER, ARTIFACT_DIR
    DB_PATH = db_path
    _DEFAULT_EMBEDDER = default_embedder
    ARTIFACT_DIR = artifact_dir


def artifact_root() -> str:
    """The directory `LocalFileArtifactStore` keeps the analysis payloads in:
    `ARTIFACT_DIR` when set, else `artifacts` in the database's directory."""
    if ARTIFACT_DIR:
        return ARTIFACT_DIR
    return os.path.join(os.path.dirname(DB_PATH) or ".", "artifacts")


# The six payload columns `analysis_jobs` carried inline before #451, with the
# artifact kind each became. Each column bears the name of the `AnalysisJob`
# attribute it holds.
INLINE_PAYLOAD_COLUMNS: tuple[tuple[str, ArtifactKind], ...] = (
    ("content_markdown", ArtifactKind.MARKDOWN),
    ("content_html", ArtifactKind.HTML),
    ("pages_json", ArtifactKind.PAGES),
    ("document_json", ArtifactKind.CANONICAL_DOCUMENT),
    ("chunks_json", ArtifactKind.CHUNKS),
    ("confidence_json", ArtifactKind.CONFIDENCE),
)


# Schema is authoritative. Every enum-shaped TEXT column carries a
# CHECK constraint mirroring the domain enum it stores — see
# `domain/value_objects.py` and `domain/models.py`. Triggers maintain
# `updated_at` on mutable rows (documents, stores) so the column
# reflects the last write without service-layer plumbing.
# The command types an edit stream may hold: `domain.analysis_editing.CommandType`.
_EDIT_COMMAND_TYPES = (
    "replaceText",
    "mergeText",
    "setHeadingLevel",
    "moveElement",
    "deleteElement",
    "deleteElements",
    "editTable",
    "setCommandActive",
)


def _edit_commands_ddl(table: str) -> str:
    """The `analysis_edit_commands` table, under the name given: its own, or
    a temporary one while an older database is rebuilt around a new CHECK."""
    types = ",".join(f"'{name}'" for name in _EDIT_COMMAND_TYPES)
    return f"""
CREATE TABLE IF NOT EXISTS {table} (
    id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL REFERENCES analysis_edit_streams(analysis_id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL CHECK(sequence > 0),
    command_version INTEGER NOT NULL CHECK(command_version > 0),
    command_type TEXT NOT NULL CHECK(command_type IN ({types})),
    payload_json TEXT NOT NULL,
    previous_hash TEXT,
    command_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    created_by_user_id TEXT,
    created_by_name TEXT,
    UNIQUE(analysis_id, sequence),
    UNIQUE(analysis_id, command_hash)
);
"""


def _ask_threads_ddl(table: str) -> str:
    """The `ask_threads` table, under the name given: its own, or a temporary
    one while a legacy database is rebuilt for per-user uniqueness."""
    return f"""
CREATE TABLE IF NOT EXISTS {table} (
    id          TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    org_id      TEXT NOT NULL DEFAULT 'default',
    user_id     TEXT NOT NULL DEFAULT 'system',
    created_at  TEXT NOT NULL,
    UNIQUE (analysis_id, org_id, user_id)
);
"""


_ASK_THREADS_LOOKUP_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_ask_threads_lookup "
    "ON ask_threads(analysis_id, org_id, user_id);"
)


# The current analysis of a document must be one of its own analyses. Kept
# apart from the schema so `_rename_active_analysis_column` can recreate them.
_ANALYSIS_STATE_TRIGGERS = {
    name: f"""
CREATE TRIGGER IF NOT EXISTS {name}
BEFORE {event} ON document_analysis_state
WHEN NEW.current_analysis_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM analysis_jobs
    WHERE id = NEW.current_analysis_id AND document_id = NEW.document_id
)
BEGIN
    SELECT RAISE(ABORT, 'Current analysis must belong to the document');
END;
"""
    for name, event in (
        ("document_analysis_state_validate_insert", "INSERT"),
        ("document_analysis_state_validate_update", "UPDATE OF current_analysis_id"),
    )
}


_SCHEMA = (
    """
-- Documents — aggregate root. Lifecycle state machine (#202) lives
-- inline; CHECK enforces the six canonical states from
-- DocumentLifecycleState. `updated_at` mirrors `lifecycle_state_at` for
-- generic "last touch" queries (renames, retags, future fields).
CREATE TABLE IF NOT EXISTS documents (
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
    is_sample           INTEGER NOT NULL DEFAULT 0,
    org_id              TEXT NOT NULL DEFAULT 'default',
    created_by_user_id  TEXT NOT NULL DEFAULT 'system',
    visibility          TEXT NOT NULL DEFAULT 'org',
    workspace_id        TEXT,
    deleted_at          TEXT,
    deleted_by_user_id  TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_documents_created_at      ON documents(created_at);
CREATE INDEX IF NOT EXISTS idx_documents_lifecycle_state ON documents(lifecycle_state);

CREATE TRIGGER IF NOT EXISTS documents_touch_updated_at
AFTER UPDATE ON documents FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE documents SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- Content-addressed setups (#451): what decides an analysis's result but
-- its input file. `setup_hash` is the SHA-256 of the canonical setup JSON
-- (`domain.value_objects.AnalysisSetup`); rows are immutable and shared.
CREATE TABLE IF NOT EXISTS analysis_setups (
    setup_hash               TEXT PRIMARY KEY,
    schema_version           INTEGER NOT NULL,
    conversion_options_json  TEXT NOT NULL,
    batch_page_size          INTEGER NOT NULL,
    engine_kind              TEXT NOT NULL
                             CHECK (engine_kind IN ('local','remote_serve','json_import')),
    engine_version           TEXT NOT NULL,
    output_format            TEXT NOT NULL,
    created_at               TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Analysis jobs — one lean row per Docling conversion run. Status CHECK
-- mirrors `domain.models.AnalysisStatus`. The payloads live in an
-- `ArtifactStore`, indexed by `analysis_artifacts` (#451): the six inline
-- payload columns are kept, always NULL, for the databases that had them —
-- the table is never rebuilt, four tables cascade from it.
CREATE TABLE IF NOT EXISTS analysis_jobs (
    id                TEXT PRIMARY KEY,
    document_id       TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    status            TEXT NOT NULL DEFAULT 'PENDING'
                      CHECK (status IN ('PENDING','RUNNING','COMPLETED','FAILED')),
    content_markdown  TEXT,
    content_html      TEXT,
    pages_json        TEXT,
    document_json     TEXT,
    chunks_json       TEXT,
    confidence_json   TEXT,
    progress_current  INTEGER,
    progress_total    INTEGER,
    error_message     TEXT,
    started_at        TEXT,
    completed_at      TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    has_document_json INTEGER NOT NULL DEFAULT 0,
    setup_hash        TEXT REFERENCES analysis_setups(setup_hash),
    source_sha256     TEXT,
    result_hash       TEXT,
    org_id            TEXT NOT NULL DEFAULT 'default',
    created_by_user_id TEXT NOT NULL DEFAULT 'system'
);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_status     ON analysis_jobs(status);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_created_at ON analysis_jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_doc_status ON analysis_jobs(document_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_analysis_jobs_doc_id ON analysis_jobs(document_id, id);

-- One row per payload of an analysis (#451): where the `ArtifactStore` put
-- it, its SHA-256 and size. Gone with the analysis; the files are removed by
-- `SqliteAnalysisRepository.delete`.
CREATE TABLE IF NOT EXISTS analysis_artifacts (
    analysis_id      TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    kind             TEXT NOT NULL
                     CHECK (kind IN ('markdown','html','pages','confidence',
                                     'canonical_document','chunks')),
    canonical_format TEXT,
    storage_uri      TEXT NOT NULL,
    sha256           TEXT NOT NULL,
    size_bytes       INTEGER NOT NULL,
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (analysis_id, kind)
);

-- One document-level connection for the current analysis and the result that
-- produced the live chunks. The chunk source is soft so deleting an analysis
-- does not erase stale provenance; deleting the current analysis clears its FK.
-- Its triggers are `_ANALYSIS_STATE_TRIGGERS`.
CREATE TABLE IF NOT EXISTS document_analysis_state (
    document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    current_analysis_id TEXT REFERENCES analysis_jobs(id) ON DELETE SET NULL,
    chunks_source_analysis_id TEXT,
    chunks_source_result_hash TEXT,
    CHECK ((chunks_source_analysis_id IS NULL) = (chunks_source_result_hash IS NULL))
);
"""
    + "\n".join(_ANALYSIS_STATE_TRIGGERS.values())
    + """

-- Stores — logical ingestion destinations (#203). Connection fields
-- (#279) are introduced here in 0.6.1: URI, username, and an
-- encrypted password (sealed via the Fernet box keyed by
-- STORE_SECRET_KEY). `config` keeps the kind-specific application
-- knobs (vector_index_name, database, …). `updated_at` is maintained
-- by trigger.
CREATE TABLE IF NOT EXISTS stores (
    id                          TEXT PRIMARY KEY,
    name                        TEXT NOT NULL UNIQUE,
    slug                        TEXT NOT NULL UNIQUE,
    kind                        TEXT NOT NULL
                                CHECK (kind IN ('opensearch','neo4j')),
    embedder                    TEXT NOT NULL,
    config                      TEXT NOT NULL DEFAULT '{}',
    connection_uri              TEXT,
    connection_username         TEXT,
    connection_password_sealed  TEXT,  -- Fernet ciphertext; NULL = no auth
    is_default                  INTEGER NOT NULL DEFAULT 0
                                CHECK (is_default IN (0,1)),
    created_at                  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at                  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TRIGGER IF NOT EXISTS stores_touch_updated_at
AFTER UPDATE ON stores FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE stores SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- Per (document, store) live link — drives the Ingest view badges.
-- State CHECK mirrors `domain.value_objects.DocumentStoreLinkState`.
-- `last_run_id` is a soft reference to `chunk_pushes(id)` — kept soft
-- so a push history purge does not cascade into the live link state.
CREATE TABLE IF NOT EXISTS document_store_links (
    id              TEXT PRIMARY KEY,
    document_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    store_id        TEXT NOT NULL REFERENCES stores(id)    ON DELETE CASCADE,
    state           TEXT NOT NULL
                    CHECK (state IN ('Ingested','Stale','Failed')),
    chunkset_hash   TEXT,
    last_push_at    TEXT,
    last_run_id     TEXT,
    error_message   TEXT,
    UNIQUE (document_id, store_id)
);
CREATE INDEX IF NOT EXISTS idx_dsl_doc   ON document_store_links(document_id);
CREATE INDEX IF NOT EXISTS idx_dsl_store ON document_store_links(store_id);
CREATE INDEX IF NOT EXISTS idx_dsl_state ON document_store_links(state);

-- Canonical chunkset (#205). Soft-delete via `deleted_at`.
CREATE TABLE IF NOT EXISTS chunks (
    id            TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    sequence      INTEGER NOT NULL,
    text          TEXT NOT NULL,
    headings      TEXT NOT NULL DEFAULT '[]',
    source_page   INTEGER,
    bboxes        TEXT NOT NULL DEFAULT '[]',
    doc_items     TEXT NOT NULL DEFAULT '[]',
    token_count   INTEGER,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    deleted_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc     ON chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc_seq ON chunks(document_id, sequence);

-- Immutable push audit. Compound index covers the "last push for (doc,
-- store)" lookup that drives the diff endpoint and the link upsert.
CREATE TABLE IF NOT EXISTS chunk_pushes (
    id            TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    store_id      TEXT NOT NULL REFERENCES stores(id)    ON DELETE CASCADE,
    chunkset_hash TEXT NOT NULL,
    chunk_ids     TEXT NOT NULL,
    pushed_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunk_pushes_doc_store        ON chunk_pushes(document_id, store_id);
CREATE INDEX IF NOT EXISTS idx_chunk_pushes_doc_store_pushed
    ON chunk_pushes(document_id, store_id, pushed_at DESC);

-- Runtime config overrides (#317) — namespaced key/value store. Values
-- are opaque TEXT; the consuming service owns (de)serialization. Env
-- vars are bootstrap defaults, rows here override them at runtime.
-- Namespaces: `ask` (the model that writes Ask's answers), `mcp`.
CREATE TABLE IF NOT EXISTS app_settings (
    namespace   TEXT NOT NULL,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (namespace, key)
);

-- Document versions (#267) — frozen (analysis, chunks) snapshots
-- created on explicit triggers (new analysis, generate chunks). Kind
-- CHECK mirrors `domain.models.DocumentVersionKind` (lowercase).
-- `analysis_id` is soft: a deleted analysis becomes a "stale" pointer,
-- the frontend renders a badge rather than 404-ing the row.
CREATE TABLE IF NOT EXISTS document_versions (
    id              TEXT PRIMARY KEY,
    document_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL
                    CHECK (kind IN ('analysis','chunks')),
    analysis_id     TEXT,
    chunks_source_analysis_id TEXT,
    chunks_source_result_hash TEXT,
    chunks_snapshot TEXT,
    summary         TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    created_by_user_id TEXT,
    created_by_name TEXT,
    CHECK ((chunks_source_analysis_id IS NULL) = (chunks_source_result_hash IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_document_versions_doc_created
    ON document_versions(document_id, created_at);
CREATE INDEX IF NOT EXISTS idx_document_versions_doc_kind_created
    ON document_versions(document_id, kind, created_at DESC);

-- Pages of an analysis a reader marked verified (#459). `content_hash` is the
-- fingerprint of the page when it was verified; `modified_since` says the
-- page no longer matches it, kept up to date by `PageReviewService`.
CREATE TABLE IF NOT EXISTS analysis_page_reviews (
    analysis_id     TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    page_number     INTEGER NOT NULL CHECK (page_number > 0),
    content_hash    TEXT NOT NULL,
    modified_since  INTEGER NOT NULL DEFAULT 0,
    verified_at     TEXT NOT NULL,
    verified_by_user_id TEXT,
    verified_by_name TEXT,
    PRIMARY KEY (analysis_id, page_number)
);

-- The conversation kept with an analysis (#462): one thread per reader per
-- analysis, gone with the analysis. A turn stores two messages, the question
-- and the answer; the answer keeps what the turn showed (candidates, reads,
-- citations, sources) as JSON, and `applied_sequence`, the saved-edit sequence
-- of the document it read, against which staleness is told.
"""
    + _ask_threads_ddl("ask_threads")
    + """

CREATE TABLE IF NOT EXISTS ask_messages (
    id               TEXT PRIMARY KEY,
    thread_id        TEXT NOT NULL REFERENCES ask_threads(id) ON DELETE CASCADE,
    position         INTEGER NOT NULL,
    role             TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content          TEXT NOT NULL,
    scope_json       TEXT,
    level            TEXT,
    found            INTEGER,
    confidence       TEXT,
    section_count    INTEGER,
    unreadable_sections INTEGER NOT NULL DEFAULT 0,
    candidates_json  TEXT,
    reads_json       TEXT,
    citations_json   TEXT,
    sources_json     TEXT,
    applied_sequence INTEGER,
    model_id         TEXT,
    created_at       TEXT NOT NULL,
    UNIQUE (thread_id, position)
);

-- One edit stream per immutable conversion analysis. Commands are durable
-- user intent; edited_analysis_cache is a replaceable projection.
CREATE TABLE IF NOT EXISTS analysis_edit_streams (
    analysis_id TEXT PRIMARY KEY REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    base_document_hash TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    created_at TEXT NOT NULL
);

"""
    + _edit_commands_ddl("analysis_edit_commands")
    + """

CREATE TABLE IF NOT EXISTS edited_analysis_cache (
    analysis_id TEXT PRIMARY KEY REFERENCES analysis_edit_streams(analysis_id) ON DELETE CASCADE,
    applied_through_sequence INTEGER NOT NULL DEFAULT 0,
    document_json TEXT NOT NULL,
    content_markdown TEXT NOT NULL,
    content_html TEXT NOT NULL,
    pages_json TEXT NOT NULL,
    editor_model_json TEXT NOT NULL,
    command_stream_hash TEXT NOT NULL,
    result_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Organization-scoped M2M API keys. Plaintext secrets are never stored; only
-- the non-secret prefix and SHA-256 hex digest are persisted.
CREATE TABLE IF NOT EXISTS api_keys (
    id                  TEXT PRIMARY KEY,
    prefix              TEXT NOT NULL DEFAULT 'dsk_',
    key_prefix          TEXT NOT NULL,
    key_hash            TEXT NOT NULL UNIQUE,
    org_id              TEXT NOT NULL,
    created_by_user_id  TEXT NOT NULL,
    allowed_permissions TEXT NOT NULL,
    name                TEXT NOT NULL,
    workspace_id        TEXT,
    expires_at          TEXT,
    revoked_at          TEXT,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_keys_org_created
    ON api_keys(org_id, created_at DESC);

-- Provider-agnostic per-organization member auto-directory (ADR-003).
CREATE TABLE IF NOT EXISTS org_members (
    org_id       TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    email        TEXT,
    display_name TEXT,
    roles_json   TEXT NOT NULL DEFAULT '[]',
    last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (org_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_org_members_org_email
    ON org_members(org_id, email);

-- Team workspaces grouping documents within an organization (ADR-003).
CREATE TABLE IF NOT EXISTS workspaces (
    id                 TEXT PRIMARY KEY,
    org_id             TEXT NOT NULL,
    name               TEXT NOT NULL,
    slug               TEXT NOT NULL,
    description        TEXT,
    visibility         TEXT NOT NULL DEFAULT 'org' CHECK (visibility IN ('org', 'restricted')),
    created_by_user_id TEXT NOT NULL,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (org_id, slug)
);
CREATE INDEX IF NOT EXISTS idx_workspaces_org_visibility
    ON workspaces(org_id, visibility);

-- Direct workspace memberships (by user_id or pre-login case-insensitive email).
CREATE TABLE IF NOT EXISTS workspace_members (
    id               TEXT PRIMARY KEY,
    workspace_id     TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    org_id           TEXT NOT NULL,
    grantee_user_id  TEXT,
    grantee_email    TEXT,
    role             TEXT NOT NULL CHECK (role IN ('viewer', 'editor', 'admin')),
    added_by_user_id TEXT NOT NULL,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (grantee_user_id IS NOT NULL OR grantee_email IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_workspace_members_workspace
    ON workspace_members(workspace_id);
CREATE INDEX IF NOT EXISTS idx_workspace_members_org_user
    ON workspace_members(org_id, grantee_user_id);
CREATE INDEX IF NOT EXISTS idx_workspace_members_org_email
    ON workspace_members(org_id, grantee_email);

-- Targeted per-document shares (by user_id or pre-login case-insensitive email).
CREATE TABLE IF NOT EXISTS document_shares (
    id                 TEXT PRIMARY KEY,
    document_id        TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    org_id             TEXT NOT NULL,
    grantee_user_id    TEXT,
    grantee_email      TEXT,
    role               TEXT NOT NULL CHECK (role IN ('viewer', 'editor')),
    granted_by_user_id TEXT NOT NULL,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at         TEXT,
    share_link_id      TEXT,
    CHECK (grantee_user_id IS NOT NULL OR grantee_email IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_document_shares_document
    ON document_shares(document_id);
CREATE INDEX IF NOT EXISTS idx_document_shares_org_user
    ON document_shares(org_id, grantee_user_id);
CREATE INDEX IF NOT EXISTS idx_document_shares_org_email
    ON document_shares(org_id, grantee_email);

-- View-only share links. Only the SHA-256 of the token is stored; the plaintext
-- token is shown once at creation. `expires_at` / `revoked_at` are fixed-width
-- UTC ISO text (`persistence.iso_datetime.to_utc_iso`).
CREATE TABLE IF NOT EXISTS share_links (
    id                 TEXT PRIMARY KEY,
    document_id        TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    org_id             TEXT NOT NULL,
    token_hash         TEXT NOT NULL UNIQUE,
    created_by_user_id TEXT NOT NULL,
    role               TEXT NOT NULL DEFAULT 'viewer' CHECK (role = 'viewer'),
    expires_at         TEXT,
    revoked_at         TEXT,
    created_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_share_links_document
    ON share_links(org_id, document_id);

-- Org-level groups/teams (step 4a). Membership is by `user_id` only; a group can
-- be the grantee of a document share or a workspace membership through the
-- side tables below, so the user/email grant tables stay unchanged.
CREATE TABLE IF NOT EXISTS groups (
    id         TEXT PRIMARY KEY,
    org_id     TEXT NOT NULL,
    name       TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_groups_org_name_nocase
    ON groups(org_id, name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS group_members (
    group_id   TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id    TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (group_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_group_members_user
    ON group_members(user_id);

-- Per-document share granted to a whole group.
CREATE TABLE IF NOT EXISTS document_group_shares (
    id                 TEXT PRIMARY KEY,
    document_id        TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    org_id             TEXT NOT NULL,
    group_id           TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    role               TEXT NOT NULL CHECK (role IN ('viewer', 'editor')),
    granted_by_user_id TEXT NOT NULL,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at         TEXT,
    UNIQUE (document_id, group_id)
);
CREATE INDEX IF NOT EXISTS idx_document_group_shares_group
    ON document_group_shares(group_id);

-- Workspace membership granted to a whole group.
CREATE TABLE IF NOT EXISTS workspace_group_members (
    id               TEXT PRIMARY KEY,
    workspace_id     TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    org_id           TEXT NOT NULL,
    group_id         TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    role             TEXT NOT NULL CHECK (role IN ('viewer', 'editor', 'admin')),
    added_by_user_id TEXT NOT NULL,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (workspace_id, group_id)
);
CREATE INDEX IF NOT EXISTS idx_workspace_group_members_group
    ON workspace_group_members(group_id);
"""
)


# Requests for access to a document the requester cannot read. At most one
# pending request per (document, requester): the partial unique index below.
_ACCESS_REQUESTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS access_requests (
    id                 TEXT PRIMARY KEY,
    document_id        TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    org_id             TEXT NOT NULL,
    requester_user_id  TEXT NOT NULL,
    message            TEXT,
    status             TEXT NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'approved', 'denied')),
    decided_by_user_id TEXT,
    decided_at         TEXT,
    granted_role       TEXT CHECK (granted_role IS NULL OR granted_role IN ('viewer', 'editor')),
    granted_expires_at TEXT,
    created_at         TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_access_requests_one_pending
    ON access_requests(document_id, requester_user_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_access_requests_org_status
    ON access_requests(org_id, status, created_at);
CREATE INDEX IF NOT EXISTS idx_access_requests_org_requester
    ON access_requests(org_id, requester_user_id, created_at);
"""


async def init_db(artifact_store: ArtifactStore | None = None) -> None:
    """Create database file and tables if they don't exist.

    Runs the canonical schema, upgrades an older database in place, seeds
    the default store, then moves the analysis payloads an older database
    still holds inline into `artifact_store` (by default a
    `LocalFileArtifactStore` beside the database).
    """
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(_SCHEMA)
        await db.executescript(_ACCESS_REQUESTS_SCHEMA)
        await _rename_active_analysis_column(db)
        await _add_missing_columns(db, _ADDED_COLUMNS)
        await _add_missing_columns(db, _ADDED_COLUMNS_0_7_5)
        await _add_missing_columns(db, _ADDED_COLUMNS_ASK)
        await _add_missing_columns(db, _ADDED_COLUMNS_LEAN_ANALYSES)
        await db.executescript(_LEAN_ANALYSES_INDEXES)
        await _add_missing_columns(db, _ADDED_COLUMNS_TENANT)
        await db.executescript(_TENANT_INDEXES)
        await _add_missing_columns(db, _ADDED_COLUMNS_COLLAB_WAVE2)
        await db.executescript(_COLLAB_WAVE2_INDEXES)
        await _add_missing_columns(db, _ADDED_COLUMNS_SOFT_DELETE)
        await db.executescript(_SOFT_DELETE_INDEXES)
        await _add_missing_columns(db, _ADDED_COLUMNS_SHARE_EXPIRY)
        await _add_missing_columns(db, _ADDED_COLUMNS_SHARE_LINKS)
        await _rebuild_ask_threads_for_per_user_uniqueness(db)
        await _backfill_has_document_json(db)
        await _upgrade_from_0_7_3(db)
        await _add_missing_columns(db, _ADDED_COLUMNS_ATTRIBUTION)
        await _rebuild_edit_commands_for_new_types(db)
        await _rename_ask_settings(db)
        await _seed_default_store(db)
        await db.commit()
        if artifact_store is None:
            # Imported here: the store reads `artifact_root()` from this module.
            from persistence.artifact_store import LocalFileArtifactStore

            artifact_store = LocalFileArtifactStore()
        await _externalize_inline_payloads(db, artifact_store)
    logger.info("Database initialized at %s", DB_PATH)


# Columns 0.7.4 added to tables that already existed in 0.7.3. SQLite cannot
# add a table-level CHECK to an existing table: on an upgraded database the
# "both or neither" rule on these two columns is kept by their only writer,
# `services/version_service.py`, not by the database.
_ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("document_versions", "chunks_source_analysis_id", "TEXT"),
    ("document_versions", "chunks_source_result_hash", "TEXT"),
)

# Columns 0.7.5 added to tables that already existed in 0.7.4.
_ADDED_COLUMNS_0_7_5: tuple[tuple[str, str, str], ...] = (
    # The sample document shipped with the application (#458).
    ("documents", "is_sample", "INTEGER NOT NULL DEFAULT 0"),
    # Docling's confidence scores of an analysis. Analyses made before stay
    # NULL: the scores only exist at conversion time.
    ("analysis_jobs", "confidence_json", "TEXT"),
)

# Columns added to the tables of Ask (#462) after they were first created: a
# database made by an earlier build of 0.7.5 has the tables without them.
_ADDED_COLUMNS_ASK: tuple[tuple[str, str, str], ...] = (
    ("ask_messages", "unreadable_sections", "INTEGER NOT NULL DEFAULT 0"),
)

# Columns the lean analysis jobs (#451) added to `analysis_jobs`. A column
# added with REFERENCES must default to NULL, which `setup_hash` does.
_ADDED_COLUMNS_LEAN_ANALYSES: tuple[tuple[str, str, str], ...] = (
    ("analysis_jobs", "has_document_json", "INTEGER NOT NULL DEFAULT 0"),
    ("analysis_jobs", "setup_hash", "TEXT REFERENCES analysis_setups(setup_hash)"),
    ("analysis_jobs", "source_sha256", "TEXT"),
    ("analysis_jobs", "result_hash", "TEXT"),
)

# Indexes on the columns above: created once they exist on every database.
_LEAN_ANALYSES_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_setup_hash ON analysis_jobs(setup_hash);
"""

# Multi-tenant ownership columns (Issue 449): added idempotently so existing
# single-tenant databases upgrade in place with `org_id='default'` and zero
# data loss. Kept minimal and SQLite/PostgreSQL compatible for Issue 499.
_ADDED_COLUMNS_TENANT: tuple[tuple[str, str, str], ...] = (
    ("documents", "org_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("documents", "created_by_user_id", "TEXT NOT NULL DEFAULT 'system'"),
    ("documents", "visibility", "TEXT NOT NULL DEFAULT 'org'"),
    ("analysis_jobs", "org_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("analysis_jobs", "created_by_user_id", "TEXT NOT NULL DEFAULT 'system'"),
    ("ask_threads", "org_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("ask_threads", "user_id", "TEXT NOT NULL DEFAULT 'system'"),
)

# Collaboration wave 2 (ADR-003 Phase B): optional workspace scoping on documents and API keys.
_ADDED_COLUMNS_COLLAB_WAVE2: tuple[tuple[str, str, str], ...] = (
    ("documents", "workspace_id", "TEXT"),
    ("api_keys", "workspace_id", "TEXT"),
)

_COLLAB_WAVE2_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_documents_org_workspace
    ON documents(org_id, workspace_id);
"""

# Soft-delete trash columns (Gap 3): nullable so existing rows remain active (`deleted_at IS NULL`).
_ADDED_COLUMNS_SOFT_DELETE: tuple[tuple[str, str, str], ...] = (
    ("documents", "deleted_at", "TEXT"),
    ("documents", "deleted_by_user_id", "TEXT"),
)

_SOFT_DELETE_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_documents_org_deleted
    ON documents(org_id, deleted_at);
"""

# Expiring document shares: nullable so existing grants never expire (`expires_at IS NULL`).
# Stored as fixed-width UTC ISO-8601 text (`persistence.iso_datetime.to_utc_iso`) so
# lexicographic comparison in SQL matches chronological order.
_ADDED_COLUMNS_SHARE_EXPIRY: tuple[tuple[str, str, str], ...] = (
    ("document_shares", "expires_at", "TEXT"),
    ("document_group_shares", "expires_at", "TEXT"),
)

# Share links (`share_links`, created by `_SCHEMA`): a viewer grant obtained by
# redeeming a link records the link, so revoking the link removes the grant.
# NULL for direct grants.
_ADDED_COLUMNS_SHARE_LINKS: tuple[tuple[str, str, str], ...] = (
    ("document_shares", "share_link_id", "TEXT"),
)

# Nullable user attribution columns on edits, page reviews, and document versions.
# Added before `_rebuild_edit_commands_for_new_types` so older edit-command tables
# carry all 11 columns when rebuilt.
_ADDED_COLUMNS_ATTRIBUTION: tuple[tuple[str, str, str], ...] = (
    ("analysis_edit_commands", "created_by_user_id", "TEXT"),
    ("analysis_edit_commands", "created_by_name", "TEXT"),
    ("analysis_page_reviews", "verified_by_user_id", "TEXT"),
    ("analysis_page_reviews", "verified_by_name", "TEXT"),
    ("document_versions", "created_by_user_id", "TEXT"),
    ("document_versions", "created_by_name", "TEXT"),
)

# Tenant-scoped lookup indexes: created once the columns exist on every database.
_TENANT_INDEXES = f"""
CREATE INDEX IF NOT EXISTS idx_documents_org_created
    ON documents(org_id, created_at);
CREATE INDEX IF NOT EXISTS idx_documents_org_visibility
    ON documents(org_id, visibility, created_by_user_id);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_org_id
    ON analysis_jobs(org_id, id);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_org_created
    ON analysis_jobs(org_id, created_at);
{_ASK_THREADS_LOOKUP_INDEX}
"""

# One current analysis per document that has none yet: the latest COMPLETED
# analysis, preferring one that kept its Docling document (the editor, chunks
# and JSON export need it), as 0.7.3 picked it for chunking.
_BACKFILL_CURRENT_ANALYSIS = """
INSERT INTO document_analysis_state (document_id, current_analysis_id)
SELECT d.id,
       (SELECT aj.id FROM analysis_jobs aj
        WHERE aj.document_id = d.id AND aj.status = 'COMPLETED'
        ORDER BY aj.has_document_json DESC, aj.completed_at DESC, aj.created_at DESC
        LIMIT 1)
FROM documents d
WHERE NOT EXISTS (SELECT 1 FROM document_analysis_state s WHERE s.document_id = d.id)
  AND EXISTS (SELECT 1 FROM analysis_jobs aj
              WHERE aj.document_id = d.id AND aj.status = 'COMPLETED')
"""


async def _rename_active_analysis_column(db: aiosqlite.Connection) -> None:
    """Rename 0.7.4's `document_analysis_state.active_analysis_id` to
    `current_analysis_id`, the word the API and the domain use (02-2.3.1).

    Idempotent: a database that has no `active_analysis_id` (created by 0.7.5,
    upgraded already, or by 0.7.3, whose table `_SCHEMA` has just created) is
    left alone. Runs before `_upgrade_from_0_7_3`, whose backfill names the
    new column. The two triggers that name the column are dropped and
    recreated around the rename, so the upgraded table matches a new one,
    message included. One savepoint: a failure leaves the old column and its
    triggers. `RENAME COLUMN` needs SQLite 3.25 (Python 3.12 bundles later).
    """
    cursor = await db.execute("PRAGMA table_info(document_analysis_state)")
    if "active_analysis_id" not in {row[1] for row in await cursor.fetchall()}:
        return
    await db.execute("SAVEPOINT rename_current_analysis")
    for trigger in _ANALYSIS_STATE_TRIGGERS:
        await db.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    await db.execute(
        "ALTER TABLE document_analysis_state "
        "RENAME COLUMN active_analysis_id TO current_analysis_id"
    )
    for ddl in _ANALYSIS_STATE_TRIGGERS.values():
        await db.execute(ddl)
    await db.execute("RELEASE rename_current_analysis")
    logger.info("Upgraded database: renamed document_analysis_state.active_analysis_id")


async def _upgrade_from_0_7_3(db: aiosqlite.Connection) -> None:
    """Bring a 0.7.3 database to the 0.7.4 shape (#391). Idempotent.

    A document that already has a state row is left alone, even when its
    current analysis is NULL: that is a choice the user made, not a gap.
    Runs once the columns are added and `has_document_json` backfilled.
    """
    cursor = await db.execute(_BACKFILL_CURRENT_ANALYSIS)
    if cursor.rowcount > 0:
        logger.info(
            "Upgraded database: selected a current analysis for %d documents", cursor.rowcount
        )


async def _backfill_has_document_json(db: aiosqlite.Connection) -> None:
    """Flag the analyses whose Docling document is still inline (#451).

    Runs before the payloads move out, while `document_json` still tells.
    Idempotent: a flagged row is not touched again.
    """
    cursor = await db.execute(
        "UPDATE analysis_jobs SET has_document_json = 1 "
        "WHERE document_json IS NOT NULL AND has_document_json = 0"
    )
    if cursor.rowcount > 0:
        logger.info(
            "Upgraded database: flagged %d analyses with a Docling document", cursor.rowcount
        )


_UPSERT_ARTIFACT = """
INSERT INTO analysis_artifacts
    (analysis_id, kind, canonical_format, storage_uri, sha256, size_bytes)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT (analysis_id, kind) DO UPDATE SET
    canonical_format = excluded.canonical_format,
    storage_uri = excluded.storage_uri,
    sha256 = excluded.sha256,
    size_bytes = excluded.size_bytes,
    created_at = datetime('now')
"""


async def upsert_artifacts(
    db: aiosqlite.Connection, analysis_id: str, artifacts: list[StoredArtifact]
) -> None:
    """Point `analysis_artifacts` at each stored payload, replacing the row
    of the same kind. Joins the caller's transaction."""
    if not artifacts:
        return
    await db.executemany(
        _UPSERT_ARTIFACT,
        [
            (
                analysis_id,
                artifact.kind.value,
                artifact.canonical_format,
                artifact.storage_uri,
                artifact.sha256,
                artifact.size_bytes,
            )
            for artifact in artifacts
        ],
    )


def put_payloads(
    store: ArtifactStore, analysis_id: str, payloads: dict[ArtifactKind, str]
) -> list[StoredArtifact]:
    """Store each payload of one analysis. Blocks: run it off the event loop."""
    return [store.put(analysis_id, kind, content) for kind, content in payloads.items()]


_NULL_INLINE_PAYLOADS = ", ".join(f"{column} = NULL" for column, _ in INLINE_PAYLOAD_COLUMNS)


async def _externalize_inline_payloads(db: aiosqlite.Connection, store: ArtifactStore) -> None:
    """Move the payloads still inline in `analysis_jobs` to `store` (#451).

    One analysis at a time, each committed on its own: at most one row's
    payloads are in memory, and an interrupted boot resumes where it
    stopped. The files are written before the row points at them and the
    inline columns are cleared in the same transaction, so a crash loses
    nothing. Idempotent: a row with no inline payload is not read. The
    analyses moved get the `result_hash` of their Docling document too.
    """
    columns = ", ".join(column for column, _ in INLINE_PAYLOAD_COLUMNS)
    inline = " OR ".join(f"{column} IS NOT NULL" for column, _ in INLINE_PAYLOAD_COLUMNS)
    cursor = await db.execute(f"SELECT id FROM analysis_jobs WHERE {inline}")
    analysis_ids = [row[0] for row in await cursor.fetchall()]
    for analysis_id in analysis_ids:
        cursor = await db.execute(
            f"SELECT {columns}, result_hash, org_id FROM analysis_jobs WHERE id = ?",
            (analysis_id,),
        )
        row = await cursor.fetchone()
        payloads = {
            kind: row[index]
            for index, (_, kind) in enumerate(INLINE_PAYLOAD_COLUMNS)
            if row[index] is not None
        }
        row_org_id = row[len(INLINE_PAYLOAD_COLUMNS) + 1] or "default"
        with system_access_scope(org_id=row_org_id):
            stored = await asyncio.to_thread(put_payloads, store, analysis_id, payloads)
        await upsert_artifacts(db, analysis_id, stored)
        document_json = payloads.get(ArtifactKind.CANONICAL_DOCUMENT)
        result_hash = row[len(INLINE_PAYLOAD_COLUMNS)]
        if result_hash is None and document_json is not None:
            result_hash = AnalysisOutput(
                markdown="", html="", pages_json="", document_json=document_json
            ).result_hash()
        await db.execute(
            f"UPDATE analysis_jobs SET {_NULL_INLINE_PAYLOADS}, "
            "has_document_json = MAX(has_document_json, ?), result_hash = ? WHERE id = ?",
            (int(document_json is not None), result_hash, analysis_id),
        )
        await db.commit()
    if analysis_ids:
        logger.info(
            "Upgraded database: moved the payloads of %d analyses to %s",
            len(analysis_ids),
            type(store).__name__,
        )


async def _add_missing_columns(
    db: aiosqlite.Connection, columns: tuple[tuple[str, str, str], ...]
) -> None:
    """Add each `(table, column, sql_type)` the database does not have yet."""
    for table, column, sql_type in columns:
        cursor = await db.execute(f"PRAGMA table_info({table})")
        existing = {row[1] for row in await cursor.fetchall()}
        if column not in existing:
            await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
            logger.info("Upgraded database: added %s.%s", table, column)


# The Ask model config was saved under `reasoning` until 0.7.5, Ollama's model
# as `model_id`. A row that already exists under the new name wins (OR IGNORE).
# Rows no field reads any more (`max_iterations`) are left: reads ignore them,
# the next save drops them.
_RENAME_ASK_SETTINGS = (
    "UPDATE OR IGNORE app_settings SET namespace = 'ask' WHERE namespace = 'reasoning'",
    "UPDATE OR IGNORE app_settings SET key = 'ollama_model' "
    "WHERE namespace = 'ask' AND key = 'model_id'",
)


async def _rename_ask_settings(db: aiosqlite.Connection) -> None:
    """Move the saved Ask model config to the names 0.7.5 reads. Idempotent."""
    renamed = 0
    for statement in _RENAME_ASK_SETTINGS:
        cursor = await db.execute(statement)
        renamed += max(cursor.rowcount, 0)
    if renamed:
        logger.info("Upgraded database: renamed %d saved Ask setting(s)", renamed)


_EDIT_COMMAND_COLUMNS = (
    "id, analysis_id, sequence, command_version, command_type, payload_json, "
    "previous_hash, command_hash, created_at, created_by_user_id, created_by_name"
)


async def _rebuild_edit_commands_for_new_types(db: aiosqlite.Connection) -> None:
    """Let an older database store the command types added since (#461).

    The types are a CHECK of `analysis_edit_commands`, and SQLite cannot
    change a CHECK: the table is rebuilt around the current one, its rows
    copied as they are. Idempotent: a table that already allows every type
    is left alone. Runs inside the caller's transaction, so a failure leaves
    the old table in place.
    """
    cursor = await db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'analysis_edit_commands'"
    )
    row = await cursor.fetchone()
    if row is None or all(f"'{name}'" in row[0] for name in _EDIT_COMMAND_TYPES):
        return
    rebuilt = "analysis_edit_commands_rebuilt"
    await db.execute(f"DROP TABLE IF EXISTS {rebuilt}")
    await db.execute(_edit_commands_ddl(rebuilt))
    await db.execute(
        f"INSERT INTO {rebuilt} ({_EDIT_COMMAND_COLUMNS}) "
        f"SELECT {_EDIT_COMMAND_COLUMNS} FROM analysis_edit_commands"
    )
    await db.execute("DROP TABLE analysis_edit_commands")
    await db.execute(f"ALTER TABLE {rebuilt} RENAME TO analysis_edit_commands")
    logger.info("Upgraded database: analysis_edit_commands accepts the new command types")


_ASK_THREADS_COLUMNS = "id, analysis_id, org_id, user_id, created_at"


async def _rebuild_ask_threads_for_per_user_uniqueness(db: aiosqlite.Connection) -> None:
    """Rebuild legacy `ask_threads` tables from `UNIQUE(analysis_id)` to
    `UNIQUE (analysis_id, org_id, user_id)` so readers in the same organization
    keep private, non-colliding Ask threads without losing `ask_messages` rows.

    Idempotent: a table already carrying the composite uniqueness constraint is
    left alone. SQLite ignores `PRAGMA foreign_keys` inside an open transaction,
    so any pending transaction is committed first before disabling foreign keys
    around the table rebuild and re-enabling them in `finally`.
    """
    cursor = await db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'ask_threads'"
    )
    row = await cursor.fetchone()
    if row is None or not row[0]:
        return
    normalized_ddl = " ".join(row[0].lower().split())
    if (
        "unique (analysis_id, org_id, user_id)" in normalized_ddl
        or "unique(analysis_id, org_id, user_id)" in normalized_ddl
    ):
        return

    rebuilt = "ask_threads_rebuilt"
    await db.commit()
    await db.execute("PRAGMA foreign_keys = OFF")
    try:
        await db.execute("BEGIN")
        await db.execute(f"DROP TABLE IF EXISTS {rebuilt}")
        await db.execute(_ask_threads_ddl(rebuilt))
        await db.execute(
            f"INSERT INTO {rebuilt} ({_ASK_THREADS_COLUMNS}) "
            f"SELECT {_ASK_THREADS_COLUMNS} FROM ask_threads"
        )
        await db.execute("DROP TABLE ask_threads")
        await db.execute(f"ALTER TABLE {rebuilt} RENAME TO ask_threads")
        await db.execute(_ASK_THREADS_LOOKUP_INDEX)
        await db.commit()
    except BaseException:
        await db.rollback()
        raise
    finally:
        await db.execute("PRAGMA foreign_keys = ON")
    logger.info("Upgraded database: rebuilt ask_threads with UNIQUE (analysis_id, org_id, user_id)")


async def _seed_default_store(db: aiosqlite.Connection) -> None:
    """Insert the canonical `default` store on first boot.

    Idempotent — uses INSERT OR IGNORE keyed on the unique slug. The
    embedder is the one `configure_database()` received (`DEFAULT_EMBEDDER`,
    `bge-m3` by default) so existing single-index deployments keep working. No
    connection_* values are seeded — the operator either fills them
    via the API/UI or sets env-var fallbacks (covered in #279 wiring).
    """
    embedder = _DEFAULT_EMBEDDER
    # Connection columns are intentionally left NULL — the default
    # store seeds happily on any backend (with or without
    # STORE_SECRET_KEY). The operator fills them via the API / UI when
    # they actually want to push to a real endpoint.
    await db.execute(
        """INSERT OR IGNORE INTO stores
           (id, name, slug, kind, embedder, config,
            connection_uri, connection_username, connection_password_sealed,
            is_default, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?,
                   datetime('now'), datetime('now'))""",
        ("default", "default", "default", "opensearch", embedder, "{}", 1),
    )


async def get_db() -> aiosqlite.Connection:
    """Open a new database connection with row factory and FK enforcement."""
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA foreign_keys = ON")
    return db


@asynccontextmanager
async def get_connection() -> AsyncIterator[aiosqlite.Connection]:
    """Context manager that opens and auto-closes a database connection."""
    db = await get_db()
    try:
        yield db
    finally:
        await db.close()


async def probe_database() -> None:
    """Run a trivial query; raises when the database does not answer."""
    async with get_connection() as db:
        await db.execute("SELECT 1")
