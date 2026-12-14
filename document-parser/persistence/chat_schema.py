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
