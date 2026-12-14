"""Link 3 of the proof of a citation (#490): is the text under the passage a
faithful reading of the page?

Only a product that owns the parse can say. Studio knows, for the page and
the element of a citation: the confidence Docling had in its own reading
(`domain.confidence`), whether a reader marked the page verified
(`domain.page_review`), and whether a reader corrected the element in the
editor. The first rule that applies gives the status:

    checked      the page is marked verified, and was not modified since
    corrected    a saved edit changed the text of the element
    fragile      a score Docling gave the page (ocr, parse, layout) or the
                 block is under the one from which it calls a page good
    unmeasured   Docling gave this page no score
    sound        otherwise

The boundary is Docling's own (`GOOD_FROM`), the one the Confidence panel
points blocks out under. The reasons are what was observed, whatever the
status: a table is never measured by Docling, words that are not in the text
layer of the PDF were read by OCR or not at all.

What is known per page only: whether OCR ran (Docling scores it by page, and
its documents do not say which element came from OCR). What is known with
the local engine only: the score of a block.

Pure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from domain.analysis_editing import resolve_active_edit_commands
from domain.confidence import GOOD_FROM
from domain.sentences import TABLE_LABELS
from domain.spans import parse_span

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from domain.analysis_editing import StoredEditCommand
    from domain.ask import AskCitation
    from domain.confidence import PageConfidence
    from domain.evidence import PassageProof
    from domain.page_review import PageReview

Extraction = Literal["checked", "corrected", "sound", "fragile", "unmeasured"]

# The page scores a citation is judged on; `table` is never filled by Docling.
_PAGE_SCORES = ("ocr", "parse", "layout")
# Everything `ExtractionProof.reasons` can hold: what was observed of the
# reading, whatever the status it adds up to.
EXTRACTION_REASONS: tuple[str, ...] = (
    *(f"{name}_low" for name in _PAGE_SCORES),
    "block_low",
    "table_not_measured",
    "not_in_text_layer",
)
# A block score belongs to an element when their boxes overlap at least this
# much: the rule the Confidence panel draws them by.
MATCH_IOU = 0.85
# The saved edits that change what an element says.
_CORRECTIONS = frozenset({"replaceText", "mergeText", "editTable"})


@dataclass(frozen=True)
class ExtractionSignals:
    """What Studio knows of the reading of one analysis, as a turn read it."""

    # Docling's scores by page; empty when it measured nothing.
    pages: Mapping[int, PageConfidence] = field(default_factory=dict)
    # The pages a reader marked verified.
    reviews: Mapping[int, PageReview] = field(default_factory=dict)
    # The elements whose text a saved edit changed.
    edited_refs: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ExtractionProof:
    status: Extraction
    # Of `EXTRACTION_REASONS`.
    reasons: tuple[str, ...] = ()
    # OCR ran on regions of the page.
    ocr: bool = False
    # The scores of the page that exist, by criterion.
    scores: Mapping[str, float] = field(default_factory=dict)
    # The layout score of the block of the element.
    block: float | None = None


def judge_extraction(
    signals: ExtractionSignals, citation: AskCitation, passage: PassageProof
) -> ExtractionProof:
    """How far the text under a citation can be trusted."""
    page = signals.pages.get(citation.page) if citation.page is not None else None
    scores = {name: getattr(page, name) for name in _PAGE_SCORES} if page else {}
    scores = {name: score for name, score in scores.items() if score is not None}
    block = _find_block_score(page, citation.bbox) if page else None
    low = [f"{name}_low" for name, score in scores.items() if score < GOOD_FROM]
    if block is not None and block < GOOD_FROM:
        low.append("block_low")
    reasons = list(low)
    if citation.label in TABLE_LABELS:
        reasons.append("table_not_measured")
    if not passage.on_page:
        reasons.append("not_in_text_layer")
    review = signals.reviews.get(citation.page) if citation.page is not None else None
    return ExtractionProof(
        status=_judge_status(
            checked=review is not None and not review.modified_since,
            corrected=_is_edited(signals.edited_refs, citation.ref),
            fragile=bool(low),
            measured=bool(scores),
        ),
        reasons=tuple(reasons),
        ocr="ocr" in scores,
        scores=scores,
        block=block,
    )


def _judge_status(*, checked: bool, corrected: bool, fragile: bool, measured: bool) -> Extraction:
    if checked:
        return "checked"
    if corrected:
        return "corrected"
    if fragile:
        return "fragile"
    return "sound" if measured else "unmeasured"


def _is_edited(edited_refs: frozenset[str], ref: str) -> bool:
    """Whether the element cited, or an end of the run it is, was corrected."""
    return bool(edited_refs.intersection(parse_span(ref) or (ref,)))


def _find_block_score(
    page: PageConfidence, box: tuple[float, float, float, float] | None
) -> float | None:
    """The score of the block that is the element: the one whose box
    overlaps it best, when it does by `MATCH_IOU`."""
    if box is None:
        return None
    overlaps = [(_overlap(box, block.bbox), block.score) for block in page.blocks]
    best = max(overlaps, default=(0.0, 0.0))
    return best[1] if best[0] >= MATCH_IOU else None


def _overlap(a: Sequence[float], b: Sequence[float]) -> float:
    """Intersection over union of two boxes `(left, top, right, bottom)`."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared
    return shared / union if union > 0 else 0.0


def list_edited_refs(
    commands: list[StoredEditCommand], editor_model: Mapping[str, Any]
) -> frozenset[str]:
    """The elements whose text the saved edits of an analysis changed, as
    its edited document names them.

    Every edit names its elements by ids that do not move (`elementId`,
    `elementIds`); the editor model says which element each id is now. An
    edit that was reverted counts for nothing, and neither does an element
    that is gone.

    Raises:
        AnalysisEditError: the saved edits cannot be read.
    """
    active, _ = resolve_active_edit_commands(commands)
    edited = {
        str(element_id)
        for command in active
        if command.command_type in _CORRECTIONS
        for element_id in (command.payload.get("elementId"), *_list(command.payload))
        if element_id
    }
    elements = editor_model.get("elements") or []
    return frozenset(
        str(element["selfRef"])
        for element in elements
        if isinstance(element, dict) and element.get("id") in edited and element.get("selfRef")
    )


def _list(payload: Mapping[str, Any]) -> list[Any]:
    ids = payload.get("elementIds")
    return ids if isinstance(ids, list) else []
