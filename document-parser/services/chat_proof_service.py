"""The proof step of a chat turn (#490): what each citation is worth.

Two moments. When a citation is sent, the reading of its page is judged
(link 3, `domain.extraction`) from signals read once per document of the
turn. When the answer is whole, its sentences are read against what they
cite (link 2):

    figures    always: every number of a sentence is looked for in the
               elements it cites (`domain.figures`). No model.
    relation   only where it is on (`CHAT_PROOF_RELATES`) and the ranker
               scores meaning: each cited sentence is given to the ranker
               as a question over the passages read, and its passage is
               judged by where it stands among them (`domain.proof`).

The relation has a budget of its own. Past it, and when the ranker fails,
what was not looked at reads "unmeasured": the proof never fails a turn, and
never holds its answer, which is already written.

Nothing here reaches a prompt: the ranker is given text and returns numbers.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.chat_events import ProofUpdated
from domain.chat_proving import check_claims, prove_citations
from domain.claims import split_claims
from domain.proof import CloserPassage, RelatesProof, judge_relates

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from concurrent.futures import Executor

    from domain.chat_budget import ChatBudget
    from domain.chat_reading import ReadableDocument
    from domain.chat_view import ChatCitation
    from domain.claims import Claim
    from domain.extraction import ExtractionSignals
    from domain.ports import ExtractionSignalsReader, SectionRanker
    from domain.proof import RelatesMethod

logger = logging.getLogger(__name__)

# Sentences looked at by the ranker, and passages each is ranked against.
MAX_RANKED_CLAIMS = 16
MAX_RANKED_PASSAGES = 24


@dataclass(frozen=True)
class RelatesCheck:
    """The relation of a sentence to its passage, looked at by the ranker."""

    ranker: SectionRanker
    # Whether the ranker scores meaning right now: a lexical one, or one
    # that fell back to it, would flag sound citations.
    scores_meaning: Callable[[], bool]
    # Where the ranker runs; None: the default executor of the loop.
    executor: Executor | None = None


@dataclass(frozen=True)
class ReadPassage:
    """An element a turn read, as the ranker is given it."""

    # The label of its document, which its ref is a ref of.
    label: str
    ref: str
    text: str

    @property
    def key(self) -> tuple[str, str]:
        return self.label, self.ref


@dataclass(frozen=True)
class ProofMaterial:
    """What the proof of an answer is made from."""

    answer: str
    citations: Sequence[ChatCitation]
    # The text of the element each citation is in, by its number.
    cited: Mapping[int, ReadPassage]
    # Every element the turn read with words, in the order read.
    read: Sequence[ReadPassage]


class ChatProofService:
    def __init__(
        self,
        *,
        signals: ExtractionSignalsReader,
        relates: RelatesCheck | None,
        budget: ChatBudget,
    ) -> None:
        self._signals = signals
        # None: the relation is not looked at.
        self._relates = relates
        self._budget = budget

    async def read_signals(
        self, documents: Sequence[ReadableDocument]
    ) -> dict[str, ExtractionSignals]:
        """What is known of the reading of each document of a turn, by the
        id of the analysis read."""
        return {
            document.analysis_id: await self._signals.read_signals(
                document.analysis_id, document.applied_sequence
            )
            for document in documents
        }

    async def prove(self, material: ProofMaterial) -> ProofUpdated:
        """The sentences of the answer, and the second link of each citation."""
        claims = split_claims(material.answer)
        texts = {n: passage.text for n, passage in material.cited.items()}
        method = self._choose_method()
        relates: dict[int, RelatesProof] = {}
        if method == "cross-encoder":
            relates = await self._relate(claims, material)
        return ProofUpdated(
            claims=claims,
            citations=prove_citations(material.citations, check_claims(claims, texts), relates),
            relates_method=method,
        )

    def _choose_method(self) -> RelatesMethod:
        if self._relates is None:
            return "off"
        return "cross-encoder" if self._relates.scores_meaning() else "unmeasured"

    async def _relate(
        self, claims: Sequence[Claim], material: ProofMaterial
    ) -> dict[int, RelatesProof]:
        """The relation of each cited sentence to its passages, as far as
        the budget goes."""
        relates: dict[int, RelatesProof] = {}
        sourced = [claim for claim in claims if claim.cites][:MAX_RANKED_CLAIMS]
        try:
            async with asyncio.timeout(self._budget.proof_seconds) as limit:
                for claim in sourced:
                    for n, found in (await self._rank(claim, material)).items():
                        # Weak for one sentence is weak: a doubt is not taken back.
                        if n not in relates or relates[n].status != "weak":
                            relates[n] = found
        except TimeoutError:
            if not limit.expired():
                raise
            logger.info("The proof of an answer stopped at its budget: %d sentences", len(sourced))
        except Exception:
            logger.warning("The ranker failed while proving an answer", exc_info=True)
        return relates

    async def _rank(self, claim: Claim, material: ProofMaterial) -> dict[int, RelatesProof]:
        """One sentence against the passages cited in the answer, then
        others the turn read, to compare them with."""
        cited = {passage.key: passage for passage in material.cited.values()}
        others = [passage for passage in material.read if passage.key not in cited]
        ranked = [*cited.values(), *others][:MAX_RANKED_PASSAGES]
        keys = [passage.key for passage in ranked]
        own = {n: keys.index(material.cited[n].key) for n in claim.cites if n in material.cited}
        loop = asyncio.get_running_loop()
        ranking = await loop.run_in_executor(
            self._relates.executor,
            self._relates.ranker.rank,
            claim.text,
            [passage.text for passage in ranked],
        )
        status, first = judge_relates(ranking.scores, list(own.values()))
        closer = (
            CloserPassage(ranked[first].ref, ranked[first].label) if first is not None else None
        )
        return dict.fromkeys(own, RelatesProof(status, closer))
