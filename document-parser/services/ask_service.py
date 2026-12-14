"""Ask (#462) — one turn of the chat over a document, as a stream of events.

The pipeline is the MCP procedure run by the server: outline, choose, read,
answer with checked quotes, say what was read. The sections are chosen by a
ranker, scored once; the model, when there is one, only words the answer.

    question → standalone question → candidates → rank → read → answer → sources
                 (with history)       (outline)   (ranker) (top k) (model)
                                                     ▲                │
                                                     └── next k, when the model says
                                                         the text does not answer

Without a model the turn stops after the sections read: "where is it said",
not "what does it say" (level "find").

A turn is prepared, then run. `prepare` does everything that can refuse the
request, so the HTTP layer answers 404, 409 or 422 before any stream opens;
`run` is the stream, and a failure in it is an `error` event.

Ranking a question and reading round after round are the reading core's
(`reading_rank`, `reading_rounds`, #484). Ask's own is here: one document,
its thread, and what a turn says first and last.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.ask import AskInvalidError, AskMessage, AskOffError, AskThread, ChatModelError, is_stale
from domain.ask_events import DoneEvent, ErrorEvent, SelectionEvent, SourcesEvent
from domain.ask_ranking import (
    build_standing,
    judge_confidence,
    merge_rankings,
    plan_reading,
    select_candidates,
    summarise_sources,
)
from domain.ask_sections import find_scope, find_sections
from services.ask_answer import AnswerWriter
from services.ask_cite import CitationBuilder
from services.ask_prompt import HISTORY_TURNS, REWRITE_RULES
from services.ask_turn import ASK_CITATIONS, AskConfig, AskTurn, TurnPlan
from services.reading_rank import QuestionRanker, RewriteCall
from services.reading_rounds import Reading, ReadingRounds

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from concurrent.futures import Executor

    from domain.ask import AskLevel, AskSources, Ranking
    from domain.ask_events import AskEvent
    from domain.ports import AskThreadRepository, ChatModel, PageTextReader, SectionRanker
    from services.ask_document import AskDocumentLoader

logger = logging.getLogger(__name__)


class AskService:
    def __init__(
        self,
        *,
        documents: AskDocumentLoader,
        threads: AskThreadRepository,
        ranker: SectionRanker | None,
        chat: ChatModel | None,
        page_text: PageTextReader | None = None,
        config: AskConfig | None = None,
        rank_executor: Executor | None = None,
    ) -> None:
        self._documents = documents
        self._threads = threads
        self._chat = chat
        config = config or AskConfig()
        self._config = config
        # Where the ranker runs: built once by the application, and the same
        # through every rebuild of this service.
        self._rank_executor = rank_executor
        window = config.context_tokens
        rewrite = RewriteCall(REWRITE_RULES, config.rewrite_timeout, window)
        # None without a ranker: Ask is then off, and no turn is accepted.
        self._questions = (
            QuestionRanker(ranker=ranker, chat=chat, rewrite=rewrite, executor=rank_executor)
            if ranker is not None
            else None
        )
        citations = CitationBuilder(page_text=page_text, rules=ASK_CITATIONS)
        writer = (
            AnswerWriter(chat=chat, citations=citations, context_tokens=window) if chat else None
        )
        self._rounds = ReadingRounds(writer=writer, config=config.reading)

    @property
    def level(self) -> AskLevel:
        if self._questions is None:
            return "off"
        return "answer" if self._chat is not None else "find"

    @property
    def remote_provider(self) -> str | None:
        """Who writes the answers, when it is outside this machine: what is
        read for a question is sent to them (#464). None otherwise."""
        return self._chat.remote_provider if self._chat is not None else None

    @property
    def model_id(self) -> str | None:
        return self._chat.model_id if self._chat is not None else None

    @property
    def config(self) -> AskConfig:
        return self._config

    async def prepare(
        self,
        analysis_id: str,
        question: str,
        *,
        scope_ref: str | None = None,
        also_read: list[str] | None = None,
    ) -> AskTurn:
        """Accept a question, or say why it cannot be a turn.

        Raises:
            AskOffError: no ranker, Ask cannot run.
            AskNotFoundError: no such analysis.
            AskUnavailableError: the analysis has nothing to read.
            AskInvalidError: an empty question, or a scope not in the document.
        """
        if self._questions is None:
            raise AskOffError("Ask is off: no section ranker could be built")
        question = question.strip()
        if not question:
            raise AskInvalidError("The question must not be empty")
        document = await self._documents.load(analysis_id)
        scope, pool = None, document.outline.sections
        if scope_ref:
            found = find_scope(document.index, pool, scope_ref)
            if found is None or not found[1]:
                raise AskInvalidError(f"Nothing to read at {scope_ref} in this analysis")
            scope, pool = found[0], tuple(pool[position] for position in found[1])
        return AskTurn(
            document=document,
            question=question,
            scope=scope,
            pool=pool,
            forced=find_sections(pool, also_read or []),
            history=await self._threads.list_recent(document.analysis_id, 2 * HISTORY_TURNS),
            # Last, once nothing can refuse the question any more.
            thread_id=await self._threads.open_thread(document.analysis_id),
        )

    async def run(self, turn: AskTurn) -> AsyncIterator[AskEvent]:
        """The events of the turn, in order. Ends with `done`, or with `error`
        when it could not be finished; only a finished turn is stored.

        Closing the stream before its end (the reader left) closes the
        model's with it, and stores nothing."""
        try:
            async with aclosing(self._run(turn)) as events:
                async for event in events:
                    yield event
        except ChatModelError as exc:
            yield ErrorEvent(str(exc))
        except Exception:
            logger.exception("Ask failed on analysis %s", turn.document.analysis_id)
            yield ErrorEvent("Ask could not finish this answer. See the server log.")

    async def _run(self, turn: AskTurn) -> AsyncIterator[AskEvent]:
        started = time.perf_counter()
        plan = await self._plan(turn)
        request = turn.to_reading_request()
        queue = plan_reading(plan.standing.order, turn.forced)
        first_round = self._rounds.take_first_round(request.pool, queue, len(turn.forced))
        reading = Reading(queue=queue, batch=first_round)
        yield self._announce_selection(turn, plan, first_round)
        async with aclosing(self._rounds.run(request, reading)) as events:
            async for event in events:
                yield event
        sources = summarise_sources(
            reading.reads,
            sections_total=len(turn.document.outline.sections),
            tokens_total=turn.document.outline.total_tokens,
        )
        yield SourcesEvent(sources)
        answered = self._chat is not None
        if answered and not reading.answer.text.strip():
            yield ErrorEvent("The model returned an empty answer.")
            return
        await self._store_turn(turn, plan, reading, sources)
        yield DoneEvent(
            message_id=plan.message_id,
            found=self._judge_found(reading),
            answer=reading.answer.text if answered else None,
            model_id=self.model_id,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    async def _plan(self, turn: AskTurn) -> TurnPlan:
        ranking = await self._rank(turn)
        return TurnPlan(
            message_id=uuid.uuid4().hex,
            standing=build_standing(ranking),
            confidence=judge_confidence(ranking),
        )

    def _announce_selection(
        self, turn: AskTurn, plan: TurnPlan, first_round: list[int]
    ) -> SelectionEvent:
        """What the ranking chose, said before anything is read."""
        return SelectionEvent(
            message_id=plan.message_id,
            level=self.level,
            confidence=plan.confidence,
            section_count=len(turn.pool),
            scope=turn.scope,
            candidates=select_candidates(turn.pool, plan.standing, first_round),
            unreadable_sections=turn.document.outline.unreadable_sections,
        )

    def _judge_found(self, reading: Reading) -> bool:
        """With a model, whether it answered; without one, whether anything
        was read."""
        return reading.answer.found if self._chat is not None else bool(reading.reads)

    async def _store_turn(
        self, turn: AskTurn, plan: TurnPlan, reading: Reading, sources: AskSources
    ) -> None:
        """The question and its answer, kept in the thread the turn started from."""
        answered = self._chat is not None
        now = datetime.now(UTC)
        question = AskMessage(
            id=uuid.uuid4().hex,
            role="user",
            content=turn.question,
            created_at=now,
            scope=turn.scope,
        )
        answer = AskMessage(
            id=plan.message_id,
            role="assistant",
            content=reading.answer.text if answered else "",
            created_at=now,
            level=self.level,
            found=self._judge_found(reading),
            confidence=plan.confidence,
            section_count=len(turn.pool),
            unreadable_sections=turn.document.outline.unreadable_sections,
            candidates=select_candidates(turn.pool, plan.standing, reading.opened),
            reads=tuple(reading.reads),
            citations=tuple(reading.answer.citations),
            sources=sources,
            model_id=self.model_id,
            applied_sequence=turn.document.applied_sequence,
        )
        if not await self._threads.append(turn.thread_id, [question, answer]):
            # Cleared while the turn ran: the reader asked to forget, and an
            # answer arriving late must not bring the conversation back.
            logger.info("Ask turn on %s not kept: its thread is gone", turn.document.analysis_id)

    async def _rank(self, turn: AskTurn) -> Ranking:
        """The sections ranked for the question. A follow-up is ranked twice,
        as asked and as rewritten to stand alone, and each section keeps its
        better score: a small model's rewrite can add what the question
        lacked, it must not be able to lose what the question said."""
        questions = self._questions
        passages = [section.passage for section in turn.pool]
        asked = await questions.rank(turn.question, passages)
        standalone = await questions.make_standalone(turn.question, turn.history)
        if standalone == turn.question:
            return asked
        return merge_rankings(asked, await questions.rank(standalone, passages))

    async def read_thread(self, analysis_id: str) -> AskThread:
        """The conversation kept with an analysis, each answer told whether the
        document changed since."""
        job = await self._documents.require_analysis(analysis_id)
        messages = await self._threads.list_messages(job.id)
        if not messages:
            return AskThread(analysis_id=job.id)
        sequence = await self._documents.read_sequence(job.id)
        return AskThread(
            analysis_id=job.id,
            messages=tuple(replace(m, stale=is_stale(m, sequence)) for m in messages),
        )

    async def clear_thread(self, analysis_id: str) -> None:
        job = await self._documents.require_analysis(analysis_id)
        await self._threads.clear(job.id)
