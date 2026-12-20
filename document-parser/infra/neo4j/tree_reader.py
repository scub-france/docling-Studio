"""TreeReader — fetch a DoclingDocument back from Neo4j.

v0.5.0 implementation relies on the verbatim `document_json` property stored
on the Document node by TreeWriter. Reconstruction by walking Element nodes
is deferred to v0.6 (EnrichmentWriter prerequisite), where we may need to
rebuild the DoclingDocument after enrichments have been patched on graph
nodes directly.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from domain.access_context import require_current_scope

if TYPE_CHECKING:
    from infra.neo4j.driver import Neo4jDriver

logger = logging.getLogger(__name__)


def _resolve_org_id(org_id: str | None) -> str:
    raw = require_current_scope().org_id if org_id is None else org_id
    cleaned = raw.strip() if isinstance(raw, str) else ""
    if not cleaned:
        raise ValueError("org_id must be a non-empty string")
    return cleaned


async def read_document_json(
    neo: Neo4jDriver, doc_id: str, *, org_id: str | None = None
) -> str | None:
    """Return the stored DoclingDocument JSON for `(org_id, doc_id)`, or None if absent."""
    tenant = _resolve_org_id(org_id)
    async with neo.driver.session(database=neo.database) as session:
        result = await session.run(
            "MATCH (d:Document {id: $doc_id, org_id: $org_id}) RETURN d.document_json AS json",
            doc_id=doc_id,
            org_id=tenant,
        )
        record = await result.single()
    if record is None:
        return None
    return record["json"]


async def has_document(neo: Neo4jDriver, doc_id: str, *, org_id: str | None = None) -> bool:
    tenant = _resolve_org_id(org_id)
    async with neo.driver.session(database=neo.database) as session:
        result = await session.run(
            "MATCH (d:Document {id: $doc_id, org_id: $org_id}) RETURN count(d) AS n",
            doc_id=doc_id,
            org_id=tenant,
        )
        record = await result.single()
    return bool(record and record["n"] > 0)


async def delete_document(neo: Neo4jDriver, doc_id: str, *, org_id: str | None = None) -> int:
    """Wipe everything related to `(org_id, doc_id)`. Returns nodes removed."""
    tenant = _resolve_org_id(org_id)
    async with neo.driver.session(database=neo.database) as session:
        result = await session.run(
            """
            MATCH (d:Document {id: $doc_id, org_id: $org_id})
            OPTIONAL MATCH (d)-[:HAS_ROOT|HAS_CHUNK*0..]->(n)
            WITH d, collect(DISTINCT n) AS children
            DETACH DELETE d
            WITH children
            UNWIND children AS c
            DETACH DELETE c
            RETURN size(children) + 1 AS removed
            """,
            doc_id=doc_id,
            org_id=tenant,
        )
        record = await result.single()
        # Also clean up orphan elements and pages tagged with this (org_id, doc_id).
        await session.run(
            "MATCH (e:Element {doc_id: $doc_id, org_id: $org_id}) DETACH DELETE e",
            doc_id=doc_id,
            org_id=tenant,
        )
        await session.run(
            "MATCH (p:Page {doc_id: $doc_id, org_id: $org_id}) DETACH DELETE p",
            doc_id=doc_id,
            org_id=tenant,
        )
    return int(record["removed"]) if record else 0
