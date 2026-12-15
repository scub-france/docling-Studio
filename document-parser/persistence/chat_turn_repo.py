"""SQLite adapter for the turns of the chat conversations (#487).

A turn is written twice: when its question is accepted (`start`: a row,
`running`) and when it ends (`finish`: how, and what it showed). Between the
two the row says only that it runs; what it has shown so far is with whoever
runs it.

What a turn showed is one JSON value, `view_json`. Its answer and the
question as it was understood are columns too, so that the history a model
is given back is read without opening a view.

`recheck_json` is written apart, and after the turn ended (#493): what
looking for its passages again found. It never rewrites what the turn showed.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

from domain.ask import AskHistoryEntry
from domain.chat import (
    MAX_TURNS,
    Admission,
    ChatTurn,
    ConversationFullError,
    ConversationNotFoundError,
    QuestionInvalidError,
    TurnRunningError,
)
from persistence.chat_conversation_repo import write_time
from persistence.chat_proof_codec import dump_rechecks
from persistence.chat_turn_codec import (
    dump,
    dump_pins,
    load_durations,
    load_failure,
    load_labels,
    load_snapshot,
    load_turn_rechecks,
    load_view,
)
from persistence.database import get_connection
from persistence.iso_datetime import parse_iso, require_iso

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    import aiosqlite

    from domain.chat import Conversation
    from domain.proof import Rechecked

# What a conversation holds, read before a turn is added to it.
_STANDING = """
SELECT COUNT(*) AS turns,
       COALESCE(MAX(position), 0) AS last_position,
       MAX(CASE WHEN status = 'running' THEN id END) AS running_id
  FROM chat_turns WHERE conversation_id = ?
"""


def _to_turn(row) -> ChatTurn:
    return ChatTurn(
        id=row["id"],
        conversation_id=row["conversation_id"],
        question=row["question"],
        level=row["level"],
        perimeter=load_snapshot(row["perimeter_json"]),
        created_at=require_iso(row["created_at"]),
        position=row["position"],
        model_id=row["model_id"],
        status=row["status"],
        view=load_view(row["view_json"]),
        failure=load_failure(row["failure_json"]),
        durations=load_durations(row["durations_json"]),
        finished_at=parse_iso(row["finished_at"]),
        rechecks=load_turn_rechecks(row["recheck_json"]),
    )


async def _find(db: aiosqlite.Connection, turn_id: str) -> ChatTurn | None:
    cursor = await db.execute("SELECT * FROM chat_turns WHERE id = ?", (turn_id,))
    row = await cursor.fetchone()
    return _to_turn(row) if row else None


async def _require_room(db: aiosqlite.Connection, conversation_id: str) -> int:
    """The position of the conversation's next turn, or why it takes none."""
    cursor = await db.execute("SELECT 1 FROM chat_conversations WHERE id = ?", (conversation_id,))
    if await cursor.fetchone() is None:
        raise ConversationNotFoundError(f"Conversation not found: {conversation_id}")
    standing = await (await db.execute(_STANDING, (conversation_id,))).fetchone()
    if standing["running_id"] is not None:
        raise TurnRunningError(standing["running_id"])
    if standing["turns"] >= MAX_TURNS:
        raise ConversationFullError(f"A conversation holds at most {MAX_TURNS} turns")
    return standing["last_position"] + 1


async def _record_question(db: aiosqlite.Connection, conversation: Conversation) -> None:
    """What a question changes of its conversation, and nothing else: its
    title, only where it has none yet, and when it changed. The rest may
    have changed since `conversation` was read: a rename, the labels a turn
    that just ended gave."""
    await db.execute(
        """UPDATE chat_conversations
              SET title = CASE WHEN title = '' THEN ? ELSE title END, updated_at = ?
            WHERE id = ?""",
        (conversation.title, write_time(conversation.updated_at), conversation.id),
    )


