"""A citation of a chat answer on the wire (#489, docs/design/chat-tab.md §7.2).

`quote` is the document's own text, found by the server. The words a model
gave are never sent: when the document does not hold them the citation says
so (`proof.passage.anchoring: "mismatch"`) and shows the passage pointed at.
`proof` and `certainty` are in `api/chat_proof_schemas.py`.

`anchor` is what binds the citation to the text the turn read: with
`analysisId` and `ref`, the saved-edit sequence and the hash of the passage.
`anchorState` says where that text stands now (#493): in an event, where it
was read just now, it is always `current`; in a stored turn it is judged
each time the conversation is read.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from api.chat_proof_schemas import (
    AnchorStateResponse,
    CertaintyResponse,
    CitationProofResponse,
)
from api.schemas import _CamelModel
from domain.proof import JUST_READ

if TYPE_CHECKING:
    from domain.chat_view import ChatCitation
    from domain.proof import AnchorCheck


class MarkResponse(_CamelModel):
    page: int
    # Fractions of the page from its top-left corner: left, top, right, bottom.
    rect: tuple[float, float, float, float]


class CitationAnchorResponse(_CamelModel):
    applied_sequence: int
    passage_hash: str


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
    certainty: CertaintyResponse
    # Where it stands against its document now. A citation of a turn that
    # runs was read just now: `current`, never re-checked.
    anchor_state: AnchorStateResponse

    @classmethod
    def from_citation(
        cls, citation: ChatCitation, anchor: AnchorCheck = JUST_READ
    ) -> CitationResponse:
        passage = citation.proof.passage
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
            proof=CitationProofResponse.from_citation(citation),
            certainty=asdict(citation.certainty),
            anchor_state=AnchorStateResponse.from_check(anchor),
        )


class SentResponse(_CamelModel):
    """What was sent to the model that wrote the answer, and to whom when
    it is outside this machine."""

    provider: str | None
    sections: int
    documents: int
