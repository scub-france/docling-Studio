"""Wiring of the Chat tab (#483) and of what it reads in the library: the
document cards, then the conversations, built from what the application
already has.

Called by `bootstrap.builder`. Chat ranks with Ask's ranker, on Ask's rank
thread, reads through Ask's document loader and has Ask's model write its
answers: one of each in the process.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from infra.docling_tree import DoclingTreeReader
from infra.rankers.lexical import LexicalRanker
from infra.rankers.prefilter import PrefilteredRanker
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.chat_conversation_repo import SqliteConversationRepository
from persistence.chat_turn_repo import SqliteChatTurnRepository
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from persistence.tag_repo import SqliteTagRepository
from services.chat_anchor_service import ChatAnchorService
from services.chat_conversation_service import ChatConversationService
from services.chat_documents import ChatDocumentSelector
from services.chat_ranking import TurnRanker
from services.chat_rounds import AnsweringParts, build_answering
from services.chat_turn_runner import ChatTurnRunner
from services.chat_turn_service import ChatTurnService
from services.document_card_service import DocumentCardService
from services.document_standing import DocumentStandingService
from services.extraction_signals import ExtractionSignalsService
from services.perimeter_service import PerimeterService

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from domain.chat_budget import ChatBudget
    from domain.ports import (
        AnalysisRepository,
        ChatModel,
        ChatTurnRepository,
        ConversationRepository,
        CurrentAnalysisReader,
        DocumentRepository,
        PageTextReader,
        SectionRanker,
    )
    from services.analysis_edit_service import AnalysisEditService
    from services.analysis_service import AnalysisService
    from services.ask_document import AskDocumentLoader
    from services.chat_documents import SelectionConfig
    from services.chat_proof_service import RelatesCheck
    from services.reading_rounds import ReadingConfig


# --- Document cards (#486) -----------------------------------------------------


@dataclass(frozen=True)
class DocumentCardParts:
    """What the cards are built from and who tells them to build."""

    document_repo: DocumentRepository
    analysis_repo: AnalysisRepository
    current_analysis: CurrentAnalysisReader
    analysis_service: AnalysisService
    analysis_edit_service: AnalysisEditService


def wire_document_cards(parts: DocumentCardParts) -> DocumentCardService:
    """The card service (#486), told of every completed analysis and of every
    saved edit. It is added to the listeners of both: the page reviews keep
    hearing of saved edits."""
    service = DocumentCardService(
        card_repo=SqliteDocumentCardRepository(),
        analysis_repo=parts.analysis_repo,
        document_repo=parts.document_repo,
        current_analysis=parts.current_analysis,
        results=parts.analysis_edit_service,
        tree_reader=DoclingTreeReader(),
    )
    parts.analysis_service.add_completion_listener(service)
    parts.analysis_edit_service.add_result_listener(service)
    return service


# --- Conversations and their turns (#487) --------------------------------------


def read_utc_now() -> datetime:
    """The clock of Chat."""
    return datetime.now(UTC)


def make_id() -> str:
    """The id of a new conversation."""
    return str(uuid.uuid4())


@dataclass(frozen=True)
class ChatReaders:
    """What Chat shares with Ask: how a document is loaded and ranked."""

    documents: AskDocumentLoader
    ranker: SectionRanker | None
    rank_executor: Executor


@dataclass(frozen=True)
class ChatParts:
    """What Chat is built from: the library, what it shares with Ask, the
    cards its documents are chosen by, how many it keeps, and the bounds of
    a turn."""

    document_repo: DocumentRepository
    current_analysis: CurrentAnalysisReader
    readers: ChatReaders
    cards: DocumentCardService
    selection: SelectionConfig
    budget: ChatBudget
    # Where the confidence of an analysis is read, for the proof of what
    # is cited of it.
    analysis_repo: AnalysisRepository
    # The relation of a sentence to its passage, where the ranker looks at
    # it (CHAT_PROOF_RELATES); None: it does not.
    relates: RelatesCheck | None = None


@dataclass(frozen=True)
class ChatWriting:
    """What follows Settings: the bounds of Ask's rounds, and the model
    that writes the answers, with what places a quote on its page."""

    reading: ReadingConfig
    chat: ChatModel | None
    page_text: PageTextReader | None


@dataclass(frozen=True)
class ChatBackbone:
    """What the conversations are served from, built once: the turns that
    run live in the runner, which outlives every rebuild of the services."""

    conversations: ConversationRepository
    turns: ChatTurnRepository
    perimeters: PerimeterService
    runner: ChatTurnRunner
    selector: ChatDocumentSelector
    # Scores the sections of the documents kept; None: Chat is off.
    ranker: TurnRanker | None
    readers: ChatReaders
    budget: ChatBudget
    signals: ExtractionSignalsService
    relates: RelatesCheck | None
    # Where the citations of stored turns stand now, and their re-check (#493).
    anchors: ChatAnchorService


def build_chat_backbone(parts: ChatParts) -> ChatBackbone:
    """Built once at boot. The card service is the one `wire_document_cards`
    returned: asked to catch up when a perimeter holds a document whose
    card is not built."""
    turns = SqliteChatTurnRepository()
    readers = parts.readers
    edits = SqliteAnalysisEditRepository()
    return ChatBackbone(
        conversations=SqliteConversationRepository(),
        turns=turns,
        perimeters=PerimeterService(
            documents=parts.document_repo,
            current_analysis=parts.current_analysis,
            tags=SqliteTagRepository(),
            cards=SqliteDocumentCardRepository(),
            prepare_cards=parts.cards.start_backfill,
        ),
        runner=ChatTurnRunner(turns=turns, now=read_utc_now, budget=parts.budget),
        selector=ChatDocumentSelector(
            documents=readers.documents,
            card_ranker=_build_card_ranker(readers, parts.selection.card_prefilter),
            config=parts.selection,
        ),
        ranker=TurnRanker(readers.ranker, readers.rank_executor) if readers.ranker else None,
        readers=readers,
        budget=parts.budget,
        signals=ExtractionSignalsService(
            analyses=parts.analysis_repo,
            reviews=SqlitePageReviewRepository(),
            edits=edits,
        ),
        relates=parts.relates,
        anchors=ChatAnchorService(
            turns=turns,
            standings=DocumentStandingService(current_analysis=parts.current_analysis, edits=edits),
            documents=readers.documents,
            now=read_utc_now,
        ),
    )


def _build_card_ranker(readers: ChatReaders, limit: int) -> TurnRanker | None:
    """Ask's ranker over document cards: past `limit` cards, BM25 keeps the
    best and only those reach it (docs/design/chat-tab.md, Appendix A.4).
    A card is twice as long as a section passage, hence a limit of its own."""
    if readers.ranker is None:
        return None
    narrowed = PrefilteredRanker(readers.ranker, LexicalRanker(), limit=limit)
    return TurnRanker(narrowed, readers.rank_executor)


def wire_chat_conversations(
    backbone: ChatBackbone, writing: ChatWriting
) -> ChatConversationService:
    """The conversations, read and answered as `writing` says: the bounds of
    Ask and its model, which change in Settings. Built again whenever they do."""
    answering = build_answering(
        AnsweringParts(
            reading=writing.reading,
            budget=backbone.budget,
            chat=writing.chat,
            page_text=writing.page_text,
            ranker=backbone.readers.ranker,
            signals=backbone.signals,
            rank_executor=backbone.readers.rank_executor,
            relates=backbone.relates,
        )
    )
    return ChatConversationService(
        conversations=backbone.conversations,
        turns=backbone.turns,
        perimeters=backbone.perimeters,
        pipeline=ChatTurnService(
            selector=backbone.selector,
            ranker=backbone.ranker,
            answering=answering,
            now=read_utc_now,
        ),
        runner=backbone.runner,
        anchors=backbone.anchors,
        now=read_utc_now,
        new_id=make_id,
    )
