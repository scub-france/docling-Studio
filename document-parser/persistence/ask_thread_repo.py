"""SQLite adapter for the conversation kept with an analysis (#462)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from domain.ask import (
    AskCandidate,
    AskCitation,
    AskMark,
    AskMessage,
    AskRead,
    AskScope,
    AskSources,
)
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

_INSERT = """INSERT INTO ask_messages
    (id, thread_id, position, role, content, scope_json, level, found, confidence,
     section_count, candidates_json, reads_json, citations_json, sources_json,
     applied_sequence, model_id, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


def _dump(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def _dump_all(items: tuple[Any, ...]) -> str:
    return json.dumps([asdict(item) for item in items], ensure_ascii=False)


def _to_citation(data: dict[str, Any]) -> AskCitation:
    marks = tuple(AskMark(page=m["page"], rect=tuple(m["rect"])) for m in data.pop("marks", []))
    bbox = data.pop("bbox", None)
    return AskCitation(**data, bbox=tuple(bbox) if bbox else None, marks=marks)


def _to_read(data: dict[str, Any]) -> AskRead:
    refs = tuple(data.pop("element_refs", []))
    return AskRead(**data, element_refs=refs)


def _to_message(row) -> AskMessage:
    scope = json.loads(row["scope_json"]) if row["scope_json"] else None
    sources = json.loads(row["sources_json"]) if row["sources_json"] else None
    return AskMessage(
        id=row["id"],
        role=row["role"],
        content=row["content"],
        created_at=require_iso(row["created_at"]),
        scope=AskScope(**scope) if scope else None,
        level=row["level"],
        found=None if row["found"] is None else bool(row["found"]),
        confidence=row["confidence"],
        section_count=row["section_count"],
        candidates=tuple(AskCandidate(**c) for c in json.loads(row["candidates_json"] or "[]")),
        reads=tuple(_to_read(r) for r in json.loads(row["reads_json"] or "[]")),
        citations=tuple(_to_citation(c) for c in json.loads(row["citations_json"] or "[]")),
        sources=AskSources(**sources) if sources else None,
        model_id=row["model_id"],
        applied_sequence=row["applied_sequence"],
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

    async def list_messages(self, analysis_id: str) -> list[AskMessage]:
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT m.* FROM ask_messages m
                   JOIN ask_threads t ON t.id = m.thread_id
                   WHERE t.analysis_id = ? ORDER BY m.position""",
                (analysis_id,),
            )
            return [_to_message(row) for row in await cursor.fetchall()]

    async def append(self, analysis_id: str, messages: list[AskMessage]) -> None:
        if not messages:
            return
        async with get_connection() as db:
            await db.execute(
                "INSERT OR IGNORE INTO ask_threads (id, analysis_id, created_at) VALUES (?, ?, ?)",
                (uuid.uuid4().hex, analysis_id, str(datetime.now(UTC))),
            )
            cursor = await db.execute(
                """SELECT t.id AS thread_id, COALESCE(MAX(m.position), 0) AS last
                   FROM ask_threads t LEFT JOIN ask_messages m ON m.thread_id = t.id
                   WHERE t.analysis_id = ? GROUP BY t.id""",
                (analysis_id,),
            )
            row = await cursor.fetchone()
            await db.executemany(
                _INSERT,
                [
                    _to_row(message, row["thread_id"], row["last"] + offset)
                    for offset, message in enumerate(messages, start=1)
                ],
            )
            await db.commit()

    async def clear(self, analysis_id: str) -> None:
        async with get_connection() as db:
            # The messages go with their thread (ON DELETE CASCADE).
            await db.execute("DELETE FROM ask_threads WHERE analysis_id = ?", (analysis_id,))
            await db.commit()
