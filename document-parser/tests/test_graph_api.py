"""Tests for `api.graph` — the `/graph` (Neo4j-backed) endpoint.

Neo4j itself is not exercised here; the rich integration path is covered under
`tests/neo4j/`. This file stubs the `GraphReader` port to cover the router's
serialization + error mapping (happy path, store-not-configured 503), plus the
guardrail that `/graph/prime` stays removed.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.errors import install_error_handlers
from api.graph import router
from domain.value_objects import GraphPayload
from services.graph_service import GraphService
from tests.app_state import wire_state


class _FakeGraphReader:
    """In-memory `GraphReader` returning a canned payload (or None)."""

    def __init__(self, payload: GraphPayload | None) -> None:
        self._payload = payload
        self.calls: list[tuple[str, str]] = []

    async def fetch(self, doc_id: str, *, org_id: str, max_pages: int = 200) -> GraphPayload | None:
        self.calls.append((doc_id, org_id))
        return self._payload


def _payload() -> GraphPayload:
    return GraphPayload(
        doc_id="doc-1",
        nodes=[
            {"id": "doc-1", "group": "document", "label": "hello.pdf"},
            {"id": "#/texts/0", "group": "element", "label": "Hello"},
        ],
        edges=[
            {"id": "e1", "source": "doc-1", "target": "#/texts/0", "type": "HAS_ROOT"},
        ],
        node_count=2,
        edge_count=1,
        truncated=False,
        page_count=1,
    )


def _client(*, reader: _FakeGraphReader | None) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    wire_state(app, graph_service=GraphService(graph_reader=reader))
    return TestClient(app)


class TestDocumentGraph:
    def test_returns_payload_from_reader(self) -> None:
        client = _client(reader=_FakeGraphReader(_payload()))
        resp = client.get("/api/documents/doc-1/graph")
        assert resp.status_code == 200
        data = resp.json()
        assert data["doc_id"] == "doc-1"
        assert data["node_count"] == 2
        assert data["page_count"] == 1
        assert data["truncated"] is False
        groups = {n["group"] for n in data["nodes"]}
        assert groups == {"document", "element"}
        assert data["edges"][0]["type"] == "HAS_ROOT"

    def test_503_when_graph_store_not_configured(self) -> None:
        # No reader wired (Neo4j absent) → /graph 503s cleanly.
        client = _client(reader=None)
        resp = client.get("/api/documents/doc-1/graph")
        assert resp.status_code == 503

    def test_404_when_document_unknown_to_store(self) -> None:
        client = _client(reader=_FakeGraphReader(None))
        resp = client.get("/api/documents/doc-1/graph")
        assert resp.status_code == 404


# One node of each kind, as `infra/neo4j/queries.py` builds them.
_ADAPTER_NODES = [
    {
        "id": "doc::doc-1",
        "group": "document",
        "label": None,
        "doc_id": "doc-1",
        "title": "hello.pdf",
        "stages_applied": ["tree", "chunks"],
    },
    {
        "id": "elem::#/texts/0",
        "group": "element",
        "label": "SectionHeader",
        "docling_label": "section_header",
        "self_ref": "#/texts/0",
        "text": "Hello",
        "prov_page": 1,
        "provs": [
            {
                "order": 0,
                "page_no": 1,
                "bbox_l": 10.5,
                "bbox_t": 700.0,
                "bbox_r": 200.25,
                "bbox_b": 680.0,
                "coord_origin": "BOTTOMLEFT",
                "charspan_start": 0,
                "charspan_end": 5,
            }
        ],
        "level": 1,
        "doc_id": "doc-1",
    },
    {
        "id": "page::1",
        "group": "page",
        "label": None,
        "page_no": 1,
        "width": 612.0,
        "height": 792.0,
        "doc_id": "doc-1",
    },
    {
        "id": "chunk::c-1",
        "group": "chunk",
        "label": None,
        "chunk_index": 0,
        "text": "Hello",
        "token_count": 2,
    },
]


class TestNodeShapes:
    """Each node kind is typed (#audit-07) and keeps the keys the graph view reads."""

    def test_every_kind_goes_out_as_the_adapter_built_it(self) -> None:
        payload = GraphPayload(
            doc_id="doc-1",
            nodes=_ADAPTER_NODES,
            edges=[],
            node_count=len(_ADAPTER_NODES),
            edge_count=0,
            truncated=False,
            page_count=1,
        )
        client = _client(reader=_FakeGraphReader(payload))

        resp = client.get("/api/documents/doc-1/graph")

        assert resp.status_code == 200
        assert resp.json()["nodes"] == _ADAPTER_NODES

    def test_a_key_outside_its_kind_does_not_go_out(self) -> None:
        node = {"id": "chunk::c-1", "group": "chunk", "chunk_index": 0, "secret": "x"}
        payload = GraphPayload(
            doc_id="doc-1",
            nodes=[node],
            edges=[],
            node_count=1,
            edge_count=0,
            truncated=False,
            page_count=1,
        )
        client = _client(reader=_FakeGraphReader(payload))

        out = client.get("/api/documents/doc-1/graph").json()["nodes"][0]

        assert "secret" not in out
        assert out["chunk_index"] == 0


class TestPrimeEndpointRemoved:
    def test_graph_prime_endpoint_is_gone(self) -> None:
        # Guardrail — if someone reintroduces /graph/prime we want a failing test.
        client = _client(reader=_FakeGraphReader(_payload()))
        resp = client.post("/api/documents/doc-1/graph/prime")
        assert resp.status_code in (404, 405)
