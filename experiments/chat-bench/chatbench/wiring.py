"""One chat turn, as the application wires it, with the bench's knobs.

The pipeline is the product's `ChatTurnService` with its selector, its two
rankers, its rounds, its answer writer and its proof, built the way
`bootstrap/chat_wiring.py` and the product's tests build them. Four knobs
are the bench's, and two of them are set by swapping a name in a product
module for the length of a run, never by editing it:

    K, the prefilter       `SelectionConfig`, as the settings give it
    first round            `order_first_round` in `services.chat_turn_service`:
                           the product's, or the pool in score order
    citation locator       `resolve_pointed` in `services.chat_rounds` while
                           the answering is built: the product's (arm B), or
                           Ask's `locate_as_quoted` (arm A)
    relation (link 2b)     a `RelatesCheck` over a ranker, or off

A turn is run to its end and every event is kept with the wall-clock moment
it came: what the scores and the latencies are read from.
"""

from __future__ import annotations

import time
from contextlib import aclosing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from chatbench import (
    PARSER_DIR,  # noqa: F401
    library,
)
from domain.chat_budget import DEFAULT_BUDGET
from domain.chat_events import (
    AnswerDelta,
    CitationAdded,
    DocumentsSelected,
    ProofUpdated,
    SectionOpened,
    SectionsRanked,
    TurnCompleted,
)
from domain.chat_failures import TurnAbortedError
from domain.evidence import locate_as_quoted
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from services import chat_rounds, chat_turn_service
from services.ask_turn import AskConfig
from services.chat_documents import ChatDocumentSelector, SelectionConfig, TurnPlan
from services.chat_proof_service import RelatesCheck
from services.chat_ranking import TurnRanker
from services.chat_rounds import AnsweringParts, build_answering
from services.chat_turn_service import ChatTurnService
from services.extraction_signals import ExtractionSignalsService

if TYPE_CHECKING:
    from collections.abc import Iterator

    from domain.perimeter import Perimeter

FirstRound = Literal["per-document", "by-score"]
Locator = Literal["pointed", "quoted"]


def _by_score(order, owners):
    """The pool in score order: the first round takes the best sections,
    whatever document they are of."""
    return list(order)


@contextmanager
def first_round_rule(rule: FirstRound) -> Iterator[None]:
    product = chat_turn_service.order_first_round
    if rule == "by-score":
        chat_turn_service.order_first_round = _by_score
    try:
        yield
    finally:
        chat_turn_service.order_first_round = product


@contextmanager
def citation_locator(locator: Locator) -> Iterator[None]:
    product = chat_rounds.resolve_pointed
    if locator == "quoted":
        chat_rounds.resolve_pointed = locate_as_quoted
    try:
        yield
    finally:
        chat_rounds.resolve_pointed = product


@dataclass(frozen=True)
class TurnSetup:
    card_ranker: Any
    section_ranker: Any
    model: Any = None
    documents_per_turn: int = 4
    card_prefilter: int = 100
    locator: Locator = "pointed"
    relates_ranker: Any = None
    relates_scores_meaning: bool = True
    sections_per_round: int = 3
    max_reads: int | None = None
    read_tokens: int = 1200


def real_clock() -> datetime:
    return datetime.now(UTC)


def build_turns(setup: TurnSetup) -> ChatTurnService:
    """The product's pipeline of a turn over the library the run has open."""
    reading = AskConfig(
        sections_per_round=setup.sections_per_round,
        max_reads=setup.max_reads or AskConfig().max_reads,
        read_tokens=setup.read_tokens,
    ).reading
    relates = None
    if setup.relates_ranker is not None:
        meaning = setup.relates_scores_meaning
        relates = RelatesCheck(ranker=setup.relates_ranker, scores_meaning=lambda: meaning)
    with citation_locator(setup.locator):
        answering = build_answering(
            AnsweringParts(
                reading=reading,
                budget=DEFAULT_BUDGET,
                chat=setup.model,
                page_text=None,
                ranker=setup.section_ranker,
                signals=ExtractionSignalsService(
                    analyses=SqliteAnalysisRepository(),
                    reviews=SqlitePageReviewRepository(),
                    edits=SqliteAnalysisEditRepository(),
                ),
                relates=relates,
            )
        )
    selection = SelectionConfig(
        documents_per_turn=setup.documents_per_turn, card_prefilter=setup.card_prefilter
    )
    return ChatTurnService(
        selector=ChatDocumentSelector(
            documents=library.loader(),
            card_ranker=TurnRanker(setup.card_ranker),
            config=selection,
        ),
        ranker=TurnRanker(setup.section_ranker),
        answering=answering,
        now=real_clock,
    )


@dataclass
class TurnRecord:
    """What a turn did, event by event, with the seconds since it was asked."""

    seconds_to_first_event: float | None = None
    seconds_to_documents: float | None = None
    seconds_to_first_word: float | None = None
    seconds_total: float | None = None
    selected: DocumentsSelected | None = None
    ranked: SectionsRanked | None = None
    opened: list[Any] = field(default_factory=list)
    citations: list[Any] = field(default_factory=list)
    proof: ProofUpdated | None = None
    completed: TurnCompleted | None = None
    failure: str | None = None


async def run_turn(
    turns: ChatTurnService,
    perimeter: Perimeter,
    question: str,
    *,
    first_round: FirstRound = "per-document",
) -> TurnRecord:
    """One question, asked alone over `perimeter`, run to its end."""
    record = TurnRecord()
    started = time.perf_counter()
    scope = await library.perimeters().resolve(perimeter)
    plan = TurnPlan(question=question, scope=scope, labels={})
    try:
        with first_round_rule(first_round):
            async with aclosing(turns.run(plan)) as events:
                async for event in events:
                    _keep(record, event, time.perf_counter() - started)
    except TurnAbortedError as aborted:
        record.failure = aborted.failure.code
    record.seconds_total = time.perf_counter() - started
    return record


def _keep(record: TurnRecord, event: Any, at: float) -> None:
    if record.seconds_to_first_event is None:
        record.seconds_to_first_event = at
    if isinstance(event, DocumentsSelected):
        record.selected, record.seconds_to_documents = event, at
    elif isinstance(event, SectionsRanked):
        record.ranked = event
    elif isinstance(event, SectionOpened):
        record.opened.append(event.read)
    elif isinstance(event, AnswerDelta):
        if record.seconds_to_first_word is None and event.text.strip():
            record.seconds_to_first_word = at
    elif isinstance(event, CitationAdded):
        record.citations.append(event.citation)
    elif isinstance(event, ProofUpdated):
        record.proof = event
    elif isinstance(event, TurnCompleted):
        record.completed = event
