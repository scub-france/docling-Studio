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
    ChatSources,
    Coverage,
    DocumentCoverage,
    SectionCandidate,
    SectionRead,
    TurnSummary,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.ask import AskRead
    from domain.ask_ranking import Standing
    from domain.ask_sections import AskSection


@dataclass(frozen=True)
class ReadableDocument:
    """A document a turn reads, as the reader is told of it."""

    label: str
    document_id: str
    analysis_id: str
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


def summarise_reading(
    documents: Sequence[ReadableDocument], opened: Sequence[OpenedSection]
) -> ChatSources:
    """How much the turn read, in all and of each document."""
    totals = summarise_sources(
        [section.read for section in opened],
        sections_total=sum(len(document.sections) for document in documents),
        tokens_total=sum(document.total_tokens for document in documents),
    )
    return ChatSources(
        totals=Coverage(**asdict(totals)),
        by_document=tuple(_cover(document, opened) for document in documents),
    )


def _cover(document: ReadableDocument, opened: Sequence[OpenedSection]) -> DocumentCoverage:
    read = summarise_sources(
        [section.read for section in opened if section.place.document is document],
        sections_total=len(document.sections),
        tokens_total=document.total_tokens,
    )
    return DocumentCoverage(
        label=document.label,
        document_id=document.document_id,
        analysis_id=document.analysis_id,
        unreadable_sections=document.unreadable_sections,
        **asdict(read),
    )


def summarise_turn(sources: ChatSources) -> TurnSummary:
    return TurnSummary(
        documents_read=sum(1 for document in sources.by_document if document.sections_read),
        sections_read=sources.totals.sections_read,
        sections_total=sources.totals.sections_total,
    )
