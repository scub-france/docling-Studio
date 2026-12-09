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
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.ask import (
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
    judge_confidence,
    merge_rankings,
    normalise_scores,
    order_by_score,
    plan_reading,
    select_candidates,
    summarise_sources,
    take_round,
)
from domain.ask_sections import find_scope, find_sections, read_section
from services.ask_answer import AnswerWriter, TurnAnswer
from services.ask_prompt import build_rewrite_messages, read_rewritten
from services.navigation_config import MAX_ROUNDS

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.ask import AskEvent, AskLevel, AskRead, AskScope
    from domain.ask_sections import AskSection
    from domain.ports import AskThreadRepository, ChatModel, PageTextReader, SectionRanker
    from services.ask_document import AskDocument, AskDocumentLoader

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AskConfig:
    """The bounds of a turn. The last two are the MCP ones, shared on purpose:
    one reading budget for both ways of asking a document."""

    sections_per_round: int = 3
    # Sections read in a turn, all rounds together.
    max_reads: int = MAX_ROUNDS
    # Tokens read of one section.
    read_tokens: int = 1200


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
    history: list[AskMessage]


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
    ) -> None:
        self._documents = documents
        self._threads = threads
        self._ranker = ranker
        self._chat = chat
        self._config = config or AskConfig()
        self._writer = AnswerWriter(chat=chat, page_text=page_text) if chat else None

    @property
    def level(self) -> AskLevel:
        if self._ranker is None:
            return "off"
        return "answer" if self._chat is not None else "find"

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
            history=await self._threads.list_messages(analysis_id),
        )

    async def run(self, turn: AskTurn) -> AsyncIterator[AskEvent]:
        """The events of the turn, in order. Ends with `done`, or with `error`
        when it could not be finished; only a finished turn is stored."""
        try:
            async for event in self._run(turn):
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
        bounds = {"per_round": config.sections_per_round, "max_reads": config.max_reads}
        batch = take_round(queue, 0, forced=len(turn.forced), **bounds)
        message_id = uuid.uuid4().hex
        confidence = judge_confidence(ranking)
        yield SelectionEvent(
            message_id=message_id,
            level=self.level,
            confidence=confidence,
            section_count=len(pool),
            scope=turn.scope,
            candidates=select_candidates(pool, ranked, scores, batch),
        )

        opened: list[int] = []
        reads: list[AskRead] = []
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
            batch = take_round(queue, len(opened), **bounds)
            async for event in self._writer.write(
                turn.document, turn.question, readings, turn.history, answer, last=not batch
            ):
                yield event
            if answer.found or not batch:
                break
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
        await self._threads.append(
            turn.document.analysis_id,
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
                    candidates=select_candidates(pool, ranked, scores, opened),
                    reads=tuple(reads),
                    citations=tuple(answer.citations),
                    sources=sources,
                    model_id=self.model_id,
                    applied_sequence=turn.document.applied_sequence,
                ),
            ],
        )
        yield DoneEvent(
            message_id=message_id,
            found=found,
            answer=answer.text if answered else None,
            model_id=self.model_id,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    async def _rank(self, turn: AskTurn) -> Ranking:
        """The sections ranked for the question. A follow-up is ranked twice,
        as asked and as rewritten to stand alone, and each section keeps its
        better score: a small model's rewrite can add what the question
        lacked, it must not be able to lose what the question said."""
        passages = [section.passage for section in turn.pool]
        asked = await asyncio.to_thread(self._ranker.rank, turn.question, passages)
        standalone = await self._make_standalone(turn)
        if standalone == turn.question:
            return asked
        rewritten = await asyncio.to_thread(self._ranker.rank, standalone, passages)
        return merge_rankings(asked, rewritten)

    async def _make_standalone(self, turn: AskTurn) -> str:
        """A follow-up rewritten to stand alone, for the ranker's sake. The
        question as asked on a first turn, without a model, or when the
        rewrite fails: a turn is not lost for it."""
        if self._chat is None or not turn.history:
            return turn.question
        try:
            pieces = [
                piece
                async for piece in self._chat.stream(
                    build_rewrite_messages(turn.question, turn.history)
                )
            ]
        except ChatModelError:
            logger.warning("Could not rewrite a follow-up question; asked as written")
            return turn.question
        return read_rewritten("".join(pieces), turn.question)

    async def read_thread(self, analysis_id: str) -> AskThread:
        """The conversation kept with an analysis, each answer told whether the
        document changed since."""
        job = await self._documents.require_analysis(analysis_id)
        messages = await self._threads.list_messages(job.id)
        if not messages:
            return AskThread(analysis_id=job.id)
        sequence = await self._documents.read_sequence(job)
        return AskThread(
            analysis_id=job.id,
            messages=tuple(replace(m, stale=is_stale(m, sequence)) for m in messages),
        )

    async def clear_thread(self, analysis_id: str) -> None:
        job = await self._documents.require_analysis(analysis_id)
        await self._threads.clear(job.id)
