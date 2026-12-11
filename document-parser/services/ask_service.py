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
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.ask import (
    QUESTION_MAX_CHARS,
    AskInvalidError,
    AskMessage,
    AskOffError,
    AskThread,
    ChatModelError,
    DoneEvent,
    ErrorEvent,
    Ranking,
    ReadEvent,
    RoundEvent,
    SelectionEvent,
    SourcesEvent,
    is_stale,
)
from domain.ask_ranking import (
    fit_round,
    judge_confidence,
    merge_rankings,
    move_up,
    normalise_scores,
    order_by_score,
    plan_reading,
    select_candidates,
    summarise_sources,
    take_round,
)
from domain.ask_sections import find_scope, find_sections, read_section
from services.ask_answer import AnswerWriter, TurnAnswer
from services.ask_prompt import (
    HISTORY_TURNS,
    build_rewrite_messages,
    read_rewritten,
    size_context,
    size_round,
)
from services.navigation_config import MAX_ROUNDS

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from concurrent.futures import Executor

    from domain.ask import AskEvent, AskHistoryEntry, AskLevel, AskRead, AskScope
    from domain.ask_sections import AskSection
    from domain.ports import AskThreadRepository, ChatModel, PageTextReader, SectionRanker
    from services.ask_document import AskDocument, AskDocumentLoader

logger = logging.getLogger(__name__)

# How long a model may take to make a follow-up stand alone. The rewrite
# only helps the ranker: past this, the question is ranked as typed.
REWRITE_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class AskConfig:
    """The bounds of a turn. `max_reads` and `read_tokens` are the MCP ones,
    shared on purpose: one reading budget for both ways of asking a document."""

    sections_per_round: int = 3
    # Sections read in a turn, all rounds together.
    max_reads: int = MAX_ROUNDS
    # Tokens read of one section.
    read_tokens: int = 1200
    rewrite_timeout: float = REWRITE_TIMEOUT_SECONDS

    @property
    def context_tokens(self) -> int:
        """The window the model is asked for: what a full round sends, and
        the answer. One value for every call of a turn and of the next."""
        return size_context(self.sections_per_round, self.read_tokens)

    @property
    def round_tokens(self) -> int:
        """Tokens of sections one prompt can carry in that window."""
        return size_round(self.context_tokens)


