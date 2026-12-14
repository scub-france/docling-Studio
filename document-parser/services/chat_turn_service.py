"""One turn of Chat (#483, #489), as the events it sends.

The pipeline is fixed code, as Ask's is: a few documents of the perimeter
are kept and loaded (`services/chat_documents.py`), their sections are
ranked in one pool, the best are read round after round, and, when a model
is configured, it writes one answer from them. Each citation of that answer
is pointed evidence (`domain.evidence`): the document's own text.

    follow-up → rewritten to stand alone (model) ────▶ question.rewritten
    perimeter → keep, load, pin (analysis, sequence) ▶ documents.selected
              → rank every section in one pool ──────▶ sections.ranked
              → read a round ────────────────────────▶ section.read, n times
              → answer from the excerpts ────────────▶ answer.delta, citation.added
                  not found, sections left → next ───▶ round.started
              → what was read, per document ─────────▶ sources.summarised
              → each sentence against what it cites ─▶ proof.updated
                                                       turn.completed

The first round opens the best section of each document kept before it
opens a second one of any (`domain.chat_selection.order_first_round`).
Without a model a turn stops at the sections of that round (level "find").

The model only ever produces text. It cannot widen the reading (a section it
asks for is a line of the shortlist it was shown), cannot write a mark, and
cannot put words on screen as a quotation.

`run` is a generator of events and nothing else: it stores nothing and knows
no conversation. Who runs it (`ChatTurnRunner`) numbers the events, keeps
them, and ends the turn. A turn that cannot go on raises `TurnAbortedError`
with the reason the reader is given.
"""

from __future__ import annotations

from contextlib import aclosing
from typing import TYPE_CHECKING

from domain.ask_ranking import build_standing
from domain.chat_events import (
    QuestionRewritten,
    SectionsRanked,
    SourcesSummarised,
    TurnCompleted,
    apply_proof,
)
from domain.chat_failures import TurnAbortedError, TurnFailure
from domain.chat_reading import (
    lay_out_pool,
    select_section_candidates,
    summarise_reading,
    summarise_turn,
)
from domain.chat_selection import order_first_round
from domain.chat_view import Sent
from services.chat_prompt import ChatBrief
from services.chat_rounds import ChatRounds, TurnPool, TurnReadings, gather_proof_material
from services.reading_rounds import PoolEntry, Reading, ReadingRequest

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Sequence
    from datetime import datetime

    from domain.ask_ranking import Standing
    from domain.chat import ChatLevel
    from domain.chat_budget import TurnWatch
    from domain.chat_events import ProgressEvent, ProofUpdated
    from domain.chat_view import ChatSources, TurnSummary
    from domain.extraction import ExtractionSignals
    from services.chat_documents import ChatDocumentSelector, LoadedDocument, TurnPlan
    from services.chat_ranking import TurnRanker
    from services.chat_rounds import ChatAnswering

NOTHING_READABLE = "None of the documents of this perimeter could be read."


