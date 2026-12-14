"""Small chat values for the tests (#487): one of each event, with nothing
in them a test does not name, and a clock the tests can count on."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from domain.ask import AskMark
from domain.chat import ChatTurn
from domain.chat_events import (
    AnswerDelta,
    CitationAdded,
    DocumentsSelected,
    ProofUpdated,
    ProvedCitation,
    QuestionRewritten,
    RoundStarted,
    SectionOpened,
    SectionsRanked,
    SourcesSummarised,
    TurnCancelled,
    TurnCompleted,
    TurnDurations,
    TurnFailed,
)
from domain.chat_failures import TurnFailure
from domain.chat_view import (
    ChatCitation,
    ChatSources,
    Coverage,
    DocumentCandidate,
    DocumentCoverage,
    SectionCandidate,
    SectionRead,
    Sent,
    SkippedDocument,
    TurnSummary,
)
from domain.claims import Claim
from domain.evidence import PassageProof
from domain.extraction import ExtractionProof
from domain.perimeter import PerimeterSnapshot
from domain.proof import Certainty, CitationProof, RelatesProof, judge_certainty

T0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
ASKED_AT = T0
ENDED_AT = ASKED_AT + timedelta(seconds=2)


class TickingClock:
    """A clock that moves a quarter of a second each time it is read."""

    def __init__(self, start: datetime = T0, step: timedelta = timedelta(milliseconds=250)) -> None:
        self._next = start
        self._step = step

    def __call__(self) -> datetime:
        moment = self._next
        self._next += self._step
        return moment


def make_turn(turn_id: str = "turn-1", conversation_id: str = "conv-1") -> ChatTurn:
    return ChatTurn(
        id=turn_id,
        conversation_id=conversation_id,
        question="How often should the water filter be replaced?",
        level="find",
        perimeter=PerimeterSnapshot(kind="document", label="manual.pdf", size=1),
        created_at=ASKED_AT,
        position=1,
    )


def make_document(label: str = "D1", *, kept: bool = True) -> DocumentCandidate:
    return DocumentCandidate(
        label=label,
        document_id=f"doc-{label}",
        analysis_id=f"analysis-{label}",
        applied_sequence=3,
        title="Heat pump manual",
        filename="manual.pdf",
        page_count=2,
        section_count=5,
        rank=1,
        score=1.0,
        kept=kept,
        reason="perimeter" if kept else None,
    )


def make_read(order: int = 1) -> SectionRead:
    return SectionRead(
        order=order,
        round=1,
        label="D1",
        document_id="doc-D1",
        analysis_id="analysis-D1",
        ref=f"#/texts/{order}",
        title=f"Section {order}",
        position=order,
        page_start=1,
        page_end=1,
        tokens=100,
        element_refs=(f"#/texts/{order}",),
    )


def make_citation(n: int = 1, *, anchoring: str = "exact", claimed: str = "") -> ChatCitation:
    """A citation of the first section read of D1."""
    passage = PassageProof(
        anchoring=anchoring,
        passage_hash="sha256:feed",
        on_page=True,
        claimed=claimed,
        # "water filter every six months", in the quote below.
        pointed=(12, 41) if anchoring == "exact" else None,
    )
    proof = CitationProof(passage=passage, extraction=ExtractionProof("unmeasured"))
    return ChatCitation(
        n=n,
        label="D1",
        document_id="doc-D1",
        analysis_id="analysis-D1",
        applied_sequence=3,
        document_title="Heat pump manual",
        ref="#/texts/1",
        element_label="text",
        section_ref="#/texts/1",
        section_title="Section 1",
        section_position=1,
        page=1,
        bbox=(50.0, 80.0, 550.0, 110.0),
        quote="Replace the water filter every six months.",
        marks=(AskMark(page=1, rect=(0.1, 0.1, 0.9, 0.14)),),
        proof=proof,
        certainty=judge_certainty(proof),
    )


COVERAGE = Coverage(
    sections_read=2, sections_total=5, tokens_read=200, tokens_total=800, percent=25
)
SOURCES = ChatSources(
    totals=COVERAGE,
    by_document=(
        DocumentCoverage(
            label="D1",
            document_id="doc-D1",
            analysis_id="analysis-D1",
            sections_read=2,
            sections_total=5,
            tokens_read=200,
            tokens_total=800,
            percent=25,
            unreadable_sections=1,
        ),
    ),
)
SUMMARY = TurnSummary(documents_read=1, sections_read=2, sections_total=5)
DURATIONS = TurnDurations(selection=10, ranking=20, reading=30, answering=0, proving=0, total=60)
# What a turn no model answered sent to one: nothing.
NOTHING_SENT = Sent(provider=None, sections=0, documents=0)
FAILURE = TurnFailure("ranker_failed", "The sections could not be ranked. Ask again.")

SELECTED = DocumentsSelected(
    confidence="ok",
    ranked=0,
    not_shown=0,
    documents=(make_document(),),
    skipped=(SkippedDocument("doc-x", "scan.pdf", "unreadable"),),
)
RANKED = SectionsRanked(
    section_count=5,
    unreadable_sections=1,
    candidates=(
        SectionCandidate(
            label="D1",
            document_id="doc-D1",
            ref="#/texts/1",
            title="Section 1",
            breadcrumb="Section 1",
            position=1,
            page_start=1,
            page_end=1,
            est_tokens=120,
            rank=1,
            score=1.0,
            snippet="Replace the water filter every six months.",
        ),
    ),
)
OPENED = SectionOpened(make_read(1))
REWRITTEN = QuestionRewritten("How often should the water filter of the heat pump be replaced?")
NEXT_ROUND = RoundStarted(2)
DELTA = AnswerDelta("Every six months.")
MARK = AnswerDelta("\u27e61\u27e7")
CITED = CitationAdded(make_citation())
SUMMARISED = SourcesSummarised(SOURCES)
COMPLETED = TurnCompleted(
    found=True,
    answer=None,
    summary=SUMMARY,
    sent=NOTHING_SENT,
    durations=DURATIONS,
    finished_at=ENDED_AT,
)
FAILED = TurnFailed(FAILURE, ENDED_AT)
CANCELLED = TurnCancelled(ENDED_AT)

# A whole turn after its first event, in the order a pipeline sends it.
PROGRESS = (SELECTED, RANKED, OPENED, SectionOpened(make_read(2)), SUMMARISED)
# A whole turn a model answered, after its first event: a follow-up, whose
# first round did not answer.
ANSWER = "Every six months.\u27e61\u27e7"
# The answer proved: one sentence, whose figure its passage does not hold.
PROVED = ProofUpdated(
    claims=(Claim(index=0, text="Every six months.", start=0, end=len(ANSWER), cites=(1,)),),
    citations=(
        ProvedCitation(
            n=1,
            figures="mismatch",
            missing_figures=("6",),
            relates=RelatesProof(),
            certainty=Certainty("uncertain", ("figure_mismatch",)),
        ),
    ),
    relates_method="off",
)
ANSWERED = (
    REWRITTEN,
    SELECTED,
    RANKED,
    OPENED,
    NEXT_ROUND,
    SectionOpened(make_read(2)),
    DELTA,
    MARK,
    CITED,
    SUMMARISED,
    PROVED,
)
SENT = Sent(provider="anthropic", sections=2, documents=1)
ANSWER_COMPLETED = TurnCompleted(
    found=True,
    answer=ANSWER,
    summary=SUMMARY,
    sent=SENT,
    durations=DURATIONS,
    finished_at=ENDED_AT,
)
