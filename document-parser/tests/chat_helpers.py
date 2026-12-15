"""Chat over the library of the tests (#487), as the application wires it,
with a clock and ids that are the same every time."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from domain.chat_budget import DEFAULT_BUDGET
from domain.perimeter import Perimeter
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.chat_conversation_repo import SqliteConversationRepository
from persistence.chat_turn_repo import SqliteChatTurnRepository
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.tag_repo import SqliteTagRepository
from services.chat_anchor_service import ChatAnchorService
from services.chat_conversation_service import ChatConversationService
from services.chat_turn_runner import ChatTurnRunner
from services.document_standing import DocumentStandingService
from services.perimeter_service import PerimeterService
from tests.chat_library import (
    LEXICAL,
    MANUAL,
    build_current_analysis,
    build_loader,
    build_pipeline,
)
from tests.chat_samples import TickingClock

if TYPE_CHECKING:
    from domain.chat_budget import ChatBudget
    from services.ask_document import AskDocumentLoader
    from services.chat_documents import SelectionConfig

TURN_1 = "00000000-0000-4000-8000-000000000001"
TURN_2 = "00000000-0000-4000-8000-000000000002"
IN_MANUAL = Perimeter("document", document_id=MANUAL)


class CountedIds:
    """Ids that count: the first conversation is always the same one."""

    def __init__(self) -> None:
        self._count = 0

    def __call__(self) -> str:
        self._count += 1
        return str(uuid.UUID(int=self._count))


@dataclass
class ChatRig:
    service: ChatConversationService
    runner: ChatTurnRunner
    conversations: SqliteConversationRepository
    turns: SqliteChatTurnRepository
    # One entry each time Chat asked for the missing cards to be built.
    card_requests: list[str]
    # What loads a document to look for a cited passage again.
    loader: AskDocumentLoader


def build_chat(
    *,
    ranker: Any = LEXICAL,
    log_retention: float = 120.0,
    selection: SelectionConfig | None = None,
    chat: Any = None,
    budget: ChatBudget = DEFAULT_BUDGET,
    clock: TickingClock | None = None,
    **reading: Any,
) -> ChatRig:
    """Chat over the database of the test. `chat` is the model that writes
    the answers: without one, a turn stops at what it read. `reading` goes
    to `build_pipeline`: `sections_per_round`, `page_text`, `relates`."""
    clock = clock or TickingClock()
    card_requests: list[str] = []
    loader = build_loader()
    turns, conversations = SqliteChatTurnRepository(), SqliteConversationRepository()
    runner = ChatTurnRunner(turns=turns, now=clock, log_retention=log_retention, budget=budget)
    service = ChatConversationService(
        conversations=conversations,
        turns=turns,
        perimeters=PerimeterService(
            documents=SqliteDocumentRepository(),
            current_analysis=build_current_analysis(),
            tags=SqliteTagRepository(),
            cards=SqliteDocumentCardRepository(),
            prepare_cards=lambda missing: card_requests.append("asked") or len(missing),
        ),
        pipeline=build_pipeline(
            ranker=ranker,
            clock=clock,
            selection=selection,
            chat=chat,
            budget=budget,
            **reading,
        ),
        runner=runner,
        anchors=ChatAnchorService(
            turns=turns,
            standings=DocumentStandingService(
                current_analysis=build_current_analysis(), edits=SqliteAnalysisEditRepository()
            ),
            documents=loader,
            now=clock,
        ),
        now=clock,
        new_id=CountedIds(),
    )
    return ChatRig(service, runner, conversations, turns, card_requests, loader)


async def read_events(rig: ChatRig, turn_id: str, after: int = 0) -> list:
    """Every event of a turn numbered above `after`, read to its last."""
    return [record async for record in await rig.runner.subscribe(turn_id, after)]