class ChatTurnService:
    def __init__(
        self,
        *,
        selector: ChatDocumentSelector,
        ranker: TurnRanker | None,
        answering: ChatAnswering,
        now: Callable[[], datetime],
    ) -> None:
        self._selector = selector
        # Scores sections; None where Chat is off.
        self._ranker = ranker
        self._answering = answering
        self._rounds = ChatRounds(answering=answering, now=now)
        self._budget = answering.budget
        self._now = now

    @property
    def level(self) -> ChatLevel:
        if self._ranker is None:
            return "off"
        return "answer" if self._answering.chat is not None else "find"

    @property
    def model_id(self) -> str | None:
        chat = self._answering.chat
        return chat.model_id if chat is not None else None

    @property
    def ranker_id(self) -> str | None:
        """What ranks the sections of a turn; None where Chat is off."""
        return self._ranker.ranker_id if self._ranker is not None else None

    @property
    def remote_provider(self) -> str | None:
        """Who writes the answers, when it is outside this machine: the
        excerpts of a turn are sent to them."""
        chat = self._answering.chat
        return chat.remote_provider if chat is not None else None

    async def run(self, plan: TurnPlan) -> AsyncIterator[ProgressEvent | TurnCompleted]:
        """The events of the turn after its first, in order, ending with
        `turn.completed`.

        Raises:
            TurnAbortedError: nothing could be read, the ranker or the model
                failed, or the turn passed its hard deadline.
        """
        watch = self._budget.start_watch(self._now())
        wordings = await self._understand(plan)
        if len(wordings) > 1:
            yield QuestionRewritten(wordings[-1])
        documents = await self._selector.select(plan, wordings)
        yield documents.announced
        if not documents.loaded:
            raise TurnAbortedError(TurnFailure("nothing_readable", NOTHING_READABLE))
        watch.mark("selection", self._now())
        pool = _pool(documents.loaded, await self._read_signals(documents.loaded))
        passages = [place.section.passage for place in pool.places]
        standing = build_standing(await self._ranker.rank(wordings, passages))
        yield SectionsRanked(
            section_count=len(pool.places),
            unreadable_sections=sum(d.unreadable_sections for d in pool.documents.values()),
            candidates=select_section_candidates(pool.places, standing),
        )
        watch.mark("ranking", self._now())
        async with aclosing(self._read(plan, pool, standing, watch)) as events:
            async for event in events:
                yield event

    async def _understand(self, plan: TurnPlan) -> tuple[str, ...]:
        """The wordings the question is ranked under: as asked, and, for a
        follow-up a model could rewrite, as it stands alone."""
        rewriter = self._answering.rewriter
        if rewriter is None:
            return (plan.question,)
        standalone = await rewriter.make_standalone(plan.question, list(plan.history))
        return (plan.question,) if standalone == plan.question else (plan.question, standalone)

    async def _read(
        self, plan: TurnPlan, pool: TurnPool, standing: Standing, watch: TurnWatch
    ) -> AsyncIterator[ProgressEvent | TurnCompleted]:
        """The rounds over the pool as ranked, then what was read and the end."""
        owners = [place.document.document_id for place in pool.places]
        queue = order_first_round(standing.order, owners)
        # The best section of each document kept, whatever the size of a round.
        best_of_each = len(set(owners))
        first_round = self._answering.rounds.take_first_round(pool.entries, queue, best_of_each)
        told = TurnReadings(Reading(queue=queue, batch=first_round))
        request = ReadingRequest(
            pool=pool.entries,
            question=plan.question,
            history=list(plan.history),
            brief=ChatBrief(
                documents=tuple(pool.documents.values()),
                order=tuple(standing.order),
                shortlist_lines=self._budget.shortlist_lines,
            ),
        )
        async with aclosing(self._rounds.run(pool, request, told, watch)) as events:
            async for event in events:
                yield event
        sources = summarise_reading(list(pool.documents.values()), told.opened, told.citations)
        yield SourcesSummarised(sources)
        proved = None
        if told.answer.found:
            # An answer that found: its sentences are read against what they cite.
            proved = await self._answering.proof.prove(gather_proof_material(pool, told))
            yield proved
            watch.mark("proving", self._now())
        yield self._complete(told, _summarise(sources, told, proved), watch)

    async def _read_signals(self, loaded: Sequence[LoadedDocument]) -> dict[str, ExtractionSignals]:
        """What is known of the reading of the documents kept, for the
        proof of what a model will cite of them."""
        if self._answering.chat is None:
            return {}
        return await self._answering.proof.read_signals([entry.readable for entry in loaded])

    def _complete(
        self, told: TurnReadings, summary: TurnSummary, watch: TurnWatch
    ) -> TurnCompleted:
        """The end of a turn: with a model, whether it answered and what it
        was sent; without one, whether anything was read."""
        answered = self._answering.chat is not None
        read = {opened.place.document.document_id for opened in told.opened}
        found = told.answer.found if answered else bool(told.opened)
        return TurnCompleted(
            found=found,
            # A "not found" is said by the outcome, not by the model's words.
            answer=(told.answer.text if found else "") if answered else None,
            summary=summary,
            sent=Sent(self.remote_provider, len(told.opened), len(read))
            if answered
            else Sent(None, 0, 0),
            durations=watch.read(),
            finished_at=watch.marked_at,
        )


def _summarise(
    sources: ChatSources, told: TurnReadings, proved: ProofUpdated | None
) -> TurnSummary:
    """The line under a turn, its citations counted as their proof leaves them."""
    citations = apply_proof(told.citations, proved.citations if proved else ())
    return summarise_turn(
        sources,
        citations,
        proved.claims if proved else (),
        dropped_markers=told.answer.dropped_markers,
    )


def _pool(loaded: Sequence[LoadedDocument], signals: dict[str, ExtractionSignals]) -> TurnPool:
    """Every section of the documents loaded, document after document."""
    places = lay_out_pool([entry.readable for entry in loaded])
    by_analysis = {entry.readable.analysis_id: entry for entry in loaded}
    return TurnPool(
        places=places,
        entries=tuple(
            PoolEntry(by_analysis[place.document.analysis_id].document, place.section)
            for place in places
        ),
        documents={analysis_id: entry.readable for analysis_id, entry in by_analysis.items()},
        indexes={analysis_id: entry.document.index for analysis_id, entry in by_analysis.items()},
        signals=signals,
    )
