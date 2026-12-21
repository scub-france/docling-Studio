"""SQLite adapter for durable analysis edit streams and their cache."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope
from domain.analysis_editing import (
    STORED_SEQUENCE_CONFLICT,
    EditCommand,
    EditedAnalysisCache,
    EditStream,
    ExpectedHeadRevision,
    StoredEditCommand,
    check_expected_head,
    check_expected_sequence,
    hash_command,
    serialize_command_payload,
)
from persistence.access_sql import document_read_access_sql
from persistence.database import get_connection
from persistence.iso_datetime import require_iso

if TYPE_CHECKING:
    from domain.authorization import AccessScope


def _to_stream(row) -> EditStream:
    return EditStream(
        analysis_id=row["analysis_id"],
        base_document_hash=row["base_document_hash"],
        engine_version=row["engine_version"],
        created_at=require_iso(row["created_at"]),
    )


def _to_stored_command(row) -> StoredEditCommand:
    return StoredEditCommand(
        id=row["id"],
        analysis_id=row["analysis_id"],
        sequence=row["sequence"],
        command=EditCommand(
            command_type=row["command_type"],
            payload=json.loads(row["payload_json"]),
            command_version=row["command_version"],
        ),
        command_hash=row["command_hash"],
        created_at=require_iso(row["created_at"]),
        created_by_user_id=row["created_by_user_id"],
        created_by_name=row["created_by_name"],
    )


def _to_cache(row) -> EditedAnalysisCache:
    return EditedAnalysisCache(
        analysis_id=row["analysis_id"],
        applied_through_sequence=row["applied_through_sequence"],
        document_json=row["document_json"],
        content_markdown=row["content_markdown"],
        content_html=row["content_html"],
        pages_json=row["pages_json"],
        editor_model_json=row["editor_model_json"],
        command_stream_hash=row["command_stream_hash"],
        result_hash=row["result_hash"],
        updated_at=require_iso(row["updated_at"]),
    )


_CACHE_UPSERT = """INSERT INTO edited_analysis_cache
    (analysis_id, applied_through_sequence, document_json, content_markdown,
     content_html, pages_json, editor_model_json, command_stream_hash,
     result_hash, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(analysis_id) DO UPDATE SET
      applied_through_sequence=excluded.applied_through_sequence,
      document_json=excluded.document_json,
      content_markdown=excluded.content_markdown,
      content_html=excluded.content_html,
      pages_json=excluded.pages_json,
      editor_model_json=excluded.editor_model_json,
      command_stream_hash=excluded.command_stream_hash,
      result_hash=excluded.result_hash,
      updated_at=excluded.updated_at"""


def _to_cache_params(cache: EditedAnalysisCache) -> tuple:
    return (
        cache.analysis_id,
        cache.applied_through_sequence,
        cache.document_json,
        cache.content_markdown,
        cache.content_html,
        cache.pages_json,
        cache.editor_model_json,
        cache.command_stream_hash,
        cache.result_hash,
        str(cache.updated_at),
    )


async def _read_chain_tip(
    db, analysis_id: str, *, scope: AccessScope
) -> tuple[int, str, str | None]:
    """The last stored sequence, hash, and ID of a stream visible to `scope`: (0, "", None) when empty."""
    access_sql, access_params = document_read_access_sql("d", scope)
    cursor = await db.execute(
        f"""SELECT c.id, c.sequence, c.command_hash
           FROM analysis_edit_commands c
           WHERE c.analysis_id = ?
             AND EXISTS (
                 SELECT 1 FROM analysis_jobs aj
                 JOIN documents d ON d.id = aj.document_id
                 WHERE aj.id = c.analysis_id AND aj.org_id = ? AND {access_sql}
             )
           ORDER BY c.sequence DESC LIMIT 1""",
        (analysis_id, scope.org_id, *access_params),
    )
    last = await cursor.fetchone()
    actual_sequence = int(last["sequence"]) if last else 0
    previous_hash = last["command_hash"] if last else ""
    head_edit_id = str(last["id"]) if last else None
    return actual_sequence, previous_hash, head_edit_id


def _chain_commands(
    analysis_id: str,
    commands: list[EditCommand],
    actual_sequence: int,
    previous_hash: str,
    *,
    created_by_user_id: str | None = None,
    created_by_name: str | None = None,
) -> tuple[list[tuple], list[StoredEditCommand]]:
    """Number and hash-chain `commands` after the tip: insert rows and stored records."""
    saved: list[StoredEditCommand] = []
    rows: list[tuple] = []
    for offset, command in enumerate(commands, start=1):
        sequence = actual_sequence + offset
        command_hash = hash_command(previous_hash, sequence, command)
        record_id = uuid.uuid4().hex
        created = datetime.now(UTC)
        rows.append(
            (
                record_id,
                analysis_id,
                sequence,
                command.command_version,
                command.command_type,
                serialize_command_payload(command.payload),
                previous_hash or None,
                command_hash,
                str(created),
                created_by_user_id,
                created_by_name,
            )
        )
        saved.append(
            StoredEditCommand(
                record_id,
                analysis_id,
                sequence,
                command,
                command_hash,
                created,
                created_by_user_id=created_by_user_id,
                created_by_name=created_by_name,
            )
        )
        previous_hash = command_hash
    return rows, saved


class SqliteAnalysisEditRepository:
    """One transaction owns command sequencing and cache replacement."""

    async def find_stream(self, analysis_id: str) -> EditStream | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT s.* FROM analysis_edit_streams s
                   WHERE s.analysis_id = ?
                     AND EXISTS (
                         SELECT 1 FROM analysis_jobs aj
                         JOIN documents d ON d.id = aj.document_id
                         WHERE aj.id = s.analysis_id AND aj.org_id = ? AND {access_sql}
                     )""",
                (analysis_id, scope.org_id, *access_params),
            )
            row = await cursor.fetchone()
            return _to_stream(row) if row else None

    async def create_stream(self, stream: EditStream) -> None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            await db.execute(
                f"""INSERT OR IGNORE INTO analysis_edit_streams
                   (analysis_id, base_document_hash, engine_version, created_at)
                   SELECT ?, ?, ?, ?
                   WHERE EXISTS (
                       SELECT 1 FROM analysis_jobs aj
                       JOIN documents d ON d.id = aj.document_id
                       WHERE aj.id = ? AND aj.org_id = ? AND {access_sql}
                   )""",
                (
                    stream.analysis_id,
                    stream.base_document_hash,
                    stream.engine_version,
                    str(stream.created_at),
                    stream.analysis_id,
                    scope.org_id,
                    *access_params,
                ),
            )
            await db.commit()

    async def list_commands(self, analysis_id: str) -> list[StoredEditCommand]:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT c.* FROM analysis_edit_commands c
                   WHERE c.analysis_id = ?
                     AND EXISTS (
                         SELECT 1 FROM analysis_jobs aj
                         JOIN documents d ON d.id = aj.document_id
                         WHERE aj.id = c.analysis_id AND aj.org_id = ? AND {access_sql}
                     )
                   ORDER BY c.sequence""",
                (analysis_id, scope.org_id, *access_params),
            )
            return [_to_stored_command(row) for row in await cursor.fetchall()]

    async def find_last_sequence(self, analysis_id: str) -> int:
        """The sequence of the last stored command visible to the active scope, 0 for empty."""
        scope = require_current_scope()
        async with get_connection() as db:
            sequence, _, _ = await _read_chain_tip(db, analysis_id, scope=scope)
            return sequence

    async def find_cache(self, analysis_id: str) -> EditedAnalysisCache | None:
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT c.* FROM edited_analysis_cache c
                   WHERE c.analysis_id = ?
                     AND EXISTS (
                         SELECT 1 FROM analysis_jobs aj
                         JOIN documents d ON d.id = aj.document_id
                         WHERE aj.id = c.analysis_id AND aj.org_id = ? AND {access_sql}
                     )""",
                (analysis_id, scope.org_id, *access_params),
            )
            row = await cursor.fetchone()
            return _to_cache(row) if row else None

    async def save_commands_and_cache(
        self,
        *,
        stream: EditStream,
        commands: list[EditCommand],
        expected_sequence: int,
        cache: EditedAnalysisCache,
        expected_head: ExpectedHeadRevision | None = None,
    ) -> list[StoredEditCommand]:
        """Append commands and replace the cache under one write lock within the active scope."""
        scope = require_current_scope()
        access_sql, access_params = document_read_access_sql("d", scope)
        if cache.analysis_id != stream.analysis_id:
            raise ValueError("Cache and stream must belong to the same analysis")
        async with get_connection() as db:
            try:
                await db.execute("BEGIN IMMEDIATE")
                cursor = await db.execute(
                    f"""SELECT 1 FROM analysis_jobs aj
                        JOIN documents d ON d.id = aj.document_id
                        WHERE aj.id = ? AND aj.org_id = ? AND {access_sql}""",
                    (stream.analysis_id, scope.org_id, *access_params),
                )
                if await cursor.fetchone() is None:
                    await db.rollback()
                    return []
                actual_sequence, previous_hash, actual_head_edit_id = await _read_chain_tip(
                    db, stream.analysis_id, scope=scope
                )
                check_expected_head(
                    expected_head,
                    actual_head_edit_id,
                    expected_sequence=expected_sequence,
                    actual_sequence=actual_sequence,
                )
                check_expected_sequence(
                    expected_sequence, actual_sequence, STORED_SEQUENCE_CONFLICT
                )
                created_by_user_id = (
                    None
                    if scope.user_id == "system" and scope.auth_mode == "disabled"
                    else scope.user_id
                )
                rows, saved = _chain_commands(
                    stream.analysis_id,
                    commands,
                    actual_sequence,
                    previous_hash,
                    created_by_user_id=created_by_user_id,
                    created_by_name=scope.actor_name,
                )
                # One statement for the whole batch, still inside BEGIN IMMEDIATE.
                await db.executemany(
                    """INSERT INTO analysis_edit_commands
                       (id, analysis_id, sequence, command_version, command_type,
                        payload_json, previous_hash, command_hash, created_at,
                        created_by_user_id, created_by_name)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    rows,
                )
                await db.execute(_CACHE_UPSERT, _to_cache_params(cache))
                await db.execute(
                    "UPDATE analysis_edit_streams SET engine_version = ? WHERE analysis_id = ?",
                    (stream.engine_version, stream.analysis_id),
                )
                await db.commit()
                return saved
            except Exception:
                await db.rollback()
                raise
