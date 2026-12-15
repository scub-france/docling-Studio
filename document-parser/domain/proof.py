"""The proof of a citation (#490): three links, and what "uncertain" means.

A citation is trusted as far as three questions, which fail independently:

    1. passage      is what is shown really in the document?  `domain.evidence`
    2. relation     does that passage back the sentence?      here, and
                                                              `domain.figures`
    3. extraction   is the text a faithful reading of the     `domain.extraction`
                    page?

Link 2 has two signals, both only ever used to raise a doubt, never to
certify: the figures of the sentence, looked for in the passage; and where
the passage stands among those read when the sentence is given to the
ranker as a question (`judge_relates`). The second is statistical, and off
until it is measured (`CHAT_PROOF_RELATES`).

A citation is uncertain when one of five reasons holds, and solid
otherwise (`judge_certainty`). Each reason names its link, so nothing a
reader is shown is unexplained. A reason, once it holds, holds: what is
known when a citation is sent (links 1 and 3) can only be added to by what
is known when the answer is whole (link 2).

The fifth reason is not a link: it is what became of the document since
(#493). A citation is anchored to the text its turn read, an analysis at a
saved edit. Reading it again later, `judge_anchor` says where that text
stands, from two facts about the document that cost nothing to read:

    current      the same analysis, no edit saved since
    edited       the same analysis, an edit saved since: the passage may or
                 may not have changed
    superseded   the document's current analysis is another one
    gone         the document is deleted, or has no analysis left to read

Only looking for the passage again says more (`domain.recheck`): what it
found is kept with what it was looked for in, and holds until the document
moves again.

Pure.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from domain.evidence import PassageProof
    from domain.extraction import ExtractionProof
    from domain.figures import FiguresCheck

Relates = Literal["unmeasured", "related", "weak"]
# How the relation was looked at: by the ranker, not at all, or by a ranker
# whose scores say nothing of it (a lexical one).
RelatesMethod = Literal["cross-encoder", "off", "unmeasured"]
# Whether the document still holds the passage, read with the conversation:
# the same analysis and saved edits, edited since, analysed again, deleted.
AnchorState = Literal["current", "edited", "superseded", "gone"]
# What looking for the passage again in the document as it is now gave.
Recheck = Literal["unchanged", "moved", "changed"]
CertaintyLevel = Literal["solid", "uncertain"]
Reason = Literal[
    "words_not_in_document",
    "figure_mismatch",
    "weak_relation",
    "fragile_extraction",
    "changed_since",
]

# Under this many passages a rank says nothing.
MIN_RANKED_PASSAGES = 4


@dataclass(frozen=True)
class CloserPassage:
    """A passage read that stands closer to a sentence than the one it cites."""

    ref: str
    label: str


@dataclass(frozen=True)
class RelatesProof:
    status: Relates = "unmeasured"
    closer: CloserPassage | None = None


@dataclass(frozen=True)
class CitationProof:
    """The links of a citation. The first and the third are known when it
    is sent; the second when the answer is whole: until then it is None."""

    passage: PassageProof
    extraction: ExtractionProof
    figures: FiguresCheck | None = None
    missing_figures: tuple[str, ...] = ()
    relates: RelatesProof | None = None


@dataclass(frozen=True)
class DocumentStanding:
    """A document as it stands now, known without loading it: its current
    analysis, and the last edit saved on it."""

    analysis_id: str
    applied_sequence: int


@dataclass(frozen=True)
class Rechecked:
    """What looking for a cited passage again found, and what it was looked
    for in: it says nothing of the document once that has moved."""

    result: Recheck
    checked_at: datetime
    against: DocumentStanding
    # Where the passage is now, when it moved.
    ref: str | None = None
    page: int | None = None


@dataclass(frozen=True)
class AnchorCheck:
    """Where a citation stands against its document as it is now."""

    state: AnchorState = "current"
    # The last re-check, while the document is as it was looked at.
    recheck: Rechecked | None = None


# A citation as it is born: its document is the one the turn has just read.
JUST_READ = AnchorCheck()


@dataclass(frozen=True)
class Certainty:
    level: CertaintyLevel
    reasons: tuple[Reason, ...] = ()


def judge_certainty(proof: CitationProof, anchor: AnchorCheck = JUST_READ) -> Certainty:
    """Solid, or uncertain for each reason that holds, in the order of the links."""
    held: dict[Reason, bool] = {
        "words_not_in_document": proof.passage.anchoring == "mismatch",
        "figure_mismatch": proof.figures == "mismatch",
        "weak_relation": proof.relates is not None and proof.relates.status == "weak",
        "fragile_extraction": proof.extraction.status == "fragile",
        "changed_since": anchor.state == "gone"
        or (anchor.recheck is not None and anchor.recheck.result == "changed"),
    }
    reasons = tuple(reason for reason, holds in held.items() if holds)
    return Certainty("uncertain" if reasons else "solid", reasons)


def judge_anchor(
    analysis_id: str,
    applied_sequence: int,
    standing: DocumentStanding | None,
    rechecked: Rechecked | None = None,
) -> AnchorCheck:
    """Where a citation of `analysis_id`, read at the saved edit
    `applied_sequence`, stands against its document: `standing`, None when
    the document is gone. `rechecked` is the last re-check of the citation:
    it is kept while the document is as that re-check looked at it."""
    if standing is None:
        return AnchorCheck("gone")
    held = rechecked if rechecked is not None and rechecked.against == standing else None
    if standing.analysis_id != analysis_id:
        return AnchorCheck("superseded", held)
    if standing.applied_sequence > applied_sequence:
        return AnchorCheck("edited", held)
    return AnchorCheck("current", held)


def judge_relates(scores: Sequence[float], cited: Sequence[int]) -> tuple[Relates, int | None]:
    """Where the passages a sentence cites stand among those it was ranked
    against: `scores[i]` is the ranker's for passage `i`, `cited` the
    positions of those cited.

    Related when the best of them comes first, or in the upper half of the
    scores; weak otherwise, with the position of the passage that came
    first. Unmeasured among fewer than `MIN_RANKED_PASSAGES`."""
    if len(scores) < MIN_RANKED_PASSAGES or not cited:
        return "unmeasured", None
    first = max(range(len(scores)), key=scores.__getitem__)
    best_cited = max(scores[position] for position in cited)
    if best_cited >= scores[first] or best_cited >= (min(scores) + scores[first]) / 2:
        return "related", None
    return "weak", first
