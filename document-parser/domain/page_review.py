"""Verified pages of an analysis (#459).

A reader marks a page verified once it has been checked against the PDF. The
mark keeps a fingerprint of what the page held at that moment: when a later
edit changes the page, the fingerprint no longer matches and the page reads
"modified since" until it is verified again, or until the edit is reverted.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime

# Coordinates are compared to the hundredth of a point: a Docling document
# that went through a JSON round trip must fingerprint the same.
_BBOX_DECIMALS = 2


class PageReviewError(Exception):
    """A page cannot be marked: the request does not fit the analysis."""


class PageReviewNotFoundError(PageReviewError):
    """The analysis, or the page in it, does not exist."""


class PageReviewUnavailableError(PageReviewError):
    """The analysis has no result to verify yet."""


@dataclass(frozen=True)
class PageReview:
    """One page of an analysis, marked verified."""

    analysis_id: str
    page_number: int
    # Fingerprint of the page when it was verified (`hash_page`).
    content_hash: str
    verified_at: datetime
    # The page no longer holds what was verified.
    modified_since: bool = False
    verified_by_user_id: str | None = None
    verified_by_name: str | None = None


@dataclass(frozen=True)
class PageReviewState:
    """Where the verification of an analysis stands."""

    analysis_id: str
    page_count: int
    reviews: tuple[PageReview, ...]

    @property
    def verified_count(self) -> int:
        """Pages verified and unchanged since."""
        return sum(1 for review in self.reviews if not review.modified_since)


def hash_page(page: dict[str, Any]) -> str:
    """Fingerprint of what a page holds: its elements, in reading order.

    Covers what a reader checks (kind, heading level, text, place on the
    page) and leaves out `self_ref`: deleting an element elsewhere renumbers
    the references of a page nobody touched.
    """
    elements = [
        [
            element.get("type", ""),
            element.get("level", 0),
            element.get("content", ""),
            [round(float(value), _BBOX_DECIMALS) for value in element.get("bbox", [])],
        ]
        for element in page.get("elements", [])
    ]
    encoded = json.dumps(elements, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def hash_pages(pages_json: str | None) -> dict[int, str]:
    """The fingerprint of every page of a result, by page number."""
    pages = json.loads(pages_json) if pages_json else []
    return {int(page["page_number"]): hash_page(page) for page in pages}
