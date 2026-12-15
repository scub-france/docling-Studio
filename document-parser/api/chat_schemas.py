"""Wire models of the turns of the Chat API (#487, docs/design/chat-tab.md
§9.4). The conversations they belong to are `api/chat_conversation_schemas.py`.

A stored turn and the events of a running one (`api/chat_event_schemas.py`)
carry the same objects under the same names: a client that applies the
events of a turn one by one ends with the `TurnResponse` its conversation
returns.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING

from api.chat_citation_schemas import CitationResponse, SentResponse
from api.chat_proof_schemas import (
    AnchorStateResponse,
    CertaintyResponse,
    ClaimResponse,
    TurnSummaryResponse,
)
from api.schemas import _CamelModel
from domain.chat import TurnLevel, TurnStatus
from domain.chat_failures import FailureCode
from domain.chat_view import KeptReason, SelectionConfidence, SkippedReason
from domain.perimeter import PerimeterKind
from domain.proof import JUST_READ, RelatesMethod

if TYPE_CHECKING:
    from collections.abc import Mapping

    from domain.chat import ChatTurn
    from domain.chat_failures import TurnFailure
    from domain.chat_standing import StandingTurn
    from domain.proof import AnchorCheck


class AskTurnRequest(_CamelModel):
    # Made by the client: sending the same one again starts nothing.
    turn_id: str
    question: str


class PerimeterSnapshotResponse(_CamelModel):
    kind: PerimeterKind
    label: str
    size: int
    preparing: int


class DocumentCandidateResponse(_CamelModel):
    label: str
    document_id: str
    analysis_id: str
    applied_sequence: int
    title: str
    filename: str
    page_count: int | None
    section_count: int
    rank: int
    score: float
    kept: bool
    reason: KeptReason | None


class SkippedDocumentResponse(_CamelModel):
    document_id: str
    title: str
    reason: SkippedReason


class SectionCandidateResponse(_CamelModel):
    label: str
    document_id: str
    ref: str
    title: str
    breadcrumb: str
    position: int
    page_start: int
    page_end: int
    est_tokens: int
    rank: int
    score: float
    snippet: str


class SectionReadResponse(_CamelModel):
    order: int
    round: int
    label: str
    document_id: str
    analysis_id: str
    ref: str
    title: str
    position: int
    page_start: int
    page_end: int
    tokens: int
    element_refs: list[str]


class CoverageResponse(_CamelModel):
    sections_read: int
    sections_total: int
    tokens_read: int
    tokens_total: int
    percent: int


class DocumentCoverageResponse(CoverageResponse):
    label: str
    document_id: str
    analysis_id: str
    unreadable_sections: int
    # The numbers of the citations that are in this document, and the
    # sections read of it that the answer does not cite.
    cited: list[int]
    read_uncited: list[str]


class SourcesResponse(_CamelModel):
    totals: CoverageResponse
    by_document: list[DocumentCoverageResponse]


class TurnFailureResponse(_CamelModel):
    code: FailureCode
    message: str
    retryable: bool

    @classmethod
    def from_failure(cls, failure: TurnFailure) -> TurnFailureResponse:
        return cls(code=failure.code, message=failure.message, retryable=failure.retryable)


# --- Conversations and their turns ---------------------------------------------


class TurnResponse(_CamelModel):
    """A turn as it is now: stored, or built by the events sent so far. To
    follow one that runs, subscribe after `lastEventId`."""

    id: str
    conversation_id: str
    position: int
    status: TurnStatus
    last_event_id: int
    level: TurnLevel
    model_id: str | None
    question: str
    # The question as it was rewritten to stand alone, when that differs.
    standalone: str | None
    perimeter: PerimeterSnapshotResponse
    created_at: datetime
    confidence: SelectionConfidence | None
    ranked: int
    not_shown: int
    documents: list[DocumentCandidateResponse]
    skipped: list[SkippedDocumentResponse]
    section_count: int
    unreadable_sections: int
    candidates: list[SectionCandidateResponse]
    reads: list[SectionReadResponse]
    # The answer as written so far, with its marks; kept by a turn that
    # failed or was stopped.
    answer: str
    citations: list[CitationResponse]
    # The sentences of the answer, once it was proved, and how the relation
    # of each to its passages was looked at.
    claims: list[ClaimResponse]
    relates_method: RelatesMethod | None
    sources: SourcesResponse | None
    found: bool | None
    summary: TurnSummaryResponse | None
    sent: SentResponse | None
    failure: TurnFailureResponse | None
    finished_at: datetime | None

    @classmethod
    def from_turn(
        cls, turn: ChatTurn, anchors: Mapping[int, AnchorCheck] | None = None
    ) -> TurnResponse:
        """`anchors`: where each citation stands now, by its number; one
        that is not there was read just now."""
        standing = anchors or {}
        shown = asdict(turn.view) | {
            "citations": [
                CitationResponse.from_citation(c, standing.get(c.n, JUST_READ))
                for c in turn.view.citations
            ]
        }
        return cls(
            id=turn.id,
            conversation_id=turn.conversation_id,
            position=turn.position,
            status=turn.status,
            level=turn.level,
            model_id=turn.model_id,
            question=turn.question,
            perimeter=asdict(turn.perimeter),
            created_at=turn.created_at,
            failure=TurnFailureResponse.from_failure(turn.failure) if turn.failure else None,
            finished_at=turn.finished_at,
            **shown,
        )


class RecheckedCitationResponse(_CamelModel):
    n: int
    anchor_state: AnchorStateResponse
    # What the citation adds up to with it: uncertain, for `changed_since`,
    # when the document no longer holds the passage.
    certainty: CertaintyResponse


class TurnRecheckResponse(_CamelModel):
    """The citations of a turn once their passages were looked for again."""

    citations: list[RecheckedCitationResponse]
    # The counts of the turn with them; null for a turn that did not complete.
    summary: TurnSummaryResponse | None

    @classmethod
    def from_turn(cls, read: StandingTurn) -> TurnRecheckResponse:
        view = read.turn.view
        return cls(
            citations=[
                RecheckedCitationResponse(
                    n=citation.n,
                    anchor_state=AnchorStateResponse.from_check(
                        read.anchors.get(citation.n, JUST_READ)
                    ),
                    certainty=asdict(citation.certainty),
                )
                for citation in view.citations
            ],
            summary=asdict(view.summary) if view.summary else None,
        )


class TurnAdmissionResponse(_CamelModel):
    turn: TurnResponse


class TurnStatusResponse(_CamelModel):
    status: TurnStatus
