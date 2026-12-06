"""The stored chunk JSON formats (#381): keys fixed, old rows still read."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from domain.chunk_serialization import (
    core_chunk_type,
    core_source_page,
    dump_chunk_results,
    dump_ingestion_chunks,
    dump_version_chunks,
    version_chunk_to_chunk,
)
from domain.models import Chunk
from domain.value_objects import ChunkBbox, ChunkDocItem, ChunkResult

# One chunk core as `analysis_jobs.chunks_json` has stored it since 0.6.
STORED_CORE = {
    "text": "Hello",
    "headings": ["Intro"],
    "sourcePage": 2,
    "tokenCount": 7,
    "bboxes": [{"page": 2, "bbox": [1.0, 2.0, 3.0, 4.0]}],
    "docItems": [{"selfRef": "#/texts/0", "label": "text"}],
}

# One chunk as `document_versions.chunks_snapshot` stored it in 0.7.3.
STORED_VERSION_CHUNK = {
    "id": "old-id",
    "documentId": "doc-old",
    "sequence": 3,
    "text": "Hello",
    "headings": ["Intro"],
    "sourcePage": 2,
    "tokenCount": 7,
    "bboxes": [{"page": 2, "bbox": [1.0, 2.0, 3.0, 4.0]}],
    "docItems": [{"selfRef": "#/texts/0", "label": "text"}],
    "createdAt": "2026-11-02 10:00:00+00:00",
    "updatedAt": "2026-11-02 10:00:00+00:00",
}


def _chunk(**overrides) -> Chunk:
    fields = {
        "id": "c-1",
        "document_id": "doc-1",
        "sequence": 3,
        "text": "Hello",
        "headings": ["Intro"],
        "source_page": 2,
        "bboxes": [ChunkBbox(page=2, bbox=[1.0, 2.0, 3.0, 4.0])],
        "doc_items": [ChunkDocItem(self_ref="#/texts/0", label="text")],
        "token_count": 7,
        "created_at": datetime(2026, 11, 2, 10, tzinfo=UTC),
        "updated_at": datetime(2026, 11, 2, 10, tzinfo=UTC),
    }
    return Chunk(**{**fields, **overrides})


class TestChunkCore:
    def test_a_chunker_result_is_stored_with_the_same_keys(self):
        result = ChunkResult(
            text="Hello",
            headings=["Intro"],
            source_page=2,
            token_count=7,
            bboxes=[ChunkBbox(page=2, bbox=[1.0, 2.0, 3.0, 4.0])],
            doc_items=[ChunkDocItem(self_ref="#/texts/0", label="text")],
        )
        assert json.loads(dump_chunk_results([result])) == [STORED_CORE]

    def test_the_ingestion_payload_uses_the_core_shape(self):
        assert json.loads(dump_ingestion_chunks([_chunk()])) == [STORED_CORE]

    def test_the_ingestion_payload_counts_a_missing_token_count_as_zero(self):
        [core] = json.loads(dump_ingestion_chunks([_chunk(token_count=None)]))
        assert core["tokenCount"] == 0

    def test_readers_of_a_stored_core(self):
        assert core_source_page(STORED_CORE) == 2
        assert core_chunk_type(STORED_CORE) == "text"
        assert core_source_page({"text": "x"}) is None
        assert core_chunk_type({"text": "x", "chunkType": "table"}) == "table"


class TestVersionChunk:
    def test_a_chunkset_is_stored_with_the_same_keys(self):
        assert json.loads(dump_version_chunks([_chunk()])) == [
            {**STORED_VERSION_CHUNK, "id": "c-1", "documentId": "doc-1"}
        ]

    def test_a_chunk_stored_by_0_7_3_restores_under_a_new_identity(self):
        chunk = version_chunk_to_chunk(STORED_VERSION_CHUNK, chunk_id="new-id", document_id="doc-2")
        assert (chunk.id, chunk.document_id, chunk.sequence) == ("new-id", "doc-2", 3)
        assert chunk.text == "Hello"
        assert chunk.headings == ["Intro"]
        assert chunk.source_page == 2
        assert chunk.token_count == 7
        assert chunk.bboxes == [ChunkBbox(page=2, bbox=[1.0, 2.0, 3.0, 4.0])]
        assert chunk.doc_items == [ChunkDocItem(self_ref="#/texts/0", label="text")]

    def test_a_sparse_stored_chunk_still_restores(self):
        chunk = version_chunk_to_chunk({}, chunk_id="new-id", document_id="doc-2")
        assert (chunk.sequence, chunk.text, chunk.headings) == (0, "", [])
        assert (chunk.source_page, chunk.token_count) == (None, None)
        assert (chunk.bboxes, chunk.doc_items) == ([], [])
