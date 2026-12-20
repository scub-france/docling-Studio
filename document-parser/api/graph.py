"""Graph API — returns a cytoscape-shaped view of the document structure.

`/graph` reads from the graph store (Neo4j): a rich graph (elements + chunks
+ pages + merges) requiring the Maintain step (IngestionPipeline) to have run
for the document.

The endpoint is a thin shim over `GraphService` — the router serializes the
domain `GraphPayload` into `GraphResponse`; the app's error handlers answer
the service's refusals. No infra imports (#audit-01).

The wire keeps the snake_case keys the graph view reads
(`frontend/src/features/analysis/graphApi.ts`). Each node kind is its own
model, told apart by `group`, so a node carries exactly its kind's fields.
"""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api import deps
from domain.authorization import AccessScope, Permission

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["graph"])


class GraphProvenance(BaseModel):
    """Where an element sits on a page: Docling's `ProvenanceItem`, flattened."""

    order: int | None = None
    page_no: int | None = None
    bbox_l: float | None = None
    bbox_t: float | None = None
    bbox_r: float | None = None
    bbox_b: float | None = None
    coord_origin: str | None = None
    charspan_start: int | None = None
    charspan_end: int | None = None


class _GraphNodeBase(BaseModel):
    id: str
    # The specific element label (`SectionHeader`, …); null on other kinds.
    label: str | None = None


class DocumentGraphNode(_GraphNodeBase):
    group: Literal["document"]
    doc_id: str | None = None
    title: str | None = None
    stages_applied: list[str] | None = None


class ElementGraphNode(_GraphNodeBase):
    group: Literal["element"]
    docling_label: str | None = None
    self_ref: str | None = None
    text: str = ""
    prov_page: int | None = None
    provs: list[GraphProvenance] = Field(default_factory=list)
    level: int | None = None
    doc_id: str | None = None


class PageGraphNode(_GraphNodeBase):
    group: Literal["page"]
    page_no: int | None = None
    width: float | None = None
    height: float | None = None
    doc_id: str | None = None


class ChunkGraphNode(_GraphNodeBase):
    group: Literal["chunk"]
    chunk_index: int | None = None
    text: str = ""
    token_count: int | None = None


GraphNode = Annotated[
    DocumentGraphNode | ElementGraphNode | PageGraphNode | ChunkGraphNode,
    Field(discriminator="group"),
]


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
        nodes=payload.nodes,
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
    scope: Annotated[AccessScope, Depends(deps.RequirePermission(Permission.DOCUMENT_READ))],
) -> GraphResponse:
    payload = await service.fetch_document_graph(doc_id, scope=scope)
    return _to_response(payload)
