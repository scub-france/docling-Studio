"""A citation of a chat answer on the wire (#489, docs/design/chat-tab.md §7.2).

`quote` is the document's own text, found by the server. The words a model
gave are never sent: when the document does not hold them the citation says
so (`proof.passage.anchoring: "mismatch"`) and shows the passage pointed at.

`anchor` is what binds the citation to the text the turn read: with
`analysisId` and `ref`, the saved-edit sequence and the hash of the passage.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from api.schemas import _CamelModel
from domain.evidence import Anchoring

if TYPE_CHECKING:
    from domain.chat_view import ChatCitation


class MarkResponse(_CamelModel):
    page: int
    # Fractions of the page from its top-left corner: left, top, right, bottom.
    rect: tuple[float, float, float, float]


class CitationAnchorResponse(_CamelModel):
    applied_sequence: int
    passage_hash: str


class PassageProofResponse(_CamelModel):
    anchoring: Anchoring
    on_page: bool


class CitationProofResponse(_CamelModel):
    # Link 1: how the passage was obtained.
    passage: PassageProofResponse


class CitationResponse(_CamelModel):
    n: int
    label: str
    document_id: str
    analysis_id: str
    document_title: str
    ref: str
    element_label: str
    section_ref: str
    section_title: str
    section_position: int
    page: int | None
    # Page points from the top-left corner: left, top, right, bottom.
    bbox: tuple[float, float, float, float] | None
    quote: str
    marks: list[MarkResponse]
    anchor: CitationAnchorResponse
    proof: CitationProofResponse

    @classmethod
    def from_citation(cls, citation: ChatCitation) -> CitationResponse:
        passage = citation.passage
        return cls(
            n=citation.n,
            label=citation.label,
            document_id=citation.document_id,
            analysis_id=citation.analysis_id,
            document_title=citation.document_title,
            ref=citation.ref,
            element_label=citation.element_label,
            section_ref=citation.section_ref,
            section_title=citation.section_title,
            section_position=citation.section_position,
            page=citation.page,
            bbox=citation.bbox,
            quote=citation.quote,
            marks=[MarkResponse(page=mark.page, rect=mark.rect) for mark in citation.marks],
            anchor=CitationAnchorResponse(
                applied_sequence=citation.applied_sequence, passage_hash=passage.passage_hash
            ),
            proof=CitationProofResponse(
                passage=PassageProofResponse(anchoring=passage.anchoring, on_page=passage.on_page)
            ),
        )


class SentResponse(_CamelModel):
    """What was sent to the model that wrote the answer, and to whom when
    it is outside this machine."""

    provider: str | None
    sections: int
    documents: int
