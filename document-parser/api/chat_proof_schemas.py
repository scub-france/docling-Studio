"""The proof of a citation on the wire (#490, docs/design/chat-tab.md §6, §7.2).

    proof: { passage, extraction, figures, missingFigures, relates }
    certainty: { level, reasons }
    anchorState: { state, recheck }

`passage` and `extraction` are known when a citation is sent. `passage`
says how the text shown was obtained, and where in it the words the model
pointed with stand: places in the document's text, never the model's words. `figures`
and `relates` are null until `proof.updated`, which comes once the answer
is whole and may turn a citation from solid to uncertain, never the other
way round. Every reason of `certainty` names the link that raised it.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING

from api.schemas import _CamelModel
from domain.evidence import Anchoring
from domain.extraction import Extraction
from domain.figures import FiguresCheck
from domain.proof import (
    JUST_READ,
    AnchorState,
    CertaintyLevel,
    Reason,
    Recheck,
    Relates,
    RelatesMethod,
)

if TYPE_CHECKING:
    from domain.chat_events import ProofUpdated
    from domain.chat_view import ChatCitation
    from domain.proof import AnchorCheck


class PassageProofResponse(_CamelModel):
    anchoring: Anchoring
    on_page: bool
    # Where the words the model pointed with stand in `quote`: the place of
    # the first character and one past the last, counted in characters. Null
    # when it gave none, or words the document does not hold.
    pointed: tuple[int, int] | None


class ExtractionProofResponse(_CamelModel):
    status: Extraction
    # What was observed: "ocr_low", "parse_low", "layout_low", "block_low",
    # "table_not_measured", "not_in_text_layer".
    reasons: list[str]
    # OCR ran on regions of the page.
    ocr: bool
    # Docling's scores of the page that exist: parse, layout, ocr.
    scores: dict[str, float]
    # The layout score of the block; null when it is not known.
    block: float | None


class CloserPassageResponse(_CamelModel):
    ref: str
    # The label of its document.
    label: str


class RelatesProofResponse(_CamelModel):
    status: Relates
    # A passage read that stands closer to the sentence, when it is weak.
    closer: CloserPassageResponse | None


class CitationProofResponse(_CamelModel):
    # Link 1: how the passage was obtained.
    passage: PassageProofResponse
    # Link 3: how far the reading of the page can be trusted.
    extraction: ExtractionProofResponse
    # Link 2, null until the answer is whole: the figures of the sentence
    # against the passage, and where the passage stands for the ranker.
    figures: FiguresCheck | None
    missing_figures: list[str]
    relates: RelatesProofResponse | None

    @classmethod
    def from_citation(cls, citation: ChatCitation) -> CitationProofResponse:
        proof = citation.proof
        return cls(
            passage=PassageProofResponse(
                anchoring=proof.passage.anchoring,
                on_page=proof.passage.on_page,
                pointed=proof.passage.pointed,
            ),
            extraction=asdict(proof.extraction),
            figures=proof.figures,
            missing_figures=list(proof.missing_figures),
            relates=asdict(proof.relates) if proof.relates else None,
        )


class CertaintyResponse(_CamelModel):
    level: CertaintyLevel
    reasons: list[Reason]


class RecheckResponse(_CamelModel):
    """What looking for the passage again found (#493), in the document as
    it is now."""

    result: Recheck
    # The analysis it was looked for in: the document's current one.
    analysis_id: str
    # Where the passage is now, when it moved.
    ref: str | None
    page: int | None
    checked_at: datetime


class AnchorStateResponse(_CamelModel):
    """Where a citation stands against its document as it is now (#493).

    `state` costs nothing to know and is said with every stored turn:
    `current`, `edited` (an edit was saved since), `superseded` (another
    analysis is current), `gone` (the document is deleted). `recheck` is the
    last time the passage was looked for again, null when it never was or
    when the document has moved since."""

    state: AnchorState
    recheck: RecheckResponse | None

    @classmethod
    def from_check(cls, anchor: AnchorCheck = JUST_READ) -> AnchorStateResponse:
        found = anchor.recheck
        return cls(
            state=anchor.state,
            recheck=RecheckResponse(
                result=found.result,
                analysis_id=found.against.analysis_id,
                ref=found.ref,
                page=found.page,
                checked_at=found.checked_at,
            )
            if found
            else None,
        )


class ClaimResponse(_CamelModel):
    """A sentence of the answer: where it is in the answer as sent, and the
    citations given for it; none: nothing backs it."""

    index: int
    start: int
    end: int
    cites: list[int]


class ProvedCitationResponse(_CamelModel):
    n: int
    figures: FiguresCheck
    missing_figures: list[str]
    relates: RelatesProofResponse
    certainty: CertaintyResponse


class ProofUpdatedData(_CamelModel):
    claims: list[ClaimResponse]
    citations: list[ProvedCitationResponse]
    relates_method: RelatesMethod

    @classmethod
    def from_event(cls, event: ProofUpdated) -> ProofUpdatedData:
        return cls(
            claims=[asdict(claim) for claim in event.claims],
            citations=[asdict(citation) for citation in event.citations],
            relates_method=event.relates_method,
        )


class CitationCountsResponse(_CamelModel):
    total: int
    solid: int
    uncertain: int


class ClaimCountsResponse(_CamelModel):
    total: int
    unsourced: int


class TurnSummaryResponse(_CamelModel):
    """The line under a finished turn: what it read, what its citations are
    worth, and how many of its sentences nothing backs."""

    documents_read: int
    sections_read: int
    sections_total: int
    citations: CitationCountsResponse
    claims: ClaimCountsResponse
    dropped_markers: int
