"""A stored turn, read again (#493): where its citations stand now.

A turn keeps what it showed as it showed it. Its documents go on living: an
edit is saved, an analysis replaces another, a document is deleted. Reading
a conversation says so for each citation (`domain.proof.judge_anchor`), from
what the documents are now (`DocumentStanding`, read without loading any of
them) and from the last re-check of the turn. Nothing of what the turn
showed is rewritten: the quote, the place and the links of the proof stay;
only what a citation adds up to follows its anchor, and the counts with it.

Pure.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from domain.chat_view import CitationCounts
from domain.proof import judge_anchor, judge_certainty

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from domain.chat import ChatTurn
    from domain.chat_view import ChatCitation, TurnView
    from domain.proof import AnchorCheck, DocumentStanding, Rechecked


@dataclass(frozen=True)
class StandingTurn:
    """A turn as it reads now: what it showed, each citation as certain as
    its document leaves it, and where each stands."""

    turn: ChatTurn
    # By the number of the citation; one that is not there was just read.
    anchors: Mapping[int, AnchorCheck]


def judge_anchors(
    citations: Sequence[ChatCitation],
    standings: Mapping[str, DocumentStanding],
    rechecks: Mapping[int, Rechecked],
) -> dict[int, AnchorCheck]:
    """Where each citation stands: `standings` by document id, a document
    that is gone being absent; `rechecks` by the number of the citation."""
    return {
        citation.n: judge_anchor(
            citation.analysis_id,
            citation.applied_sequence,
            standings.get(citation.document_id),
            rechecks.get(citation.n),
        )
        for citation in citations
    }


def reread(view: TurnView, anchors: Mapping[int, AnchorCheck]) -> TurnView:
    """What a turn showed, as it reads once its anchors are counted in: a
    citation whose passage is gone or changed is uncertain, and the summary
    counts it so."""
    citations = tuple(
        replace(citation, certainty=judge_certainty(citation.proof, anchors[citation.n]))
        if citation.n in anchors
        else citation
        for citation in view.citations
    )
    if citations == view.citations:
        return view
    summary = view.summary
    if summary is not None:
        uncertain = sum(citation.certainty.level == "uncertain" for citation in citations)
        counts = CitationCounts(len(citations), len(citations) - uncertain, uncertain)
        summary = replace(summary, citations=counts)
    return replace(view, citations=citations, summary=summary)


def stand(turn: ChatTurn, standings: Mapping[str, DocumentStanding]) -> StandingTurn:
    """A turn against its documents as they are now."""
    anchors = judge_anchors(turn.view.citations, standings, turn.rechecks)
    return StandingTurn(replace(turn, view=reread(turn.view, anchors)), anchors)
