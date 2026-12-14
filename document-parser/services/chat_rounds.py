"""The rounds of a chat turn (#489): the reading core, told as chat events.

The reading core opens sections round after round and has the model answer
from them (`services/reading_rounds.py`). It knows positions in a pool and
nothing of what a reader is shown. Here each of its events becomes the event
of a chat turn: a section under the label of its document, a citation pinned
to the text the turn read.

Every event marks the watch of the turn (`domain.chat_budget.TurnWatch`),
which is how a turn knows where its time went and when it has none left:

    past the soft deadline   the next round is not started; the turn says
                             the sections read do not answer, and ends
    past the hard deadline   the turn fails, keeping what it had shown
"""

from __future__ import annotations

from contextlib import aclosing
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, assert_never

from domain.ask import ChatModelError
from domain.ask_events import CitationEvent, DeltaEvent, ReadEvent, RoundEvent
from domain.ask_sections import has_words
from domain.chat_events import AnswerDelta, CitationAdded, RoundStarted, SectionOpened
from domain.chat_failures import TurnAbortedError, TurnFailure
from domain.chat_reading import OpenedSection, describe_citation, describe_read
from domain.element_reader import resolve
from domain.evidence import resolve_pointed
from domain.extraction import ExtractionSignals, judge_extraction
from domain.navigation import is_heading
from domain.proof import CitationProof
from services.ask_answer import NOT_FOUND_SENTENCE, AnswerWriter
from services.ask_cite import CitationBuilder, CitationRules
from services.chat_prompt import CHAT_REWRITE_RULES, neutralise_excerpt, size_chat_window
from services.chat_proof_service import ChatProofService, ProofMaterial, ReadPassage
from services.reading_rank import QuestionRanker, RewriteCall
from services.reading_rounds import ReadingRounds

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Mapping
    from concurrent.futures import Executor
    from datetime import datetime

    from domain.ask_events import ReadingEvent
    from domain.chat_budget import ChatBudget, TurnWatch
    from domain.chat_events import ProgressEvent
    from domain.chat_reading import PoolPlace, ReadableDocument
    from domain.chat_view import ChatCitation
    from domain.parse_index import DocumentIndex
    from domain.ports import ChatModel, ExtractionSignalsReader, PageTextReader, SectionRanker
    from services.ask_answer import TurnAnswer
    from services.chat_proof_service import RelatesCheck
    from services.reading_rounds import PoolEntry, Reading, ReadingConfig, ReadingRequest

MODEL_EMPTY = "The model returned an empty answer. Ask again."


@dataclass(frozen=True)
class ChatAnswering:
    """How Chat reads and answers: the rounds of the reading core within
    the bounds of a turn, with the model that words the answers when there
    is one. Without a model a turn stops at the sections read (level "find")."""

    rounds: ReadingRounds
    budget: ChatBudget
    # Says what each citation of an answer is worth.
    proof: ChatProofService
    # Makes a follow-up stand alone before it is ranked; None where Chat is off.
    rewriter: QuestionRanker | None = None
    chat: ChatModel | None = None


@dataclass(frozen=True)
class AnsweringParts:
    """What the answers of Chat are built from. The model and the bounds of
    a round follow Settings; the ranker is built once."""

    # The bounds of Ask's rounds, shared on purpose.
    reading: ReadingConfig
    budget: ChatBudget
    chat: ChatModel | None
    page_text: PageTextReader | None
    ranker: SectionRanker | None
    # What is known of the reading of an analysis, for the proof.
    signals: ExtractionSignalsReader
    rank_executor: Executor | None = None
    # The relation of a sentence to its passage, where it is looked at.
    relates: RelatesCheck | None = None


def build_answering(parts: AnsweringParts) -> ChatAnswering:
    """The rounds of Chat in the window its prompt needs, reading as many
    sections in a turn as its budget says. Its citations are pointed
    evidence: the document's own text, never the model's."""
    budget, chat = parts.budget, parts.chat
    reading = replace(
        parts.reading, budget=replace(parts.reading.budget, max_reads=budget.max_reads)
    )
    window = size_chat_window(reading)
    writer = None
    if chat is not None:
        citing = CitationRules(locate=resolve_pointed, max_citations=budget.max_citations)
        writer = AnswerWriter(
            chat=chat,
            citations=CitationBuilder(page_text=parts.page_text, rules=citing),
            context_tokens=window.context_tokens,
            drop_unclosed_markers=True,
            excerpt_text=neutralise_excerpt,
        )
    rewriter = None
    if parts.ranker is not None:
        rewrite = RewriteCall(CHAT_REWRITE_RULES, budget.rewrite_timeout, window.context_tokens)
        rewriter = QuestionRanker(
            ranker=parts.ranker, chat=chat, rewrite=rewrite, executor=parts.rank_executor
        )
    return ChatAnswering(
        rounds=ReadingRounds(writer=writer, config=window.reading),
        budget=budget,
        proof=ChatProofService(signals=parts.signals, relates=parts.relates, budget=budget),
        rewriter=rewriter,
        chat=chat,
    )


