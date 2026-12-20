"""Analysis job repository — SQLite CRUD for analysis_jobs table.

Since #451 an `analysis_jobs` row is lean: status, progress, timestamps and
provenance. The payloads (Markdown, HTML, pages, confidence, chunks, Docling
document) are in an `ArtifactStore`, indexed by `analysis_artifacts`. The
summary reads never touch them; the full reads hydrate them transparently,
falling back on the legacy inline columns should one still hold a payload.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import sqlite3
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.exceptions import AnalysisNotSelectableError
from domain.models import AnalysisJob, AnalysisStatus
from domain.value_objects import ArtifactKind
from persistence.analysis_setup_repo import insert_setup
from persistence.artifact_store import LocalFileArtifactStore
from persistence.database import (
    INLINE_PAYLOAD_COLUMNS,
    get_connection,
    put_payloads,
    upsert_artifacts,
)
from persistence.document_analysis_repo import read_document_analysis_state, write_selection
from persistence.iso_datetime import parse_iso

if TYPE_CHECKING:
    import aiosqlite

    from domain.ports import ArtifactStore

logger = logging.getLogger(__name__)

# The `AnalysisJob` attribute each artifact kind fills: the legacy column name.
_ATTRIBUTE_BY_KIND: dict[ArtifactKind, str] = {
    kind: column for column, kind in INLINE_PAYLOAD_COLUMNS
}


def _optional(row, keys, column: str):
    return row[column] if column in keys else None


def _row_to_job(row) -> AnalysisJob:
    keys = row.keys()
    job = AnalysisJob(
        id=row["id"],
        document_id=row["document_id"],
        status=AnalysisStatus(row["status"]),
        error_message=row["error_message"],
        progress_current=_optional(row, keys, "progress_current"),
        progress_total=_optional(row, keys, "progress_total"),
        started_at=parse_iso(row["started_at"]),
        completed_at=parse_iso(row["completed_at"]),
        created_at=parse_iso(row["created_at"]) or datetime.now(UTC),
        setup_hash=_optional(row, keys, "setup_hash"),
        source_sha256=_optional(row, keys, "source_sha256"),
        result_hash=_optional(row, keys, "result_hash"),
        document_filename=_optional(row, keys, "filename"),
    )
    # Legacy inline payloads, NULL on every row written or upgraded since #451.
    for column, _ in INLINE_PAYLOAD_COLUMNS:
        setattr(job, column, _optional(row, keys, column))
    job.has_document_json = bool(_optional(row, keys, "has_document_json")) or (
        job.document_json is not None
    )
    return job


def _job_payloads(job: AnalysisJob) -> dict[ArtifactKind, str]:
    """The payloads a job carries; a None one is left as stored."""
    return {
        kind: getattr(job, attribute)
        for kind, attribute in _ATTRIBUTE_BY_KIND.items()
        if getattr(job, attribute) is not None
    }


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _put_changed(
    store: ArtifactStore,
    analysis_id: str,
    payloads: dict[ArtifactKind, str],
    stored_hashes: dict[str, str],
):
    """Store the payloads that differ from what is stored. Blocks."""
    changed = {
        kind: content
        for kind, content in payloads.items()
        if stored_hashes.get(kind.value) != _sha256(content)
    }
    return put_payloads(store, analysis_id, changed)


def _read_payloads(
    store: ArtifactStore, pointers: list[tuple[str, str, str]]
) -> list[tuple[str, str, str | None]]:
    """`(analysis_id, kind, content)` for each `(analysis_id, kind, uri)`. Blocks."""
    return [(analysis_id, kind, store.get(uri)) for analysis_id, kind, uri in pointers]


_NULL_INLINE_PAYLOADS = ", ".join(f"{column} = NULL" for column, _ in INLINE_PAYLOAD_COLUMNS)

_SELECT_WITH_DOC = """
    SELECT aj.*, d.filename
    FROM analysis_jobs aj
    JOIN documents d ON d.id = aj.document_id
