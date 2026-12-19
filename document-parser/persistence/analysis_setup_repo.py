"""Analysis setup repository — SQLite storage of the `analysis_setups` table (#451).

A setup is immutable and content-addressed: saving one that is already there
is a no-op, so any number of analyses run with the same options, batching
and engine share a single row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.value_objects import AnalysisSetup, EngineKind
from persistence.database import get_connection

if TYPE_CHECKING:
    import aiosqlite

_INSERT_SETUP = """
INSERT OR IGNORE INTO analysis_setups
    (setup_hash, schema_version, conversion_options_json, batch_page_size,
     engine_kind, engine_version, output_format)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""


async def insert_setup(db: aiosqlite.Connection, setup: AnalysisSetup) -> str:
    """Keep `setup` once and return its hash; joins the caller's transaction.

    The analysis repository calls it in the transaction that points a job at
    the setup, so `analysis_jobs.setup_hash` never names a missing row.
    """
    setup_hash = setup.setup_hash
    await db.execute(
        _INSERT_SETUP,
        (
            setup_hash,
            setup.schema_version,
            setup.conversion_options_json(),
            setup.batch_page_size,
            setup.engine_kind.value,
            setup.engine_version,
            setup.output_format,
        ),
    )
    return setup_hash


def _row_to_setup(row) -> AnalysisSetup:
    return AnalysisSetup(
        conversion_options=AnalysisSetup.parse_conversion_options(row["conversion_options_json"]),
        batch_page_size=row["batch_page_size"],
        engine_kind=EngineKind(row["engine_kind"]),
        engine_version=row["engine_version"],
        output_format=row["output_format"],
        schema_version=row["schema_version"],
    )


class SqliteAnalysisSetupRepository:
    """SQLite implementation of the AnalysisSetupRepository port."""

    async def save(self, setup: AnalysisSetup) -> str:
        async with get_connection() as db:
            setup_hash = await insert_setup(db, setup)
            await db.commit()
            return setup_hash

    async def find_by_hash(self, setup_hash: str) -> AnalysisSetup | None:
        async with get_connection() as db:
            cursor = await db.execute(
                "SELECT * FROM analysis_setups WHERE setup_hash = ?", (setup_hash,)
            )
            row = await cursor.fetchone()
            return _row_to_setup(row) if row else None

    async def count(self) -> int:
        """How many distinct setups are kept."""
        async with get_connection() as db:
            cursor = await db.execute("SELECT COUNT(*) FROM analysis_setups")
            row = await cursor.fetchone()
            return row[0]
