"""Domain value objects — pure data structures for document conversion.

These types define the contract between the domain and infrastructure layers.
They have ZERO external dependencies (no docling, no HTTP, no DB).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime

    from domain.confidence import DocumentConfidence

# US Letter page dimensions (points) — fallback when page size is unknown
DEFAULT_PAGE_WIDTH: float = 612.0
DEFAULT_PAGE_HEIGHT: float = 792.0


class DocumentLifecycleState(StrEnum):
    """Canonical lifecycle of a Document in Docling Studio.

    Distinct from `AnalysisStatus` (which describes a single conversion
    attempt). The lifecycle describes the document as a whole:

      Uploaded   raw file persisted, no parse yet
      Parsed     conversion produced a document tree
      Chunked    chunker produced a draft chunkset (pre-store)
      Ingested   chunkset has been embedded into at least one store
      Stale      a chunkset was edited after a successful push and the
                 corresponding store no longer matches (#204)
      Failed     a pipeline step failed; recoverable by retry

    Allowed transitions live in `domain.lifecycle._TRANSITIONS`.
    """

    UPLOADED = "Uploaded"
    PARSED = "Parsed"
    CHUNKED = "Chunked"
    INGESTED = "Ingested"
    STALE = "Stale"
    FAILED = "Failed"


class StoreKind(StrEnum):
    """Backing technology of a Store. New backends plug in here without
    touching the persistence schema."""

    OPENSEARCH = "opensearch"
    NEO4J = "neo4j"


class DocumentStoreLinkState(StrEnum):
    """State of a (document, store) ingestion link.

    Distinct from `DocumentLifecycleState` — the document lifecycle is the
    aggregate over all per-store links. A link is `Ingested` when its
    chunkset hash matches the source; `Stale` when the source has drifted
    after the last push; `Failed` when the last push attempt errored.
    """

    INGESTED = "Ingested"
    STALE = "Stale"
    FAILED = "Failed"


@dataclass(frozen=True)
class PageElement:
    type: str
    bbox: list[float]
    content: str
    level: int = 0
    # Docling `self_ref` ("#/texts/12", "#/tables/3", …). Empty for items
    # that don't have one (rare — defensive default). Lets callers correlate
    # a rendered bbox with the corresponding node in the graph without
    # resorting to fuzzy bbox matching.
    self_ref: str = ""


@dataclass(frozen=True)
class PageDetail:
    page_number: int
    width: float
    height: float
    elements: list[PageElement] = field(default_factory=list)


@dataclass(frozen=True)
class ConversionOptions:
    do_ocr: bool = True
    do_table_structure: bool = True
    table_mode: str = "accurate"
    do_code_enrichment: bool = False
    do_formula_enrichment: bool = False
    do_picture_classification: bool = False
    do_picture_description: bool = False
    generate_picture_images: bool = False
    generate_page_images: bool = False
    images_scale: float = 1.0

    def is_default(self) -> bool:
        """Return True if all options match their defaults."""
        return self == ConversionOptions()


@dataclass(frozen=True)
class SampleDescription:
    """The sample document shipped with the application (#458), as offered
    before it is opened."""

    filename: str
    title: str
    page_count: int
    table_count: int
    picture_count: int


@dataclass(frozen=True)
class ConversionResult:
    page_count: int
    content_markdown: str
    content_html: str
    pages: list[PageDetail]
    skipped_items: int = 0
    document_json: str | None = None
    # Docling's confidence scores, when the engine returned any (#confidence).
    confidence: DocumentConfidence | None = None


@dataclass(frozen=True)
class ChunkingOptions:
    chunker_type: str = "hybrid"  # "hybrid", "hierarchical", "page"
    max_tokens: int = 512
    merge_peers: bool = True
    repeat_table_header: bool = True

    def is_default(self) -> bool:
        """Return True if all options match their defaults."""
        return self == ChunkingOptions()


@dataclass(frozen=True)
class ChunkBbox:
    page: int
    bbox: list[float]  # [left, top, right, bottom] in TOPLEFT origin


@dataclass(frozen=True)
class ChunkDocItem:
    """Source element referenced by a chunk. Enables Neo4j DERIVED_FROM edges."""

    self_ref: str
    label: str


@dataclass(frozen=True)
class ChunkResult:
    text: str
    headings: list[str] = field(default_factory=list)
    source_page: int | None = None
    token_count: int = 0
    bboxes: list[ChunkBbox] = field(default_factory=list)
    doc_items: list[ChunkDocItem] = field(default_factory=list)


@dataclass(frozen=True)
class IngestionSource:
    """The document whose chunks are being indexed."""

    doc_id: str
    filename: str
    binary_hash: str | None = None


# --- Chunk pushes to a store ---------------------------------------------------


@dataclass(frozen=True)
class ChunkDiff:
    """Where one chunk stands against the last push to a store."""

    chunk_id: str
    status: str  # "added" | "modified" | "unchanged" | "removed"
    text_diff: str | None = None


@dataclass(frozen=True)
class ChunkPushOutcome:
    """A push that went through: its audit row, embeddings written, tokens sent."""

    push_id: str
    embeds: int
    tokens: int


@dataclass(frozen=True)
class ChunkPushEntry:
    """One push in a document's history, with the store it went to.

    The store's slug, name and kind are None once its row is gone.
    """

    id: str
    document_id: str
    store_id: str
    store_slug: str | None
    store_name: str | None
    store_kind: str | None
    chunkset_hash: str
    chunk_count: int
    pushed_at: datetime | None


@dataclass(frozen=True)
class ChunkPushPage:
    """A page of a document's push history, newest first."""

    items: list[ChunkPushEntry]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Graph payload (#audit-01) — wire-ready cytoscape projection of a document.
# Moved here from `infra.neo4j.queries` so it can be the return type of the
# `GraphReader` domain port without dragging Neo4j typing into the domain
# layer.
# ---------------------------------------------------------------------------


@dataclass
class GraphPayload:
    """Cytoscape-shaped projection of a document's structure.

    Produced by `Neo4jGraphReader` (reads from the graph store after the
    Maintain step) and serialized uniformly by the `/graph` API layer.
    """

    doc_id: str
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    node_count: int
    edge_count: int
    truncated: bool
    page_count: int
