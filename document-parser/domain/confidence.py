"""Confidence scores Docling computes while it converts a document.

Docling rates each page on up to four criteria, each between 0 and 1:

- parse: quality of the text read from the PDF itself;
- layout: how sure the layout model is of the blocks it cut the page into;
- ocr: how sure OCR is of the characters, on the regions that went through it;
- table: reserved by Docling, which does not fill it today.

A criterion Docling did not measure on a page is `None`, never 0. The local
engine also knows the layout score of each block; Docling Serve only returns
the page scores.

Means and grades are computed here, from the page scores, with Docling's own
rules, so that both engines and a document converted in page batches read the
same way.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

Grade = Literal["poor", "fair", "good", "excellent"]

CRITERIA: tuple[str, ...] = ("parse", "layout", "ocr", "table")

# Docling's own thresholds (`PageConfidenceScores._score_to_grade`).
_FAIR_FROM = 0.5
GOOD_FROM = 0.8
_EXCELLENT_FROM = 0.9


@dataclass(frozen=True)
class BlockConfidence:
    """Layout score of one block. `bbox` is [left, top, right, bottom] in page
    points, top-left origin: the same frame as `PageElement.bbox`, which is
    how a block is matched to the element drawn on the page."""

    bbox: list[float]
    score: float


@dataclass(frozen=True)
class PageConfidence:
    page_number: int
    parse: float | None = None
    layout: float | None = None
    ocr: float | None = None
    table: float | None = None
    blocks: list[BlockConfidence] = field(default_factory=list)

    def mean(self) -> float | None:
        return _mean(getattr(self, name) for name in CRITERIA)


@dataclass(frozen=True)
class DocumentConfidence:
    pages: list[PageConfidence]

    def mean(self) -> float | None:
        """Mean of the page means, as Docling computes its document score."""
        return _mean(page.mean() for page in self.pages)

    def criterion(self, name: str) -> float | None:
        """Mean of one criterion over the pages where it was measured."""
        return _mean(getattr(page, name) for page in self.pages)


def clean_score(value: object) -> float | None:
    """A score as Docling may hand it over (None, NaN, "NaN", a numpy float)
    turned into a float between 0 and 1, or None when it carries no value."""
    if value is None or isinstance(value, bool):
        return None
    try:
        score = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if math.isnan(score) or math.isinf(score):
        return None
    return min(1.0, max(0.0, score))


def grade_of(score: float | None) -> Grade | None:
    if score is None:
        return None
    if score < _FAIR_FROM:
        return "poor"
    if score < GOOD_FROM:
        return "fair"
    if score < _EXCELLENT_FROM:
        return "good"
    return "excellent"


def build_confidence(pages: list[PageConfidence]) -> DocumentConfidence | None:
    """Keep the pages that carry at least one score, in page order. None when
    nothing was measured, so that "no scores" has a single representation."""
    kept = [page for page in pages if page.mean() is not None]
    if not kept:
        return None
    return DocumentConfidence(pages=sorted(kept, key=lambda page: page.page_number))


def build_page_confidence(
    page_number: int,
    scores: Mapping[str, object],
    blocks: list[BlockConfidence] | None = None,
) -> PageConfidence:
    """One page of Docling's report (`parse_score`, `layout_score`, …), from
    the library object's fields or from Docling Serve's JSON."""
    return PageConfidence(
        page_number=page_number,
        **{name: clean_score(scores.get(f"{name}_score")) for name in CRITERIA},
        blocks=blocks or [],
    )


def parse_confidence(payload: Mapping[str, object]) -> dict[int, PageConfidence]:
    """The pages of a report as `serialize_confidence` stored it, by page
    number. A page that cannot be read is left out."""
    pages = payload.get("pages")
    read: dict[int, PageConfidence] = {}
    for page in pages if isinstance(pages, list) else []:
        if not isinstance(page, dict) or not isinstance(page.get("page_number"), int):
            continue
        blocks = [
            BlockConfidence(bbox=list(block["bbox"]), score=float(block["score"]))
            for block in page.get("blocks") or []
            if isinstance(block, dict) and len(block.get("bbox") or []) == 4 and "score" in block
        ]
        read[page["page_number"]] = PageConfidence(
            page_number=page["page_number"],
            **{name: clean_score(page.get(name)) for name in CRITERIA},
            blocks=blocks,
        )
    return read


def merge_confidence(parts: list[DocumentConfidence | None]) -> DocumentConfidence | None:
    """Scores of a document converted in page batches: every page is in
    exactly one batch, so the pages are simply put back together."""
    return build_confidence([page for part in parts if part is not None for page in part.pages])


def report_page_offset(report_pages: Iterable[int], document_pages: Iterable[int]) -> int:
    """Docling has numbered the pages of its confidence report from 0 in some
    versions and from 1 in others, while the document numbers them from 1.
    What to add to a page number of the report to get the document's: 1 when
    the report starts exactly one page before the document, else 0."""
    report, document = list(report_pages), list(document_pages)
    if not report or not document:
        return 0
    return 1 if min(report) == min(document) - 1 else 0


def shift_to_document_pages[T](scores: dict[int, T], document_pages: list[int]) -> dict[int, T]:
    """`scores` keyed by the document's page numbers (see `report_page_offset`)."""
    return shift_pages(scores, report_page_offset(scores, document_pages))


def shift_pages[T](scores: dict[int, T], offset: int) -> dict[int, T]:
    """`scores` with every page number moved by `offset`."""
    if not offset:
        return scores
    return {page_no + offset: value for page_no, value in scores.items()}


def serialize_confidence(confidence: DocumentConfidence) -> dict:
    """What is stored and sent to the client: the scores with their means and
    grades already worked out."""
    document_mean = confidence.mean()
    payload: dict = {
        "mean": _round(document_mean),
        "grade": grade_of(document_mean),
        **{name: _round(confidence.criterion(name)) for name in CRITERIA},
        "pages": [],
    }
    for page in confidence.pages:
        page_mean = page.mean()
        payload["pages"].append(
            {
                "page_number": page.page_number,
                "mean": _round(page_mean),
                "grade": grade_of(page_mean),
                **{name: _round(getattr(page, name)) for name in CRITERIA},
                "blocks": [
                    {"bbox": [round(v, 2) for v in block.bbox], "score": _round(block.score)}
                    for block in page.blocks
                ],
            }
        )
    return payload


def _mean(values) -> float | None:
    measured = [v for v in values if v is not None]
    if not measured:
        return None
    return sum(measured) / len(measured)


def _round(score: float | None) -> float | None:
    return None if score is None else round(score, 4)
