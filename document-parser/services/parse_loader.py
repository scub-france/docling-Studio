"""Resolving `(document, version)` to a navigable parse — once, and cached.

Every document-agent use case starts the same way: find the document, pick
the analysis the anchor pins (or the document's current one), and turn its
stored JSON into an index. The stored JSON is the analysis's original result,
never its saved edits: an anchor names an immutable parse. That sequence was duplicated inside each service and is the single
reason they all needed the same three repositories; it lives here instead.

The cache is what makes an anchor cheap to follow. A parse is immutable for a
given analysis id — that is the whole point of pinning the version — so a
cached index can never be stale, only large. Hence two bounds rather than
one: entries, and the source JSON those entries were built from.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.authorization import AccessScope
from domain.parse_index import build_index
from services.navigation_errors import (
    DocumentNotFoundError,
    NavigationServiceError,
    NoParseError,
)

if TYPE_CHECKING:
    from domain.models import Document
    from domain.parse_index import DocumentIndex
    from domain.ports import (
        AnalysisRepository,
        CurrentAnalysisReader,
        DocumentRepository,
        DocumentTreeReader,
    )
    from services.navigation_config import NavigationConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoadedParse:
    """A document, the parse being read, and its navigable index."""

    document: Document
    version_id: str
    index: DocumentIndex


# One request's loads, keyed by (org id, document id, version id or None for the
# current one): a parse, or the error loading it raised.
ParseMemo = dict[tuple[str, str, str | None], "LoadedParse | NavigationServiceError"]


class ParseLoader:
    def __init__(
        self,
        *,
        document_repo: DocumentRepository,
        analysis_repo: AnalysisRepository,
        current_analysis: CurrentAnalysisReader,
        tree_reader: DocumentTreeReader,
        config: NavigationConfig,
    ) -> None:
        self._documents = document_repo
        self._analyses = analysis_repo
        self._current = current_analysis
        self._tree = tree_reader
        self._config = config
        # (org_id, version_id) -> (index, source length). Ordered by recency of use.
        self._cache: OrderedDict[tuple[str, str], tuple[DocumentIndex, int]] = OrderedDict()

    @property
    def documents(self) -> DocumentRepository:
        return self._documents

    async def find_current_parse_ids(
        self, document_ids: list[str], *, scope: AccessScope | None = None
    ) -> dict[str, str]:
        """Each document's current analysis, when it has a parse, batched: for
        callers that need the version a document reads by default rather than
        the one an anchor pins.

        Kept as a forward on purpose: its three callers already hold the loader,
        which holds the resolver, so none of them needs it as a dependency."""
        effective_scope = scope or AccessScope.system_default()
        return await self._current.find_current_parse_ids(document_ids, scope=effective_scope)

    async def load(
        self,
        document_id: str,
        version_id: str | None = None,
        *,
        scope: AccessScope | None = None,
    ) -> LoadedParse:
        """Resolve a document and the parse to read it from.

        `version_id` pins a specific analysis; omitting it takes the
        document's current analysis (the one its state selects). A version that
        belongs to another document is refused rather than silently ignored —
        an anchor that names the wrong parse is a bug in the caller, not a
        fallback case.
        """
        effective_scope = scope or AccessScope.system_default()
        doc = await self._documents.find_by_id(document_id, scope=effective_scope)
        if doc is None:
            raise DocumentNotFoundError(f"Document not found: {document_id}")

        if version_id:
            if (
                await self._analyses.find_parsed_document_id(version_id, scope=effective_scope)
                != document_id
            ):
                raise NoParseError(
                    f"Version {version_id} is not a parse of document {document_id}.",
                    http_status=404,
                )
        else:
            version_id = (
                await self.find_current_parse_ids([document_id], scope=effective_scope)
            ).get(document_id)
            if version_id is None:
                raise NoParseError(
                    f"Document {document_id} has no parsed content to navigate yet. "
                    "Run an analysis in Docling Studio first."
                )

        index = await self._load_index(version_id, scope=effective_scope)
        return LoadedParse(document=doc, version_id=version_id, index=index)

    async def load_once(
        self,
        memo: ParseMemo,
        document_id: str,
        version_id: str | None = None,
        *,
        scope: AccessScope | None = None,
    ) -> LoadedParse:
        """`load`, at most once per (org, document, version) for the request `memo`
        belongs to: a card citing ten passages of one parse looks it up once.
        A failed load is remembered too, and raised again."""
        effective_scope = scope or AccessScope.system_default()
        key = (effective_scope.org_id, document_id, version_id)
        if key not in memo:
            try:
                memo[key] = await self.load(document_id, version_id, scope=effective_scope)
            except NavigationServiceError as exc:
                memo[key] = exc
        loaded = memo[key]
        if isinstance(loaded, NavigationServiceError):
            raise loaded
        return loaded

    async def _load_index(self, version_id: str, *, scope: AccessScope) -> DocumentIndex:
        cache_key = (scope.org_id, version_id)
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._cache.move_to_end(cache_key)
            return cached[0]

        # Only a miss reads the stored JSON — the one heavy column — and the
        # parse is CPU work, kept off the event loop.
        raw = await self._analyses.parse_json(version_id, scope=scope) or "{}"
        index = await asyncio.to_thread(self._build, version_id, raw)
        self._cache[cache_key] = (index, len(raw))
        self._evict()
        return index

    def _build(self, version_id: str, raw: str) -> DocumentIndex:
        try:
            doc_data = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.exception("Invalid document_json for analysis %s", version_id)
            raise NoParseError(
                f"The stored parse for version {version_id} is unreadable.", http_status=500
            ) from exc
        return build_index(doc_data, self._tree)

    def _evict(self) -> None:
        """Drop least-recently-used entries until both bounds hold.

        The newest entry is never evicted: a single parse larger than the byte
        bound must still be navigable, and returning an index the caller
        cannot use would trade a memory problem for a broken read.
        """
        while len(self._cache) > 1 and (
            len(self._cache) > self._config.index_cache_size
            or sum(size for _, size in self._cache.values()) > self._config.index_cache_max_chars
        ):
            evicted, _ = self._cache.popitem(last=False)
            logger.debug("Evicted parse index %s", evicted)
