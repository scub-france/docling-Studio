"""How a chat turn is written in its row (#487): the JSON of what it showed,
of its perimeter, of how it ended.

Written whole, read back key by key with a default for each: a row written
by another build of the application, with a field more or a field less, is
still a turn. A value that is not JSON at all reads as nothing, with a
warning: the question and how the turn ended are columns of their own, and
stay readable.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from domain.ask import AskMark
from domain.chat_events import TurnDurations
from domain.chat_failures import TurnFailure
from domain.chat_view import (
    EMPTY_VIEW,
    ChatCitation,
    ChatSources,
    CitationCounts,
    ClaimCounts,
    Coverage,
    DocumentCandidate,
    DocumentCoverage,
    SectionCandidate,
    SectionRead,
    Sent,
    SkippedDocument,
    TurnSummary,
    TurnView,
)
from domain.perimeter import Perimeter, PerimeterSnapshot
from persistence.chat_proof_codec import (
    load_certainty,
    load_claims,
    load_proof,
    load_rechecks,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.chat import DocumentPin
    from domain.proof import Rechecked

logger = logging.getLogger(__name__)

# The keys of each object, and what a row without one reads as.
_COVERAGE = {
    "sections_read": 0,
    "sections_total": 0,
    "tokens_read": 0,
    "tokens_total": 0,
    "percent": 0,
}
_DOCUMENT = {
    "label": "",
    "document_id": "",
    "analysis_id": "",
    "applied_sequence": 0,
    "title": "",
    "filename": "",
    "page_count": None,
    "section_count": 0,
    "rank": 0,
    "score": 0.0,
    "kept": False,
    "reason": None,
}
_SKIPPED = {"document_id": "", "title": "", "reason": "load_failed"}
_PLACE = {"label": "", "document_id": "", "ref": "", "title": "", "position": 0}
_PAGES = {"page_start": 1, "page_end": 1}
_CANDIDATE = {**_PLACE, **_PAGES, "breadcrumb": "", "est_tokens": 0, "rank": 0, "score": 0.0}
_READ = {**_PLACE, **_PAGES, "order": 0, "round": 1, "analysis_id": "", "tokens": 0}
_DOCUMENT_COVERAGE = {
    **_COVERAGE,
    "label": "",
    "document_id": "",
    "analysis_id": "",
    "unreadable_sections": 0,
}
_CITATION = {
    "n": 0,
    "label": "",
    "document_id": "",
    "analysis_id": "",
    "applied_sequence": 0,
    "document_title": "",
    "ref": "",
    "element_label": "",
    "section_ref": "",
    "section_title": "",
    "section_position": 0,
    "page": None,
    "quote": "",
}
_SENT = {"provider": None, "sections": 0, "documents": 0}
_SUMMARY = {"documents_read": 0, "sections_read": 0, "sections_total": 0, "dropped_markers": 0}
_COUNTS = {"total": 0, "solid": 0, "uncertain": 0}
_CLAIM_COUNTS = {"total": 0, "unsourced": 0}
_DURATIONS = {
    "selection": 0,
    "ranking": 0,
    "reading": 0,
    "answering": 0,
    "proving": 0,
    "total": 0,
}
_SNAPSHOT = {"kind": "library", "label": "", "size": 0, "preparing": 0}
_VIEW_SCALARS = {
    "last_event_id": 0,
    "standalone": None,
    "answer": "",
    "relates_method": None,
    "confidence": None,
    "ranked": 0,
    "not_shown": 0,
    "section_count": 0,
    "unreadable_sections": 0,
    "found": None,
}


def dump(value: Any) -> str:
    """A value object as the JSON of a column."""
    return json.dumps(asdict(value), ensure_ascii=False)


def dump_pins(pins: Sequence[DocumentPin]) -> str:
    return json.dumps([asdict(pin) for pin in pins], ensure_ascii=False)


def _load(text: str | None) -> Any:
    try:
        return json.loads(text) if text else None
    except ValueError:
        logger.warning("A column of a chat turn is not JSON and reads as empty", exc_info=True)
        return None


def _pick(data: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    return {key: data.get(key, default) for key, default in defaults.items()}


def _objects(items: Any) -> list[dict[str, Any]]:
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _to_sources(data: Any) -> ChatSources | None:
    if not isinstance(data, dict):
        return None
    totals = data.get("totals")
    return ChatSources(
        totals=Coverage(**_pick(totals if isinstance(totals, dict) else {}, _COVERAGE)),
        by_document=tuple(
            DocumentCoverage(
                **_pick(item, _DOCUMENT_COVERAGE),
                cited=tuple(item.get("cited") or ()),
                read_uncited=tuple(item.get("read_uncited") or ()),
            )
            for item in _objects(data.get("by_document"))
        ),
    )


def _to_box(value: Any) -> tuple[float, float, float, float] | None:
    return tuple(value) if isinstance(value, list) and len(value) == 4 else None


def _to_citation(data: dict[str, Any]) -> ChatCitation:
    proof = load_proof(data.get("proof"))
    marks = [(mark.get("page"), _to_box(mark.get("rect"))) for mark in _objects(data.get("marks"))]
    return ChatCitation(
        **_pick(data, _CITATION),
        bbox=_to_box(data.get("bbox")),
        marks=tuple(AskMark(page, rect) for page, rect in marks if page and rect),
        proof=proof,
        certainty=load_certainty(data.get("certainty"), proof),
    )


def _to_summary(data: Any) -> TurnSummary | None:
    if not isinstance(data, dict):
        return None
    citations, claims = data.get("citations"), data.get("claims")
    return TurnSummary(
        **_pick(data, _SUMMARY),
        citations=CitationCounts(
            **_pick(citations if isinstance(citations, dict) else {}, _COUNTS)
        ),
        claims=ClaimCounts(**_pick(claims if isinstance(claims, dict) else {}, _CLAIM_COUNTS)),
    )


def _to_read(data: dict[str, Any]) -> SectionRead:
    return SectionRead(**_pick(data, _READ), element_refs=tuple(data.get("element_refs") or ()))


def load_view(text: str | None) -> TurnView:
    """What a turn showed; nothing for a turn stored before it showed anything."""
    data = _load(text)
    if not isinstance(data, dict):
        return EMPTY_VIEW
    summary, sent = data.get("summary"), data.get("sent")
    return TurnView(
        **_pick(data, _VIEW_SCALARS),
        documents=tuple(
            DocumentCandidate(**_pick(item, _DOCUMENT)) for item in _objects(data.get("documents"))
        ),
        skipped=tuple(
            SkippedDocument(**_pick(item, _SKIPPED)) for item in _objects(data.get("skipped"))
        ),
        candidates=tuple(
            SectionCandidate(**_pick(item, _CANDIDATE), snippet=item.get("snippet", ""))
            for item in _objects(data.get("candidates"))
        ),
        reads=tuple(_to_read(item) for item in _objects(data.get("reads"))),
        citations=tuple(_to_citation(item) for item in _objects(data.get("citations"))),
        sources=_to_sources(data.get("sources")),
        claims=load_claims(data.get("claims")),
        summary=_to_summary(summary),
        sent=Sent(**_pick(sent, _SENT)) if isinstance(sent, dict) else None,
    )


def load_snapshot(text: str) -> PerimeterSnapshot:
    data = _load(text)
    return PerimeterSnapshot(**_pick(data if isinstance(data, dict) else {}, _SNAPSHOT))


def load_perimeter(text: str) -> Perimeter:
    """The perimeter of a conversation; the library when the row holds none
    that can be read."""
    data = _load(text)
    try:
        return Perimeter(**_pick(data, {"kind": "library", "tag_key": None, "document_id": None}))
    except (ValueError, AttributeError):
        logger.warning("A stored perimeter cannot be read: the library instead", exc_info=True)
        return Perimeter("library")


def load_failure(text: str | None) -> TurnFailure | None:
    data = _load(text)
    if not isinstance(data, dict):
        return None
    return TurnFailure(code=data.get("code", "internal"), message=data.get("message", ""))


def load_durations(text: str | None) -> TurnDurations | None:
    data = _load(text)
    return TurnDurations(**_pick(data, _DURATIONS)) if isinstance(data, dict) else None


def load_labels(text: str | None) -> dict[str, str]:
    data = _load(text)
    return {str(key): str(label) for key, label in data.items()} if isinstance(data, dict) else {}


def load_turn_rechecks(text: str | None) -> dict[int, Rechecked]:
    """What the re-checks of a turn found; nothing for a turn never re-checked."""
    return load_rechecks(_load(text))
