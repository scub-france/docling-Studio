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


# Conversations and their turns (#487). Appended to `CHAT_SCHEMA` below.
#
# A turn is one row from the instant its question is accepted: `running`,
# then how it ended and what it showed. Its id is made by the client, which
# is what makes asking twice the same as asking once. The partial index
# keeps a conversation to one running turn whatever arrives together.
# Nothing here points at a document or an analysis: a conversation outlives
# what it read, and a turn keeps what it showed as it showed it.
# `chat_turns` is created with every column of the design (chat-tab.md §8.1),
# so that the table is never altered: `standalone`, `answer`, `model_id`,
# `ranker_id` and `recheck_json` are written from the answer level on.
_CONVERSATIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_conversations (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    perimeter_json TEXT NOT NULL,
    labels_json    TEXT NOT NULL DEFAULT '{}',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_conversations_updated
    ON chat_conversations(updated_at DESC);

CREATE TABLE IF NOT EXISTS chat_turns (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES chat_conversations(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL,
    status          TEXT NOT NULL
                    CHECK (status IN ('running','completed','failed','cancelled','interrupted')),
    level           TEXT NOT NULL CHECK (level IN ('find','answer')),
    question        TEXT NOT NULL,
    standalone      TEXT,
    found           INTEGER,
    answer          TEXT NOT NULL DEFAULT '',
    perimeter_json  TEXT NOT NULL,
    view_json       TEXT,
    pins_json       TEXT,
    recheck_json    TEXT,
    failure_json    TEXT,
    model_id        TEXT,
    ranker_id       TEXT,
    contract        INTEGER NOT NULL DEFAULT 1,
    durations_json  TEXT,
    created_at      TEXT NOT NULL,
    finished_at     TEXT,
    UNIQUE (conversation_id, position)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_turns_one_running
    ON chat_turns(conversation_id) WHERE status = 'running';
"""
CHAT_SCHEMA += _CONVERSATIONS_SCHEMA
