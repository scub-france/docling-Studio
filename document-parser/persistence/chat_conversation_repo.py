"""SQLite adapter for the chat conversations (#487)."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import TYPE_CHECKING

from domain.chat import Conversation, ConversationSummary
from persistence.chat_turn_codec import load_labels, load_perimeter
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

if TYPE_CHECKING:
    from datetime import datetime

# A conversation with how many turns it holds and the one that runs, if any.
_SUMMARIES = """
SELECT c.*,
       (SELECT COUNT(*) FROM chat_turns t WHERE t.conversation_id = c.id) AS turn_count,
       (SELECT t.id FROM chat_turns t
         WHERE t.conversation_id = c.id AND t.status = 'running') AS running_turn_id
  FROM chat_conversations c
"""


def write_time(moment: datetime) -> str:
    """A moment as its column holds it: one fixed form, so that the text
    sorts as the time does."""
    return moment.isoformat(timespec="microseconds")


def to_conversation(row) -> Conversation:
    return Conversation(
        id=row["id"],
        title=row["title"],
        perimeter=load_perimeter(row["perimeter_json"]),
        labels=load_labels(row["labels_json"]),
        created_at=require_iso(row["created_at"]),
        updated_at=require_iso(row["updated_at"]),
    )


class SqliteConversationRepository:
    """SQLite implementation of the `ConversationRepository` port."""

    async def create(self, conversation: Conversation) -> None:
        async with get_connection() as db:
            await db.execute(
                """INSERT INTO chat_conversations
                   (id, title, perimeter_json, labels_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    conversation.id,
                    conversation.title,
                    json.dumps(asdict(conversation.perimeter)),
                    json.dumps(conversation.labels),
                    write_time(conversation.created_at),
                    write_time(conversation.updated_at),
                ),
            )
            await db.commit()

    async def find(self, conversation_id: str) -> Conversation | None:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM chat_conversations WHERE id = ?", (conversation_id,)
            )
            row = await cursor.fetchone()
            return to_conversation(row) if row else None

    async def list_recent(
        self, limit: int, before: datetime | None, before_id: str | None = None
    ) -> list[ConversationSummary]:
        latest = write_time(before) if before else None
        async with get_connection() as db:
            cursor = await db.execute(
                _SUMMARIES
                + """WHERE ? IS NULL OR c.updated_at < ?
                        OR (c.updated_at = ? AND ? IS NOT NULL AND c.id < ?)
                     ORDER BY c.updated_at DESC, c.id DESC LIMIT ?""",
                (latest, latest, latest, before_id, before_id, limit),
            )
            return [
                ConversationSummary(
                    conversation=to_conversation(row),
                    turn_count=row["turn_count"],
                    running_turn_id=row["running_turn_id"],
                )
                for row in await cursor.fetchall()
            ]

    async def save(self, conversation: Conversation) -> None:
        async with get_connection() as db:
            await db.execute(
                """UPDATE chat_conversations
                      SET title = ?, perimeter_json = ?, updated_at = ?
                    WHERE id = ?""",
                (
                    conversation.title,
                    json.dumps(asdict(conversation.perimeter)),
                    write_time(conversation.updated_at),
                    conversation.id,
                ),
            )
            await db.commit()

    async def delete(self, conversation_id: str) -> None:
        async with get_connection() as db:
            await db.execute("DELETE FROM chat_conversations WHERE id = ?", (conversation_id,))
            await db.commit()