async def _admit(db: aiosqlite.Connection, turn: ChatTurn, conversation: Conversation) -> Admission:
    existing = await _find(db, turn.id)
    if existing is not None:
        if existing.conversation_id != turn.conversation_id:
            raise QuestionInvalidError("This turn id is a turn of another conversation")
        return Admission(existing, created=False)
    started = replace(turn, position=await _require_room(db, turn.conversation_id))
    await db.execute(
        """INSERT INTO chat_turns
           (id, conversation_id, position, status, level, question, perimeter_json, model_id,
            created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            started.id,
            started.conversation_id,
            started.position,
            started.status,
            started.level,
            started.question,
            dump(started.perimeter),
            started.model_id,
            write_time(started.created_at),
        ),
    )
    await _record_question(db, conversation)
    return Admission(started, created=True)


async def _keep_labels(db: aiosqlite.Connection, turn: ChatTurn) -> None:
    """Add the labels the turn gave documents to those of its conversation."""
    if not turn.labels:
        return
    cursor = await db.execute(
        "SELECT labels_json FROM chat_conversations WHERE id = ?", (turn.conversation_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        return
    await db.execute(
        "UPDATE chat_conversations SET labels_json = ? WHERE id = ?",
        (json.dumps(load_labels(row["labels_json"]) | turn.labels), turn.conversation_id),
    )


class SqliteChatTurnRepository:
    """SQLite implementation of the `ChatTurnRepository` port."""

    async def start(self, turn: ChatTurn, conversation: Conversation) -> Admission:
        async with get_connection() as db:
            # The write lock from the first read on: two questions arriving
            # together are admitted one after the other.
            await db.execute("BEGIN IMMEDIATE")
            try:
                admission = await _admit(db, turn, conversation)
            except BaseException:
                await db.rollback()
                raise
            await db.commit()
            return admission

    async def finish(self, turn: ChatTurn) -> bool:
        async with get_connection() as db:
            cursor = await db.execute(
                """UPDATE chat_turns
                      SET status = ?, found = ?, answer = ?, standalone = ?, view_json = ?,
                          pins_json = ?, failure_json = ?, durations_json = ?, finished_at = ?
                    WHERE id = ? AND status = 'running'""",
                (
                    turn.status,
                    turn.view.found,
                    turn.view.answer,
                    turn.view.standalone,
                    dump(turn.view),
                    dump_pins(turn.pins),
                    dump(turn.failure) if turn.failure else None,
                    dump(turn.durations) if turn.durations else None,
                    write_time(turn.finished_at) if turn.finished_at else None,
                    turn.id,
                ),
            )
            stored = cursor.rowcount == 1
            if stored:
                await _keep_labels(db, turn)
            await db.commit()
            return stored

    async def find(self, turn_id: str) -> ChatTurn | None:
        async with get_connection() as db:
            return await _find(db, turn_id)

    async def find_running_id(self, conversation_id: str) -> str | None:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT id FROM chat_turns WHERE conversation_id = ? AND status = 'running'",
                (conversation_id,),
            )
            row = await cursor.fetchone()
            return row["id"] if row else None

    async def find_last_completed(self, conversation_id: str) -> ChatTurn | None:
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT * FROM chat_turns
                    WHERE conversation_id = ? AND status = 'completed'
                    ORDER BY position DESC LIMIT 1""",
                (conversation_id,),
            )
            row = await cursor.fetchone()
            return _to_turn(row) if row else None

    async def list_for_conversation(self, conversation_id: str) -> list[ChatTurn]:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM chat_turns WHERE conversation_id = ? ORDER BY position",
                (conversation_id,),
            )
            return [_to_turn(row) for row in await cursor.fetchall()]

    async def list_history(self, conversation_id: str, turns: int) -> list[AskHistoryEntry]:
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT question, answer FROM chat_turns
                    WHERE conversation_id = ? AND status = 'completed' AND level = 'answer'
                    ORDER BY position DESC LIMIT ?""",
                (conversation_id, turns),
            )
            rows = list(await cursor.fetchall())
        return [
            entry
            for row in reversed(rows)
            for entry in (
                AskHistoryEntry("user", row["question"], level="answer"),
                AskHistoryEntry("assistant", row["answer"], level="answer"),
            )
        ]

    async def interrupt_running(self, at: datetime) -> int:
        async with get_connection() as db:
            cursor = await db.execute(
                """UPDATE chat_turns SET status = 'interrupted', finished_at = ?
                    WHERE status = 'running'""",
                (write_time(at),),
            )
            await db.commit()
            return cursor.rowcount

    async def interrupt(self, turn_id: str, at: datetime) -> None:
        async with get_connection() as db:
            await db.execute(
                """UPDATE chat_turns SET status = 'interrupted', finished_at = ?
                    WHERE id = ? AND status = 'running'""",
                (write_time(at), turn_id),
            )
            await db.commit()

    async def save_recheck(self, turn_id: str, rechecks: Mapping[int, Rechecked]) -> None:
        async with get_connection() as db:
            await db.execute(
                "UPDATE chat_turns SET recheck_json = ? WHERE id = ?",
                (dump_rechecks(rechecks), turn_id),
            )
            await db.commit()
