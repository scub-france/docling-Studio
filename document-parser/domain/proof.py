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

Pure.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Sequence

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
class AnchorCheck:
    """Where a citation stands against its document as it is now."""

    state: AnchorState = "current"
    recheck: Recheck | None = None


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
        "changed_since": anchor.recheck == "changed" or anchor.state == "gone",
    }
    reasons = tuple(reason for reason, holds in held.items() if holds)
    return Certainty("uncertain" if reasons else "solid", reasons)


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
