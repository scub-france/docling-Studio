"""Tables of the Chat tab (#483) and of what it reads in the library.

Appended to the schema of `persistence/database.py`. Every table here is new
to 0.7.6, so `CREATE TABLE IF NOT EXISTS` on boot is the whole upgrade.
"""

from __future__ import annotations

CHAT_SCHEMA = """
-- Tags on documents (#485): one row per tag on a document, gone with the
-- document. `tag_key` is the label folded by `domain.tags.normalise_tag`;
-- every row of a key holds the label first typed for it.
CREATE TABLE IF NOT EXISTS document_tags (
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tag_key     TEXT NOT NULL,
    label       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (document_id, tag_key)
);
CREATE INDEX IF NOT EXISTS idx_document_tags_key ON document_tags(tag_key);
"""

# Document cards (#486): what Chat ranks to choose which documents to read.
# One row per analysis, gone with it; built from the parse at
# `applied_sequence` by version `builder_version` of `domain.document_card`.
CHAT_SCHEMA += """
CREATE TABLE IF NOT EXISTS document_cards (
    analysis_id         TEXT PRIMARY KEY REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    document_id         TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    applied_sequence    INTEGER NOT NULL,
    builder_version     INTEGER NOT NULL,
    title               TEXT NOT NULL,
    passage             TEXT NOT NULL,
    page_count          INTEGER,
    section_count       INTEGER NOT NULL,
    est_tokens          INTEGER NOT NULL,
    unreadable_sections INTEGER NOT NULL DEFAULT 0,
    built_at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_document_cards_document ON document_cards(document_id);
"""
