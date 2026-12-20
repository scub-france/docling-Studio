"""SQLite adapter for the conversation kept with an analysis (#462).

What an answer showed is stored as JSON. It is read back key by key, with a
default for each: a row written by another version of the application, with
a field more or a field less, is still a message. A row that cannot be read
at all is skipped with a warning, never an error for the reader.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from domain.access_context import require_current_scope
from domain.ask import (
    MAX_THREAD_TURNS,
    AskCandidate,
    AskCitation,
    AskHistoryEntry,
    AskMark,
    AskMessage,
    AskRead,
    AskScope,
    AskSources,
)
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

logger = logging.getLogger(__name__)

_INSERT = """INSERT INTO ask_messages
    (id, thread_id, position, role, content, scope_json, level, found, confidence,
     section_count, unreadable_sections, candidates_json, reads_json, citations_json,
     sources_json, applied_sequence, model_id, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""

# A turn is a question and its answer.
_MESSAGES_KEPT = 2 * MAX_THREAD_TURNS


def _dump(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def _dump_all(items: tuple[Any, ...]) -> str:
    return json.dumps([asdict(item) for item in items], ensure_ascii=False)


def _load_list(value: str | None) -> list[dict[str, Any]]:
    loaded = json.loads(value) if value else []
    return [item for item in loaded if isinstance(item, dict)] if isinstance(loaded, list) else []


def _load_object(value: str | None) -> dict[str, Any] | None:
    loaded = json.loads(value) if value else None
    return loaded if isinstance(loaded, dict) else None


def _to_scope(data: dict[str, Any] | None) -> AskScope | None:
    if not data or not data.get("ref"):
        return None
    return AskScope(ref=data["ref"], title=data.get("title", ""))


def _to_candidate(data: dict[str, Any]) -> AskCandidate:
    return AskCandidate(
        rank=data.get("rank", 0),
        ref=data.get("ref", ""),
        title=data.get("title", ""),
        breadcrumb=data.get("breadcrumb", ""),
        page_start=data.get("page_start", 1),
        page_end=data.get("page_end", 1),
        est_tokens=data.get("est_tokens", 0),
        score=data.get("score", 0.0),
        read=bool(data.get("read", False)),
        snippet=data.get("snippet", ""),
    )


def _to_read(data: dict[str, Any]) -> AskRead:
    return AskRead(
        ref=data.get("ref", ""),
        title=data.get("title", ""),
        page_start=data.get("page_start", 1),
        page_end=data.get("page_end", 1),
        tokens=data.get("tokens", 0),
        element_refs=tuple(data.get("element_refs") or ()),
    )


def _to_marks(items: Any) -> tuple[AskMark, ...]:
    """The lines of a quote; one without its page or its box is no line."""
    return tuple(
        AskMark(page=item["page"], rect=tuple(item["rect"]))
        for item in items or ()
        if isinstance(item, dict) and "page" in item and len(item.get("rect") or ()) == 4
    )


def _to_citation(data: dict[str, Any]) -> AskCitation:
    bbox = data.get("bbox")
    return AskCitation(
        n=data.get("n", 0),
        ref=data.get("ref", ""),
        label=data.get("label", ""),
        section_ref=data.get("section_ref", ""),
        section_title=data.get("section_title", ""),
        page=data.get("page"),
        bbox=tuple(bbox) if bbox else None,
        quote=data.get("quote", ""),
        verified=bool(data.get("verified", False)),
        marks=_to_marks(data.get("marks")),
    )


def _to_sources(data: dict[str, Any] | None) -> AskSources | None:
    if not data:
        return None
    return AskSources(
        sections_read=data.get("sections_read", 0),
        sections_total=data.get("sections_total", 0),
        tokens_read=data.get("tokens_read", 0),
        tokens_total=data.get("tokens_total", 0),
        percent=data.get("percent", 0),
    )


def _to_message(row) -> AskMessage:
    return AskMessage(
        id=row["id"],
        role=row["role"],
        content=row["content"],
        created_at=require_iso(row["created_at"]),
        scope=_to_scope(_load_object(row["scope_json"])),
        level=row["level"],
        found=None if row["found"] is None else bool(row["found"]),
        confidence=row["confidence"],
        section_count=row["section_count"],
        unreadable_sections=row["unreadable_sections"] or 0,
        candidates=tuple(_to_candidate(c) for c in _load_list(row["candidates_json"])),
        reads=tuple(_to_read(r) for r in _load_list(row["reads_json"])),
        citations=tuple(_to_citation(c) for c in _load_list(row["citations_json"])),
        sources=_to_sources(_load_object(row["sources_json"])),
        model_id=row["model_id"],
        applied_sequence=row["applied_sequence"],
    )


def _read_message(row) -> AskMessage | None:
    """The message of a row, or None with a warning when it cannot be read:
    one damaged row must not hide the conversation around it."""
    try:
        return _to_message(row)
    except (ValueError, TypeError, KeyError, AttributeError):
        logger.warning("Skipped an Ask message that cannot be read: %s", row["id"], exc_info=True)
        return None


def _read_entry(row) -> AskHistoryEntry | None:
    try:
        scope = _to_scope(_load_object(row["scope_json"]))
    except (ValueError, TypeError, KeyError, AttributeError):
        logger.warning("Skipped an Ask message that cannot be read: %s", row["id"], exc_info=True)
        return None
    return AskHistoryEntry(
        role=row["role"], content=row["content"], scope=scope, level=row["level"]
    )


def _to_row(message: AskMessage, thread_id: str, position: int) -> tuple:
    answered = message.role == "assistant"
    return (
        message.id,
        thread_id,
        position,
        message.role,
        message.content,
        _dump(asdict(message.scope)) if message.scope else None,
        message.level,
        None if message.found is None else int(message.found),
        message.confidence,
        message.section_count,
        message.unreadable_sections,
        _dump_all(message.candidates) if answered else None,
        _dump_all(message.reads) if answered else None,
        _dump_all(message.citations) if answered else None,
        _dump(asdict(message.sources)) if message.sources else None,
        message.applied_sequence,
        message.model_id,
        str(message.created_at),
    )


class SqliteAskThreadRepository:
    """SQLite implementation of the `AskThreadRepository` port."""

    async def open_thread(self, analysis_id: str) -> str | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            await db.execute(
                f"""INSERT OR IGNORE INTO ask_threads
                       (id, analysis_id, org_id, user_id, created_at)
                   SELECT ?, ?, ?, ?, ?
                   WHERE EXISTS (
                       SELECT 1 FROM analysis_jobs aj
                       JOIN documents d ON d.id = aj.document_id
                       WHERE aj.id = ? AND aj.org_id = ? AND {access_sql}
                   )""",
                (
                    uuid.uuid4().hex,
                    analysis_id,
                    scope.org_id,
                    scope.user_id,
                    str(datetime.now(UTC)),
                    analysis_id,
                    scope.org_id,
                    *access_params,
                ),
            )
            cursor = await db.execute(
                f"""SELECT t.id FROM ask_threads t
                   JOIN analysis_jobs aj ON aj.id = t.analysis_id
                   JOIN documents d ON d.id = aj.document_id
                   WHERE t.analysis_id = ? AND t.org_id = ? AND t.user_id = ?
                     AND aj.org_id = ? AND {access_sql}""",
                (analysis_id, scope.org_id, scope.user_id, scope.org_id, *access_params),
            )
            row = await cursor.fetchone()
            await db.commit()
            return row["id"] if row else None

    async def list_recent(self, analysis_id: str, limit: int) -> list[AskHistoryEntry]:
        scope = require_current_scope()
        if limit <= 0:
            return []
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            # Four small columns of the last rows: an answer's candidates,
            # reads and citations stay where they are.
            cursor = await db.execute(
                f"""SELECT m.id, m.role, m.content, m.scope_json, m.level
                   FROM ask_messages m
                   JOIN ask_threads t ON t.id = m.thread_id
                   JOIN analysis_jobs aj ON aj.id = t.analysis_id
                   JOIN documents d ON d.id = aj.document_id
                   WHERE t.analysis_id = ? AND t.org_id = ? AND t.user_id = ?
                     AND aj.org_id = ? AND {access_sql}
                   ORDER BY m.position DESC LIMIT ?""",
                (analysis_id, scope.org_id, scope.user_id, scope.org_id, *access_params, limit),
            )
            rows = list(await cursor.fetchall())
        entries = (_read_entry(row) for row in reversed(rows))
        return [entry for entry in entries if entry is not None]

    async def list_messages(self, analysis_id: str) -> list[AskMessage]:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT m.* FROM ask_messages m
                   JOIN ask_threads t ON t.id = m.thread_id
                   JOIN analysis_jobs aj ON aj.id = t.analysis_id
                   JOIN documents d ON d.id = aj.document_id
                   WHERE t.analysis_id = ? AND t.org_id = ? AND t.user_id = ?
                     AND aj.org_id = ? AND {access_sql}
                   ORDER BY m.position""",
                (analysis_id, scope.org_id, scope.user_id, scope.org_id, *access_params),
            )
            messages = (_read_message(row) for row in await cursor.fetchall())
            return [message for message in messages if message is not None]

    async def append(self, thread_id: str, messages: list[AskMessage]) -> bool:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            # One writer at a time: the position read and the rows written
            # under it must not interleave with another turn's.
            await db.execute("BEGIN IMMEDIATE")
            try:
                cursor = await db.execute(
                    f"""SELECT t.id, COALESCE(MAX(m.position), 0) AS last
                       FROM ask_threads t
                       JOIN analysis_jobs aj ON aj.id = t.analysis_id
                       JOIN documents d ON d.id = aj.document_id
                       LEFT JOIN ask_messages m ON m.thread_id = t.id
                       WHERE t.id = ? AND t.org_id = ? AND t.user_id = ?
                         AND aj.org_id = ? AND {access_sql}
                       GROUP BY t.id""",
                    (thread_id, scope.org_id, scope.user_id, scope.org_id, *access_params),
                )
                row = await cursor.fetchone()
                if row is None:
                    # Cleared, outside scope, or gone with its analysis, while the turn ran.
                    await db.rollback()
                    return False
                if not messages:
                    await db.rollback()
                    return True
                last = row["last"] + len(messages)
                await db.executemany(
                    _INSERT,
                    [
                        _to_row(message, thread_id, row["last"] + offset)
                        for offset, message in enumerate(messages, start=1)
                    ],
                )
                await db.execute(
                    "DELETE FROM ask_messages WHERE thread_id = ? AND position <= ?",
                    (thread_id, last - _MESSAGES_KEPT),
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
            return True

    async def clear(self, analysis_id: str) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            # The messages go with their thread (ON DELETE CASCADE).
            await db.execute(
                f"""DELETE FROM ask_threads
                   WHERE analysis_id = ? AND org_id = ? AND user_id = ?
                     AND EXISTS (
                         SELECT 1 FROM analysis_jobs aj
                         JOIN documents d ON d.id = aj.document_id
                         WHERE aj.id = ask_threads.analysis_id
                           AND aj.org_id = ? AND {access_sql}
                     )""",
                (analysis_id, scope.org_id, scope.user_id, scope.org_id, *access_params),
            )
            await db.commit()
