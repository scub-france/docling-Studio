"""What a chat turn shows (#483), as immutable values.

A `TurnView` is everything a reader sees of one turn: the documents kept,
the sections offered and opened, the answer and the passages it stands on,
how much was read. It is only ever made by
`domain.chat_events.reduce_turn`, one event at a time: while a turn runs it
is what the events sent so far have built, and once it is over it is what is
stored. Reopening a conversation shows the objects the live turn showed.

Everything here is a snapshot: titles, pages and counts as they were when
the turn ran, whatever happened to the documents since.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from domain.ask import AskMark
    from domain.claims import Claim
    from domain.proof import Certainty, CitationProof, RelatesMethod

# "low": the ranker itself doubts any document answers. Shown, never acted on.
SelectionConfidence = Literal["ok", "low"]
# Why a document is read: the ranking kept it, the last turn cited it, or it
# is the one document of the perimeter.
KeptReason = Literal["ranked", "previous", "perimeter"]
# Why a document of the perimeter could not be read.
SkippedReason = Literal["unreadable", "load_failed", "no_card"]

# Document candidates sent with a turn: the ones kept, then the best of the
# others.
MAX_DOCUMENT_CANDIDATES = 8
# Section candidates sent with a turn.
MAX_SECTION_CANDIDATES = 12


@dataclass(frozen=True)
class DocumentCandidate:
    """A document offered for a question: kept and read, or set aside."""

    # "D1", "D2"…: stable in the conversation.
    label: str
    document_id: str
    # Exactly which text was read: the analysis, and its last saved edit.
    analysis_id: str
    applied_sequence: int
    title: str
    filename: str
    page_count: int | None
    section_count: int
    rank: int
    # 0 to 1, relative to the best document of the turn.
    score: float
    kept: bool
    reason: KeptReason | None


@dataclass(frozen=True)
class SkippedDocument:
    """A document of the perimeter the turn could not read."""

    document_id: str
    title: str
    reason: SkippedReason


@dataclass(frozen=True)
class SectionCandidate:
    """A section offered for a question, with its rank among all the
    sections of the documents kept."""

    # The label of its document.
    label: str
    document_id: str
    ref: str
    title: str
    breadcrumb: str
    # Its place among the sections of its document, from 0.
    position: int
    page_start: int
    page_end: int
    est_tokens: int
    rank: int
    # 0 to 1, relative to the best section of the turn.
    score: float
    snippet: str


@dataclass(frozen=True)
class SectionRead:
    """A section as it was opened: where it is, and what reading it cost."""

    # 1, 2, 3… in the order opened, and the round it was opened in.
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
    element_refs: tuple[str, ...]


@dataclass(frozen=True)
class ChatCitation:
    """A passage an answer stands on: where the document holds it, the text
    shown for it, and what binds it to the text the turn read.

    `quote` is the document's own characters, never the model's
    (`domain.evidence`). `analysis_id`, `applied_sequence`, `ref` and the
    hash of its passage are its anchor: enough to find the passage again, or
    to know the document has changed since. `proof` is what it can be
    trusted on, link by link, and `certainty` what that adds up to
    (`domain.proof`).
    """

    # Its number in the answer: the mark it is shown under.
    n: int
    # The label of its document.
    label: str
    document_id: str
    analysis_id: str
    applied_sequence: int
    document_title: str
    ref: str
    element_label: str
    section_ref: str
    section_title: str
    # The place of its section among those of its document, from 0.
    section_position: int
    page: int | None
    # Page points from the top-left corner.
    bbox: tuple[float, float, float, float] | None
    quote: str
    marks: tuple[AskMark, ...]
    proof: CitationProof
    # Solid or uncertain, as far as its proof is known: it may turn
    # uncertain once the answer is whole, never the other way round.
    certainty: Certainty


@dataclass(frozen=True)
class Sent:
    """What a turn sent to the model that wrote its answer."""

    # Who it was sent to, when that is outside this machine.
    provider: str | None
    sections: int
    documents: int


@dataclass(frozen=True)
class Coverage:
    """How much was read, of how much there was to read."""

    sections_read: int
    sections_total: int
    tokens_read: int
    tokens_total: int
    percent: int


@dataclass(frozen=True)
class DocumentCoverage:
    """How much of one document a turn read."""

    label: str
    document_id: str
    analysis_id: str
    sections_read: int
    sections_total: int
    tokens_read: int
    tokens_total: int
    percent: int
    # Sections left out because their text layer cannot be read.
    unreadable_sections: int
    # The citations of the answer that are in it, by their number.
    cited: tuple[int, ...] = ()
    # The sections read of it that the answer does not cite.
    read_uncited: tuple[str, ...] = ()


@dataclass(frozen=True)
class ChatSources:
    """What a turn read, in all and document by document."""

    totals: Coverage
    by_document: tuple[DocumentCoverage, ...]


@dataclass(frozen=True)
class CitationCounts:
    total: int = 0
    solid: int = 0
    uncertain: int = 0


@dataclass(frozen=True)
class ClaimCounts:
    """The sentences of an answer, and those nothing backs."""

    total: int = 0
    unsourced: int = 0


@dataclass(frozen=True)
class TurnSummary:
    """The line under a finished turn."""

    documents_read: int
    sections_read: int
    sections_total: int
    citations: CitationCounts = CitationCounts()
    claims: ClaimCounts = ClaimCounts()
    # Markers of the model that named no element read, and cite nothing.
    dropped_markers: int = 0


@dataclass(frozen=True)
class TurnView:
    # How many events of the turn this view holds: the next one is this + 1.
    last_event_id: int = 0
    # The question as it was rewritten to stand alone, when that differs.
    standalone: str | None = None
    # The documents: None and empty until they are selected.
    confidence: SelectionConfidence | None = None
    # Documents the ranker scored, and those of the perimeter not listed.
    ranked: int = 0
    not_shown: int = 0
    documents: tuple[DocumentCandidate, ...] = ()
    skipped: tuple[SkippedDocument, ...] = ()
    # The sections of the documents kept: how many, and the best of them.
    section_count: int = 0
    unreadable_sections: int = 0
    candidates: tuple[SectionCandidate, ...] = ()
    reads: tuple[SectionRead, ...] = ()
    # The answer as sent so far, with its marks, and what it cites.
    answer: str = ""
    citations: tuple[ChatCitation, ...] = ()
    # The sentences of the answer, once it is whole and was proved.
    claims: tuple[Claim, ...] = ()
    # How the relation of each sentence to its passages was looked at.
    relates_method: RelatesMethod | None = None
    sources: ChatSources | None = None
    # Said by a turn that completed.
    found: bool | None = None
    summary: TurnSummary | None = None
    sent: Sent | None = None


EMPTY_VIEW = TurnView()
