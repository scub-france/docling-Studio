"""Proving a whole answer (#490): link 2 of each of its citations.

Once an answer is written, each of its sentences can be read against what
it cites. The figures a sentence states are looked for in the elements it
cites (`domain.figures`); a citation given for several sentences takes the
worst they find. With the links it was born with, that is the proof of the
citation, and its certainty (`domain.proof`).

Pure: the sentences, the citations and the text of what they cite come in.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from domain.chat_events import ProvedCitation
from domain.figures import FiguresVerdict, check_figures
from domain.proof import RelatesProof, judge_certainty

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from domain.chat_view import ChatCitation
    from domain.claims import Claim
    from domain.figures import FiguresCheck

# From what says least against a citation to what says most.
_GRAVITY: tuple[FiguresCheck, ...] = ("none", "match", "unchecked", "mismatch")


def check_claims(claims: Sequence[Claim], passages: Mapping[int, str]) -> dict[int, FiguresVerdict]:
    """The figures check of each citation: `passages[n]` is the text of the
    element citation `n` is in. A sentence is checked against everything it
    cites; what the sentences around it cite excuses a figure found there."""
    verdicts: dict[int, FiguresVerdict] = {}
    for at, claim in enumerate(claims):
        if not claim.cites:
            continue
        around = [
            n
            for near in (*claims[max(at - 1, 0) : at], *claims[at + 1 : at + 2])
            for n in near.cites
        ]
        verdict = check_figures(
            claim.text,
            [passages[n] for n in claim.cites if n in passages],
            [passages[n] for n in around if n in passages],
        )
        for n in claim.cites:
            verdicts[n] = _keep_worst(verdicts.get(n), verdict)
    return verdicts


def _keep_worst(known: FiguresVerdict | None, found: FiguresVerdict) -> FiguresVerdict:
    if known is None or _GRAVITY.index(found.status) > _GRAVITY.index(known.status):
        return found
    if found.status == known.status:
        return replace(known, missing=tuple(dict.fromkeys((*known.missing, *found.missing))))
    return known


def prove_citations(
    citations: Sequence[ChatCitation],
    figures: Mapping[int, FiguresVerdict],
    relates: Mapping[int, RelatesProof],
) -> tuple[ProvedCitation, ...]:
    """Each citation with the second link of its proof, and the certainty
    its three links add up to. A citation no sentence carries states no
    figure; one the ranker did not look at is unmeasured."""
    proved: list[ProvedCitation] = []
    for citation in citations:
        verdict = figures.get(citation.n, FiguresVerdict("none"))
        relation = relates.get(citation.n, RelatesProof())
        proof = replace(
            citation.proof,
            figures=verdict.status,
            missing_figures=verdict.missing,
            relates=relation,
        )
        proved.append(
            ProvedCitation(
                n=citation.n,
                figures=verdict.status,
                missing_figures=verdict.missing,
                relates=relation,
                certainty=judge_certainty(proof),
            )
        )
    return tuple(proved)
