"""The chunk JSON formats Studio stores (#381).

These are storage formats. Their keys are camelCase because the rows written
by earlier releases use them and must still read:

- the chunk core, one element of `analysis_jobs.chunks_json`. The legacy
  per-analysis chunk edits add `modified` and `deleted` to it, and the
  ingestion payload (`IngestionService.ingest`, the Neo4j chunk writer) uses
  the same shape;
- the version chunk, one element of `document_versions.chunks_snapshot`: the
  core plus the chunk's identity, sequence and timestamps.

Every writer of these formats is here. Some readers are not: the legacy chunk
routes (`api/analyses.py`, `AnalysisService`), the ingestion
(`IngestionService`, `infra/neo4j/chunk_writer.py`) and the frontend, which
gets `chunks_json` as a string in `AnalysisResponse.chunksJson`. All of them
are deprecated with chunking and go in 0.8.0 (#422).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from domain.models import Chunk
from domain.value_objects import ChunkBbox, ChunkDocItem

if TYPE_CHECKING:
    from collections.abc import Iterable

    from domain.value_objects import ChunkResult


def chunk_result_to_core(chunk: ChunkResult) -> dict[str, Any]:
    """A chunker result as the chunk core `analysis_jobs.chunks_json` stores."""
    return {
        "text": chunk.text,
        "headings": chunk.headings,
        "sourcePage": chunk.source_page,
        "tokenCount": chunk.token_count,
        "bboxes": [{"page": b.page, "bbox": b.bbox} for b in chunk.bboxes],
        "docItems": [{"selfRef": d.self_ref, "label": d.label} for d in chunk.doc_items],
    }


def dump_chunk_results(chunks: Iterable[ChunkResult]) -> str:
    """The `analysis_jobs.chunks_json` value for a chunker's results."""
    return json.dumps([chunk_result_to_core(c) for c in chunks])


def chunk_to_core(chunk: Chunk) -> dict[str, Any]:
    """A canonical chunk in the chunk core shape, as the ingestion payload."""
    return {
        "text": chunk.text,
        "headings": list(chunk.headings),
        "sourcePage": chunk.source_page,
        "tokenCount": chunk.token_count or 0,
        "bboxes": [{"page": b.page, "bbox": list(b.bbox)} for b in chunk.bboxes],
        "docItems": [{"selfRef": d.self_ref, "label": d.label} for d in chunk.doc_items],
    }


def dump_ingestion_chunks(chunks: Iterable[Chunk]) -> str:
    """The `chunks_json` payload `IngestionService.ingest` reads."""
    return json.dumps([chunk_to_core(c) for c in chunks])


def core_source_page(core: dict[str, Any]) -> int | None:
    """The page a stored chunk core comes from, when it says."""
    return core.get("sourcePage")


def core_chunk_type(core: dict[str, Any]) -> str:
    """The chunk type a stored chunk core carries; no writer sets one today."""
    return core.get("chunkType", "text")


def dump_version_chunks(chunks: Iterable[Chunk]) -> str:
    """The `document_versions.chunks_snapshot` value for a chunkset."""
    return json.dumps(
        [
            {
                "id": c.id,
                "documentId": c.document_id,
                "sequence": c.sequence,
                "text": c.text,
                "headings": list(c.headings),
                "sourcePage": c.source_page,
                "tokenCount": c.token_count,
                "bboxes": [{"page": b.page, "bbox": list(b.bbox)} for b in c.bboxes],
                "docItems": [{"selfRef": d.self_ref, "label": d.label} for d in c.doc_items],
                "createdAt": str(c.created_at),
                "updatedAt": str(c.updated_at),
            }
            for c in chunks
        ]
    )


def version_chunk_to_chunk(raw: dict[str, Any], *, chunk_id: str, document_id: str) -> Chunk:
    """A chunk restored from a version, under the id and document given.

    The stored id and timestamps are not reused: a restore makes new chunks.
    """
    return Chunk(
        id=chunk_id,
        document_id=document_id,
        sequence=raw.get("sequence", 0),
        text=raw.get("text", ""),
        headings=list(raw.get("headings", [])),
        source_page=raw.get("sourcePage"),
        bboxes=[ChunkBbox(page=b["page"], bbox=list(b["bbox"])) for b in raw.get("bboxes", [])],
        doc_items=[
            ChunkDocItem(self_ref=d.get("selfRef", ""), label=d.get("label", ""))
            for d in raw.get("docItems", [])
        ],
        token_count=raw.get("tokenCount"),
    )