@dataclass(frozen=True)
class AskTurn:
    """A question accepted: what it is about and what it may read."""

    document: AskDocument
    question: str
    scope: AskScope | None
    # The candidates the question is asked over: the scope's, or all.
    pool: tuple[AskSection, ...]
    # Positions in `pool` of the sections to read whatever their rank.
    forced: list[int]
    # The last turns, as the model and the rewrite need them.
    history: list[AskHistoryEntry]
    # The thread the turn started from: it is stored there or not at all.
    thread_id: str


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
        self._ranker = ranker
        self._chat = chat
        self._config = config or AskConfig()
        # Where the ranker runs. One worker of its own in the application:
        # a cross-encoder over a long outline must not take the threads the
        # database and the page reads share. None: the loop's default.
        self._rank_executor = rank_executor
        self._writer = (
            AnswerWriter(chat=chat, page_text=page_text, context_tokens=self._config.context_tokens)
            if chat
            else None
        )

    @property
    def level(self) -> AskLevel:
        if self._ranker is None:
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
        if self._ranker is None:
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
        config, pool = self._config, turn.pool
        ranking = await self._rank(turn)
        ranked = order_by_score(ranking.scores)
        scores = normalise_scores(ranking.scores)
        queue = plan_reading(ranked, turn.forced)
        batch = self._take_round(turn, queue, 0, forced=len(turn.forced))
        message_id = uuid.uuid4().hex
        confidence = judge_confidence(ranking)
        unreadable = turn.document.outline.unreadable_sections
        yield SelectionEvent(
            message_id=message_id,
            level=self.level,
            confidence=confidence,
            section_count=len(pool),
            scope=turn.scope,
            candidates=select_candidates(pool, ranked, scores, batch),
            unreadable_sections=unreadable,
        )

        opened: list[int] = []
        reads: list[AskRead] = []
        by_ref = {section.ref: position for position, section in enumerate(pool)}
        answer = TurnAnswer()
        round_number = 1
        while batch:
            readings = []
            for position in batch:
                opened.append(position)
                reading = read_section(turn.document.index, pool[position], config.read_tokens)
                if reading is not None:
                    readings.append(reading)
                    reads.append(reading.read)
                    yield ReadEvent(reading.read)
            if self._writer is None:
                break
            batch = self._take_round(turn, queue, len(opened))
            async with aclosing(
                self._writer.write(
                    turn.document, turn.question, readings, turn.history, answer, last=not batch
                )
            ) as events:
                async for event in events:
                    yield event
            if answer.found or not batch:
                break
            # The model read the outline too: the sections it named go first.
            wanted = [by_ref[ref] for ref in answer.wanted if ref in by_ref]
            if wanted:
                queue = move_up(queue, len(opened), wanted)
                batch = self._take_round(turn, queue, len(opened))
            round_number += 1
            yield RoundEvent(round_number)

        sources = summarise_sources(
            reads,
            sections_total=len(turn.document.outline.sections),
            tokens_total=turn.document.outline.total_tokens,
        )
        yield SourcesEvent(sources)
        answered = self._writer is not None
        if answered and not answer.text.strip():
            yield ErrorEvent("The model returned an empty answer.")
            return
        found = answer.found if answered else bool(reads)
        now = datetime.now(UTC)
        stored = await self._threads.append(
            turn.thread_id,
            [
                AskMessage(
                    id=uuid.uuid4().hex,
                    role="user",
                    content=turn.question,
                    created_at=now,
                    scope=turn.scope,
                ),
                AskMessage(
                    id=message_id,
                    role="assistant",
                    content=answer.text if answered else "",
                    created_at=now,
                    level=self.level,
                    found=found,
                    confidence=confidence,
                    section_count=len(pool),
                    unreadable_sections=unreadable,
                    candidates=select_candidates(pool, ranked, scores, opened),
                    reads=tuple(reads),
                    citations=tuple(answer.citations),
                    sources=sources,
                    model_id=self.model_id,
                    applied_sequence=turn.document.applied_sequence,
                ),
            ],
        )
        if not stored:
            # Cleared while the turn ran: the reader asked to forget, and an
            # answer arriving late must not bring the conversation back.
            logger.info("Ask turn on %s not kept: its thread is gone", turn.document.analysis_id)
        yield DoneEvent(
            message_id=message_id,
            found=found,
            answer=answer.text if answered else None,
            model_id=self.model_id,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    def _take_round(
        self, turn: AskTurn, queue: list[int], already_read: int, *, forced: int = 0
    ) -> list[int]:
        """The sections of the next round. With a model, no more than its
        window holds: sections asked for past that are read in the order
        asked, and the rest waits for the next round."""
        config = self._config
        batch = take_round(
            queue,
            already_read,
            per_round=config.sections_per_round,
            max_reads=config.max_reads,
            forced=forced,
        )
        if self._writer is None:
            return batch
        return fit_round(
            batch, turn.pool, read_tokens=config.read_tokens, budget=config.round_tokens
        )

    async def _rank(self, turn: AskTurn) -> Ranking:
        """The sections ranked for the question. A follow-up is ranked twice,
        as asked and as rewritten to stand alone, and each section keeps its
        better score: a small model's rewrite can add what the question
        lacked, it must not be able to lose what the question said."""
        passages = [section.passage for section in turn.pool]
        asked = await self._score(turn.question, passages)
        standalone = await self._make_standalone(turn)
        if standalone == turn.question:
            return asked
        rewritten = await self._score(standalone, passages)
        return merge_rankings(asked, rewritten)

    async def _score(self, question: str, passages: list[str]) -> Ranking:
        """One call of the ranker, off the event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            self._rank_executor, self._ranker.rank, question, passages
        )

    async def _make_standalone(self, turn: AskTurn) -> str:
        """A follow-up rewritten to stand alone, for the ranker's sake. The
        question as asked on a first turn, without a model, or when the
        rewrite fails or takes too long: a turn is not lost for it."""
        if self._chat is None or not turn.history:
            return turn.question
        messages = build_rewrite_messages(turn.question, turn.history)
        reply = ""
        try:
            async with (
                asyncio.timeout(self._config.rewrite_timeout),
                aclosing(
                    self._chat.stream(messages, context_tokens=self._config.context_tokens)
                ) as stream,
            ):
                async for piece in stream:
                    reply += piece
                    # The question is the first line: nothing is read past it.
                    if "\n" in reply.lstrip() or len(reply) > QUESTION_MAX_CHARS:
                        break
        except ChatModelError:
            logger.warning("Could not rewrite a follow-up question; asked as written")
            return turn.question
        except TimeoutError:
            logger.warning("Rewriting a follow-up question took too long; asked as written")
            return turn.question
        return read_rewritten(reply, turn.question)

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
