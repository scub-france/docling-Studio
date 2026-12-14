"""Wiring of the Chat tab (#483) and of what it reads in the library: the
document cards, then the conversations, built from what the application
already has.

Called by `bootstrap.builder`. Chat ranks with Ask's ranker, on Ask's rank
thread, and reads through Ask's document loader: one of each in the process.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from infra.docling_tree import DoclingTreeReader
from persistence.chat_conversation_repo import SqliteConversationRepository
from persistence.chat_turn_repo import SqliteChatTurnRepository
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.tag_repo import SqliteTagRepository
from services.chat_conversation_service import ChatConversationService
from services.chat_turn_runner import ChatTurnRunner
from services.chat_turn_service import ChatTurnService
from services.document_card_service import DocumentCardService
from services.perimeter_service import PerimeterService

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from domain.ports import (
        AnalysisRepository,
        ChatTurnRepository,
        ConversationRepository,
        CurrentAnalysisReader,
        DocumentRepository,
        SectionRanker,
    )
    from services.analysis_edit_service import AnalysisEditService
    from services.analysis_service import AnalysisService
    from services.ask_document import AskDocumentLoader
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
class ChatBackbone:
    """What the conversations are served from, built once: the turns that
    run live in the runner, which outlives every rebuild of the services."""

    conversations: ConversationRepository
    turns: ChatTurnRepository
    perimeters: PerimeterService
    cards: DocumentCardService
    runner: ChatTurnRunner
    readers: ChatReaders


def build_chat_backbone(
    document_repo: DocumentRepository,
    current_analysis: CurrentAnalysisReader,
    readers: ChatReaders,
    cards: DocumentCardService,
) -> ChatBackbone:
    """Built once at boot. `cards` is the service `wire_document_cards`
    returned: the one that hears of analyses and edits is the one Chat
    chooses its documents with."""
    turns = SqliteChatTurnRepository()
    return ChatBackbone(
        conversations=SqliteConversationRepository(),
        turns=turns,
        perimeters=PerimeterService(
            documents=document_repo, current_analysis=current_analysis, tags=SqliteTagRepository()
        ),
        cards=cards,
        runner=ChatTurnRunner(turns=turns, now=read_utc_now),
        readers=readers,
    )


def wire_chat_conversations(
    backbone: ChatBackbone, reading: ReadingConfig
) -> ChatConversationService:
    """The conversations, reading within `reading`: the bounds of Ask, which
    change in Settings. Built again whenever they do."""
    readers = backbone.readers
    return ChatConversationService(
        conversations=backbone.conversations,
        turns=backbone.turns,
        perimeters=backbone.perimeters,
        pipeline=ChatTurnService(
            documents=readers.documents,
            ranker=readers.ranker,
            reading=reading,
            now=read_utc_now,
            rank_executor=readers.rank_executor,
        ),
        runner=backbone.runner,
        now=read_utc_now,
        new_id=make_id,
    )
