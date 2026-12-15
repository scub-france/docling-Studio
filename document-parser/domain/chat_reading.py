"""From the reading core to what a chat turn shows (#483).

The reading core ranks and opens sections by their position in one pool,
whatever documents they come from. A reader is shown documents: each section
under the label of its document, at its place in that document. These are
the rules that go from one to the other.

Pure functions over the sections of the documents a turn reads.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from domain.ask_ranking import summarise_sources
from domain.chat_view import (
    MAX_SECTION_CANDIDATES,
    ChatCitation,
    ChatSources,
    CitationCounts,
    ClaimCounts,
    Coverage,
    DocumentCoverage,
    SectionCandidate,
    SectionRead,
    TurnSummary,
)
from domain.proof import judge_certainty

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.ask import AskCitation, AskRead
    from domain.ask_ranking import Standing
    from domain.ask_sections import AskSection
    from domain.claims import Claim
    from domain.proof import CitationProof


@dataclass(frozen=True)
class ReadableDocument:
    """A document a turn reads, as the reader is told of it."""

    label: str
    document_id: str
    analysis_id: str
    # The saved edit its text was read at: with the analysis, what pins it.
    applied_sequence: int
    title: str
    filename: str
    page_count: int | None
    sections: tuple[AskSection, ...]
    total_tokens: int
    unreadable_sections: int


@dataclass(frozen=True)
class PoolPlace:
    """Where an entry of the pool sits: its document, and its place among
    the sections of that document."""

    document: ReadableDocument
    position: int

    @property
    def section(self) -> AskSection:
        return self.document.sections[self.position]


@dataclass(frozen=True)
class OpenedSection:
    """A section a turn opened, in the order opened."""

    place: PoolPlace
    round: int
    read: AskRead


def lay_out_pool(documents: Sequence[ReadableDocument]) -> tuple[PoolPlace, ...]:
    """Every section of every document, document after document."""
    return tuple(
        PoolPlace(document, position)
        for document in documents
        for position in range(len(document.sections))
    )


def select_section_candidates(
    pool: Sequence[PoolPlace], standing: Standing, *, limit: int = MAX_SECTION_CANDIDATES
) -> tuple[SectionCandidate, ...]:
    """The best ranked sections of the pool, `limit` at most."""
    return tuple(
        SectionCandidate(
            label=pool[at].document.label,
            document_id=pool[at].document.document_id,
            ref=pool[at].section.ref,
            title=pool[at].section.title,
            breadcrumb=pool[at].section.breadcrumb,
            position=pool[at].position,
            page_start=pool[at].section.page_start,
            page_end=pool[at].section.page_end,
            est_tokens=pool[at].section.est_tokens,
            rank=rank,
            score=standing.scores[at],
            snippet=pool[at].section.snippet,
        )
        for rank, at in enumerate(standing.order[:limit], start=1)
    )


def describe_read(opened: OpenedSection, order: int) -> SectionRead:
    """A section opened, as the reader is shown it: the `order`-th of the turn."""
    document, read = opened.place.document, opened.read
    return SectionRead(
        order=order,
        round=opened.round,
        label=document.label,
        document_id=document.document_id,
        analysis_id=document.analysis_id,
        ref=read.ref,
        title=read.title,
        position=opened.place.position,
        page_start=read.page_start,
        page_end=read.page_end,
        tokens=read.tokens,
        element_refs=read.element_refs,
    )


def describe_citation(
    document: ReadableDocument, citation: AskCitation, proof: CitationProof
) -> ChatCitation:
    """A citation of the reading core as the reader is shown it: in its
    document, pinned to the text the turn read, with what is known of its
    proof so far."""
    refs = [section.ref for section in document.sections]
    return ChatCitation(
        n=citation.n,
        label=document.label,
        document_id=document.document_id,
        analysis_id=document.analysis_id,
        applied_sequence=document.applied_sequence,
        document_title=document.title,
        ref=citation.ref,
        element_label=citation.label,
        section_ref=citation.section_ref,
        section_title=citation.section_title,
        section_position=refs.index(citation.section_ref),
        page=citation.page,
        bbox=citation.bbox,
        quote=citation.quote,
        marks=citation.marks,
        proof=proof,
        certainty=judge_certainty(proof),
    )


def summarise_reading(
    documents: Sequence[ReadableDocument],
    opened: Sequence[OpenedSection],
    citations: Sequence[ChatCitation] = (),
) -> ChatSources:
    """How much the turn read, in all and of each document, and what its
    answer cites of each."""
    totals = summarise_sources(
        [section.read for section in opened],
        sections_total=sum(len(document.sections) for document in documents),
        tokens_total=sum(document.total_tokens for document in documents),
    )
    return ChatSources(
        totals=Coverage(**asdict(totals)),
        by_document=tuple(
            _cover(
                document,
                [section.read for section in opened if section.place.document is document],
                [c for c in citations if c.analysis_id == document.analysis_id],
            )
            for document in documents
        ),
    )


def _cover(
    document: ReadableDocument, reads: Sequence[AskRead], citations: Sequence[ChatCitation]
) -> DocumentCoverage:
    read = summarise_sources(
        reads, sections_total=len(document.sections), tokens_total=document.total_tokens
    )
    cited_sections = {citation.section_ref for citation in citations}
    return DocumentCoverage(
        label=document.label,
        document_id=document.document_id,
        analysis_id=document.analysis_id,
        unreadable_sections=document.unreadable_sections,
        cited=tuple(citation.n for citation in citations),
        read_uncited=tuple(r.ref for r in reads if r.ref not in cited_sections),
        **asdict(read),
    )


def summarise_turn(
    sources: ChatSources,
    citations: Sequence[ChatCitation] = (),
    claims: Sequence[Claim] = (),
    *,
    dropped_markers: int = 0,
) -> TurnSummary:
    """The line under a turn: how much it read, what its citations are
    worth, and how many of its sentences nothing backs."""
    uncertain = sum(1 for citation in citations if citation.certainty.level == "uncertain")
    return TurnSummary(
        documents_read=sum(1 for document in sources.by_document if document.sections_read),
        sections_read=sources.totals.sections_read,
        sections_total=sources.totals.sections_total,
        citations=CitationCounts(len(citations), len(citations) - uncertain, uncertain),
        claims=ClaimCounts(len(claims), sum(1 for claim in claims if not claim.cites)),
        dropped_markers=dropped_markers,
    )