@dataclass(frozen=True)
class TurnPool:
    """The sections a turn may open: as a reader is shown them, and as the
    reading core takes them, position for position."""

    places: tuple[PoolPlace, ...]
    entries: tuple[PoolEntry, ...]
    # The documents read, their index and what is known of their reading,
    # each by the id of the analysis read.
    documents: Mapping[str, ReadableDocument]
    indexes: Mapping[str, DocumentIndex]
    signals: Mapping[str, ExtractionSignals]


@dataclass
class TurnReadings:
    """What the rounds of a turn have opened, cited and answered so far."""

    reading: Reading
    opened: list[OpenedSection] = field(default_factory=list)
    citations: list[ChatCitation] = field(default_factory=list)
    # The element each citation is in, by its number.
    cited: dict[int, ReadPassage] = field(default_factory=dict)
    round: int = 1

    @property
    def answer(self) -> TurnAnswer:
        return self.reading.answer


class ChatRounds:
    def __init__(self, *, answering: ChatAnswering, now: Callable[[], datetime]) -> None:
        self._rounds = answering.rounds
        self._writes = answering.chat is not None
        self._now = now

    async def run(
        self, pool: TurnPool, request: ReadingRequest, told: TurnReadings, watch: TurnWatch
    ) -> AsyncIterator[ProgressEvent]:
        """The rounds of the turn as its events; `told` holds afterwards
        what they opened, cited and answered.

        Raises:
            TurnAbortedError: the model failed or wrote nothing, or the turn
                passed its hard deadline.
        """
        try:
            async with aclosing(self._rounds.run(request, told.reading)) as events:
                async for event in events:
                    read = isinstance(event, ReadEvent)
                    watch.mark("reading" if read else "answering", self._now())
                    if isinstance(event, RoundEvent) and watch.is_closing:
                        # No time for another round: the last one said the
                        # sections read do not answer, and that is the outcome.
                        told.answer.text = NOT_FOUND_SENTENCE
                        break
                    told_event = _tell(pool, told, event)
                    if told_event is not None:
                        yield told_event
        except ChatModelError as exc:
            raise TurnAbortedError(TurnFailure("model_unavailable", str(exc))) from exc
        watch.mark("answering" if self._writes else "reading", self._now())
        if self._writes and not told.answer.text.strip():
            raise TurnAbortedError(TurnFailure("model_empty", MODEL_EMPTY))


def _tell(pool: TurnPool, told: TurnReadings, event: ReadingEvent) -> ProgressEvent | None:
    """An event of the reading core as the turn sends it, counted in `told`.

    None for the words of a reply that says the sections read do not answer:
    "not found" is shown as an outcome, with what was read (§6.4), never as
    a sentence of the model that the outcome would then replace."""
    match event:
        case ReadEvent():
            # The core has just opened the section it reports.
            place = pool.places[told.reading.opened[-1]]
            opened = OpenedSection(place=place, round=told.round, read=event.read)
            told.opened.append(opened)
            return SectionOpened(describe_read(opened, len(told.opened)))
        case RoundEvent():
            told.round = event.round
            return RoundStarted(event.round)
        case DeltaEvent():
            return AnswerDelta(event.text) if told.answer.verdict is not False else None
        case CitationEvent():
            citation = _cite(pool, event)
            element = resolve(pool.indexes[event.analysis_id], citation.ref)
            told.citations.append(citation)
            told.cited[citation.n] = ReadPassage(citation.label, citation.ref, element.text)
            return CitationAdded(citation)
        case _:
            assert_never(event)


def _cite(pool: TurnPool, event: CitationEvent) -> ChatCitation:
    """A citation of the reading core in its document, with the two links
    of its proof that are known as it is sent: its passage, and how far the
    reading of its page can be trusted."""
    signals = pool.signals.get(event.analysis_id, ExtractionSignals())
    extraction = judge_extraction(signals, event.citation, event.passage)
    proof = CitationProof(passage=event.passage, extraction=extraction)
    return describe_citation(pool.documents[event.analysis_id], event.citation, proof)


def gather_proof_material(pool: TurnPool, told: TurnReadings) -> ProofMaterial:
    """What the answer of a turn is proved from: its citations, and every
    passage the model was given, under the label of its document."""
    read = [
        ReadPassage(pool.documents[opened.document.analysis_id].label, element.ref, element.text)
        for opened in told.answer.readings
        for element in opened.reading.elements
        if has_words(element.text) and not is_heading(element.label)
    ]
    return ProofMaterial(
        answer=told.answer.text, citations=tuple(told.citations), cited=told.cited, read=read
    )
