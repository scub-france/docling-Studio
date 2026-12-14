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

from domain.chat import TurnFailure
from domain.chat_events import TurnDurations
from domain.chat_view import (
    EMPTY_VIEW,
    ChatSources,
    Coverage,
    DocumentCandidate,
    DocumentCoverage,
    SectionCandidate,
    SectionRead,
    SkippedDocument,
    TurnSummary,
    TurnView,
)
from domain.perimeter import Perimeter, PerimeterSnapshot

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.chat import DocumentPin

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
_SUMMARY = {"documents_read": 0, "sections_read": 0, "sections_total": 0}
_DURATIONS = {"selection": 0, "ranking": 0, "reading": 0, "total": 0}
_SNAPSHOT = {"kind": "library", "label": "", "size": 0, "preparing": 0}
_VIEW_SCALARS = {
    "last_event_id": 0,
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
            DocumentCoverage(**_pick(item, _DOCUMENT_COVERAGE))
            for item in _objects(data.get("by_document"))
        ),
    )


def _to_read(data: dict[str, Any]) -> SectionRead:
    return SectionRead(**_pick(data, _READ), element_refs=tuple(data.get("element_refs") or ()))


def load_view(text: str | None) -> TurnView:
    """What a turn showed; nothing for a turn stored before it showed anything."""
    data = _load(text)
    if not isinstance(data, dict):
        return EMPTY_VIEW
    summary = data.get("summary")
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
        sources=_to_sources(data.get("sources")),
        summary=TurnSummary(**_pick(summary, _SUMMARY)) if isinstance(summary, dict) else None,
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
