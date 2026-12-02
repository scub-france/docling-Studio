"""Graph API — returns a cytoscape-shaped view of the document structure.

`/graph` reads from the graph store (Neo4j): a rich graph (elements + chunks
+ pages + merges) requiring the Maintain step (IngestionPipeline) to have run
for the document.

The endpoint is a thin shim over `GraphService` — the router only translates
between domain errors and HTTP status codes, and serializes the domain
`GraphPayload` into the camelCase-friendly `GraphResponse`. No infra imports
(#audit-01).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from pydantic import BaseModel

from api import deps
from api.errors import to_http_error
from services.graph_service import GraphServiceError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["graph"])


class GraphNode(BaseModel):
    id: str
    group: str
    label: str | None = None

    model_config = {"extra": "allow"}


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    type: str
    order: int | None = None


class GraphResponse(BaseModel):
    doc_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    node_count: int
    edge_count: int
    truncated: bool
    page_count: int


def _to_response(payload) -> GraphResponse:
    return GraphResponse(
        doc_id=payload.doc_id,
        nodes=[GraphNode(**n) for n in payload.nodes],
        edges=[GraphEdge(**e) for e in payload.edges],
        node_count=payload.node_count,
        edge_count=payload.edge_count,
        truncated=payload.truncated,
        page_count=payload.page_count,
    )


@router.get("/{doc_id}/graph", response_model=GraphResponse)
async def get_document_graph(
    doc_id: str,
    service: deps.GraphServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> GraphResponse:
    deps.ensure_flag_enabled(state, flag_ctx, "graph.view", detail="Graph view is disabled")
    try:
        payload = await service.fetch_document_graph(doc_id)
    except GraphServiceError as exc:
        raise to_http_error(exc) from exc
    return _to_response(payload)