"""

# The lean row alone, no artifact read: what following the statuses of many
# analyses needs (#354, #451).
_SELECT_SUMMARY = """
    SELECT aj.id, aj.document_id, aj.status, aj.error_message, aj.progress_current,
           aj.progress_total, aj.started_at, aj.completed_at, aj.created_at,
           aj.has_document_json, aj.setup_hash, aj.source_sha256, aj.result_hash, d.filename
    FROM analysis_jobs aj
    JOIN documents d ON d.id = aj.document_id
"""


class SqliteAnalysisRepository:
    """SQLite implementation of the AnalysisRepository port."""

    def __init__(self, artifact_store: ArtifactStore | None = None) -> None:
        # Default: on disk beside the database (`database.artifact_root`).
        self._artifacts: ArtifactStore = artifact_store or LocalFileArtifactStore()

    async def insert(self, job: AnalysisJob) -> None:
        """Persist a new analysis job record, with the setup it records."""
        async with get_connection() as db:
            if job.setup is not None:
                await insert_setup(db, job.setup)
            await db.execute(
                """INSERT INTO analysis_jobs
                       (id, document_id, status, created_at, setup_hash, source_sha256)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    job.id,
                    job.document_id,
                    job.status.value,
                    str(job.created_at),
                    job.setup_hash,
                    job.source_sha256,
                ),
            )
            await db.commit()

    async def find_all(self, *, limit: int = 200, offset: int = 0) -> list[AnalysisJob]:
        """Return analysis jobs with document info and payloads, newest first."""
        async with get_connection() as db:
            cursor = await db.execute(
                f"{_SELECT_WITH_DOC} ORDER BY aj.created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
            jobs = [_row_to_job(r) for r in await cursor.fetchall()]
            await self._hydrate(db, jobs)
            return jobs

    async def find_all_summaries(self, *, limit: int = 200, offset: int = 0) -> list[AnalysisJob]:
        """Return analysis jobs without their content, newest first (#354)."""
        async with get_connection() as db:
            cursor = await db.execute(
                f"{_SELECT_SUMMARY} ORDER BY aj.created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
            rows = await cursor.fetchall()
            return [_row_to_job(r) for r in rows]

    async def find_summaries_by_document(self, document_id: str) -> list[AnalysisJob]:
        """Every analysis of one document without its content, newest first.

        No cap: the 200-row cap bounds the cross-document listing, and one
        document's analyses are what a user ran on it — a count that must not
        come out short.
        """
        async with get_connection() as db:
            cursor = await db.execute(
                f"{_SELECT_SUMMARY} WHERE aj.document_id = ? ORDER BY aj.created_at DESC",
                (document_id,),
            )
            rows = await cursor.fetchall()
            return [_row_to_job(r) for r in rows]

    async def find_by_document(
        self, document_id: str, *, limit: int = 200, offset: int = 0
    ) -> list[AnalysisJob]:
        """Return analysis jobs for a given document with payloads, newest first."""
        async with get_connection() as db:
            cursor = await db.execute(
                f"{_SELECT_WITH_DOC} WHERE aj.document_id = ? "
                "ORDER BY aj.created_at DESC LIMIT ? OFFSET ?",
                (document_id, limit, offset),
            )
            jobs = [_row_to_job(r) for r in await cursor.fetchall()]
            await self._hydrate(db, jobs)
            return jobs

    async def find_by_id(self, analysis_id: str) -> AnalysisJob | None:
        """Find an analysis job by ID (with document filename and payloads), or None."""
        async with get_connection() as db:
            cursor = await db.execute(f"{_SELECT_WITH_DOC} WHERE aj.id = ?", (analysis_id,))
            row = await cursor.fetchone()
            if row is None:
                return None
            job = _row_to_job(row)
            await self._hydrate(db, [job])
            return job

    async def find_summary_by_id(self, analysis_id: str) -> AnalysisJob | None:
        """Like `find_by_id`, without the content: the lean row alone."""
        async with get_connection() as db:
            cursor = await db.execute(f"{_SELECT_SUMMARY} WHERE aj.id = ?", (analysis_id,))
            row = await cursor.fetchone()
            return _row_to_job(row) if row else None

    async def find_latest_parsed_ids(self, document_ids: list[str]) -> dict[str, str]:
        """For each document, the id of its latest completed analysis with a parse.

        The fallback of `resolve_current_analysis_id` for documents with no
        state row; `CurrentAnalysisResolver` is its only caller.
        """
        if not document_ids:
            return {}
        async with get_connection() as db:
            return await _find_latest_parsed_ids(db, document_ids)

    async def find_latest_summaries(self, document_ids: list[str]) -> dict[str, AnalysisJob]:
        """For each document that has any analysis, its most recent one,
        without its content, whatever its status (#460)."""
        if not document_ids:
            return {}
        placeholders = ",".join("?" for _ in document_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""{_SELECT_SUMMARY}
                    WHERE aj.document_id IN ({placeholders})
                      AND aj.rowid = (
                          SELECT l.rowid FROM analysis_jobs l
                          WHERE l.document_id = aj.document_id
                          ORDER BY l.created_at DESC, l.rowid DESC LIMIT 1)""",
                tuple(document_ids),
            )
            return {row["document_id"]: _row_to_job(row) for row in await cursor.fetchall()}

    async def count_by_document(self, document_ids: list[str]) -> dict[str, int]:
        """How many analyses each document has; documents with none are left out (#460)."""
        if not document_ids:
            return {}
        placeholders = ",".join("?" for _ in document_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"""SELECT document_id, COUNT(*) AS analyses FROM analysis_jobs
                    WHERE document_id IN ({placeholders}) GROUP BY document_id""",
                tuple(document_ids),
            )
            return {row["document_id"]: row["analyses"] for row in await cursor.fetchall()}

    async def select_as_current(self, document_id: str, analysis_id: str) -> None:
        """Make `analysis_id` the current analysis of `document_id` (#460).

        Raises:
            AnalysisNotSelectableError: the analysis is gone or belongs to
                another document (the state triggers refuse it).
        """
        async with get_connection() as db:
            try:
                await write_selection(db, document_id, analysis_id)
            except sqlite3.IntegrityError as exc:
                raise AnalysisNotSelectableError(
                    f"Analysis {analysis_id} cannot be selected"
                ) from exc
            await db.commit()

    async def find_parsed_document_id(self, analysis_id: str) -> str | None:
        """The document an analysis with a parse belongs to, or None."""
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT document_id FROM analysis_jobs WHERE id = ? AND has_document_json = 1",
                (analysis_id,),
            )
            row = await cursor.fetchone()
            return row["document_id"] if row else None

    async def find_parsed_ids(self, analysis_ids: list[str]) -> set[str]:
        """The ids among `analysis_ids` of analyses that kept a parse."""
        if not analysis_ids:
            return set()
        placeholders = ",".join("?" for _ in analysis_ids)
        async with get_connection() as db:
            cursor = await db.execute(
                f"SELECT id FROM analysis_jobs WHERE id IN ({placeholders}) "
                "AND has_document_json = 1",
                tuple(analysis_ids),
            )
            return {row["id"] for row in await cursor.fetchall()}

    async def parse_json(self, analysis_id: str) -> str | None:
        """The stored docling JSON of an analysis — the one heavy payload, alone."""
        async with get_connection() as db:
            cursor = await db.execute(
                """SELECT aj.document_json, art.storage_uri
                   FROM analysis_jobs aj
                   LEFT JOIN analysis_artifacts art
                     ON art.analysis_id = aj.id AND art.kind = ?
                   WHERE aj.id = ?""",
                (ArtifactKind.CANONICAL_DOCUMENT.value, analysis_id),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        if row["storage_uri"] is not None:
            content = await asyncio.to_thread(self._artifacts.get, row["storage_uri"])
            if content is not None:
                return content
        return row["document_json"]

    async def update_status(self, job: AnalysisJob) -> None:
        """Persist all mutable fields of an analysis job (status, results, timestamps)."""
        async with get_connection() as db:
            written = await self._write_job_state(db, job)
            await db.commit()
        if not written:
            await self._discard_orphan_artifacts(job.id)

    async def complete_and_select(self, job: AnalysisJob) -> None:
        """Persist a completed analysis and make it the document's current one.

        Both writes share one transaction: a completed job never exists
        without its selection, and a failed selection rolls the job back.
        """
        if not job.can_be_current():
            raise ValueError("Only a completed analysis can become current")
        async with get_connection() as db:
            written = await self._write_job_state(db, job)
            if not written:
                # Deleted while it ran: the selection below refuses it, as before.
                await self._discard_orphan_artifacts(job.id)
            # Only the selection: the chunk source stays as the last rechunk
            # left it. The state SQL lives in the state repository; it joins
            # this transaction through the shared connection.
            await write_selection(db, job.document_id, job.id)
            await db.commit()

    async def update_progress(self, analysis_id: str, current: int, total: int) -> None:
        """Update only the progress columns for a running analysis."""
        async with get_connection() as db:
            await db.execute(
                "UPDATE analysis_jobs SET progress_current = ?, progress_total = ? WHERE id = ?",
                (current, total, analysis_id),
            )
            await db.commit()

    async def update_chunks(self, analysis_id: str, chunks_json: str) -> bool:
        """Replace only the chunks payload of an analysis."""
        async with get_connection() as db:
            cursor = await db.execute("SELECT 1 FROM analysis_jobs WHERE id = ?", (analysis_id,))
            if await cursor.fetchone() is None:
                return False
            stored = await asyncio.to_thread(
                put_payloads, self._artifacts, analysis_id, {ArtifactKind.CHUNKS: chunks_json}
            )
            cursor = await db.execute(
                "UPDATE analysis_jobs SET chunks_json = NULL WHERE id = ?", (analysis_id,)
            )
            if cursor.rowcount == 0:
                return False
            await upsert_artifacts(db, analysis_id, stored)
            await db.commit()
            return True

    async def delete(self, analysis_id: str) -> bool:
        """Delete an analysis job by ID. Returns True if a row was removed.

        Deleting the document's current analysis hands the selection to the
        latest remaining completed analysis with a Docling document
        (`DocumentAnalysisState.resolve_selection_after_deleting`), in the same
        transaction: the foreign key alone would leave the document without
        a current analysis while a usable one remains. The artifact rows go
        with the job (cascade); their files are removed once it is committed.
        """
        async with get_connection() as db:
            # Take the write lock first: the state read below must still hold
            # when the delete and the new selection are written.
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute(
                "SELECT document_id FROM analysis_jobs WHERE id = ?", (analysis_id,)
            )
            row = await cursor.fetchone()
            if row is None:
                await db.rollback()
                return False
            document_id = row["document_id"]
            state = await read_document_analysis_state(db, document_id)
            await db.execute("DELETE FROM analysis_jobs WHERE id = ?", (analysis_id,))
            if state is not None and state.current_analysis_id == analysis_id:
                latest = await _find_latest_parsed_ids(db, [document_id])
                await write_selection(
                    db,
                    document_id,
                    state.resolve_selection_after_deleting(analysis_id, latest.get(document_id)),
                )
            await db.commit()
        await asyncio.to_thread(self._artifacts.delete_analysis, analysis_id)
        return True

    async def delete_by_document(self, document_id: str) -> int:
        """Delete all analysis jobs for a given document, and their artifact
        files. Returns count deleted."""
        async with get_connection() as db:
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute(
                "SELECT id FROM analysis_jobs WHERE document_id = ?", (document_id,)
            )
            analysis_ids = [row["id"] for row in await cursor.fetchall()]
            cursor = await db.execute(
                "DELETE FROM analysis_jobs WHERE document_id = ?", (document_id,)
            )
            deleted = cursor.rowcount
            await db.commit()
        await asyncio.to_thread(self._delete_artifacts_of, analysis_ids)
        return deleted

    # ------------------------------------------------------------------
    # Artifacts
    # ------------------------------------------------------------------

    def _delete_artifacts_of(self, analysis_ids: list[str]) -> None:
        for analysis_id in analysis_ids:
            self._artifacts.delete_analysis(analysis_id)

    async def _discard_orphan_artifacts(self, analysis_id: str) -> None:
        """Remove the files written for a job whose row is gone."""
        await asyncio.to_thread(self._artifacts.delete_analysis, analysis_id)

    async def _hydrate(self, db: aiosqlite.Connection, jobs: list[AnalysisJob]) -> None:
        """Fill each job's payloads from its artifacts, read off the event loop.

        A payload whose file is missing stays None (or its legacy inline
        value), and `has_document_json` then says what was actually loaded.
        """
        if not jobs:
            return
        by_id = {job.id: job for job in jobs}
        placeholders = ",".join("?" for _ in by_id)
        cursor = await db.execute(
            f"SELECT analysis_id, kind, storage_uri FROM analysis_artifacts "
            f"WHERE analysis_id IN ({placeholders})",
            tuple(by_id),
        )
        pointers = [
            (row["analysis_id"], row["kind"], row["storage_uri"]) for row in await cursor.fetchall()
        ]
        if pointers:
            contents = await asyncio.to_thread(_read_payloads, self._artifacts, pointers)
            for analysis_id, kind, content in contents:
                if content is not None:
                    setattr(by_id[analysis_id], _ATTRIBUTE_BY_KIND[ArtifactKind(kind)], content)
        for job in jobs:
            job.has_document_json = job.document_json is not None

    async def _write_job_state(self, db: aiosqlite.Connection, job: AnalysisJob) -> bool:
        """Write a job's payloads to the store and its lean row, in the
        caller's transaction. False when the row is gone.

        A payload the job carries replaces the stored one (unchanged ones are
        not rewritten); a None one is left as stored. The legacy inline
        columns are always cleared, and `has_document_json` is never unset.
        """
        payloads = _job_payloads(job)
        stored = []
        if payloads:
            cursor = await db.execute(
                "SELECT kind, sha256 FROM analysis_artifacts WHERE analysis_id = ?", (job.id,)
            )
            stored_hashes = {row["kind"]: row["sha256"] for row in await cursor.fetchall()}
            stored = await asyncio.to_thread(
                _put_changed, self._artifacts, job.id, payloads, stored_hashes
            )
        if job.setup is not None:
            await insert_setup(db, job.setup)
        cursor = await db.execute(
            f"""UPDATE analysis_jobs
               SET status = ?, {_NULL_INLINE_PAYLOADS},
                   has_document_json = MAX(has_document_json, ?),
                   setup_hash = COALESCE(?, setup_hash),
                   source_sha256 = COALESCE(?, source_sha256),
                   result_hash = COALESCE(?, result_hash),
                   error_message = ?, progress_current = ?, progress_total = ?,
                   started_at = ?, completed_at = ?
               WHERE id = ?""",
            (
                job.status.value,
                int(job.has_document_json or job.document_json is not None),
                job.setup_hash,
                job.source_sha256,
                job.result_hash,
                job.error_message,
                job.progress_current,
                job.progress_total,
                str(job.started_at) if job.started_at else None,
                str(job.completed_at) if job.completed_at else None,
                job.id,
            ),
        )
        if cursor.rowcount == 0:
            return False
        await upsert_artifacts(db, job.id, stored)
        return True


async def _find_latest_parsed_ids(
    db: aiosqlite.Connection, document_ids: list[str]
) -> dict[str, str]:
    """Each document's latest completed analysis with a Docling document, on `db`.

    The SQL form of `AnalysisJob.has_docling_document`, ranked by completion.
    """
    placeholders = ",".join("?" for _ in document_ids)
    cursor = await db.execute(
        f"""SELECT document_id, id FROM (
                SELECT document_id, id, ROW_NUMBER() OVER (
                    PARTITION BY document_id ORDER BY completed_at DESC
                ) AS rank
                FROM analysis_jobs
                WHERE document_id IN ({placeholders})
                  AND status = 'COMPLETED' AND has_document_json = 1
            ) WHERE rank = 1""",
        tuple(document_ids),
    )
    return {row["document_id"]: row["id"] for row in await cursor.fetchall()}
