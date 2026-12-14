"""The library the Chat tests read (#487), in a database: the manual of the
e2e suites (a preamble, four sections and a table,
`e2e/api/.../fixtures/manual.docling.json`) and a page with nothing to read.
And the pipeline of a turn over it, as the application wires it."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from docling_core.types.doc import DoclingDocument, Size

from domain.chat_budget import DEFAULT_BUDGET
from domain.models import AnalysisJob, AnalysisStatus, Document
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_pages import extract_pages_detail
from infra.docling_tree import DoclingTreeReader
from infra.rankers.lexical import LexicalRanker
from infra.rankers.prefilter import PrefilteredRanker
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from services.analysis_edit_service import AnalysisEditService
from services.ask_document import AskDocumentLoader
from services.ask_turn import AskConfig
from services.chat_documents import ChatDocumentSelector, SelectionConfig
from services.chat_ranking import TurnRanker
from services.chat_rounds import AnsweringParts, build_answering
from services.chat_turn_service import ChatTurnService
from services.current_analysis import CurrentAnalysisResolver
from services.document_card_service import DocumentCardService
from services.extraction_signals import ExtractionSignalsService
from tests.analysis_state_helpers import set_selection
from tests.chat_samples import TickingClock

if TYPE_CHECKING:
    from domain.ask import Ranking
    from domain.chat_budget import ChatBudget

MANUAL_JSON = (
    Path(__file__).resolve().parents[2]
    / "e2e/api/src/test/resources/common/data/fixtures/manual.docling.json"
)
MANUAL = "doc-manual"
MANUAL_ANALYSIS = "analysis-manual"
BLANK = "doc-blank"
BLANK_ANALYSIS = "analysis-blank"
FILTER_QUESTION = "How often should the water filter be replaced?"
# What stands for "the lexical ranker" where a test may also give none.
LEXICAL = "lexical"


class GatedRanker:
    """A ranker that waits to be let through: a turn stays where the test
    wants it, in the middle of its ranking."""

    def __init__(self) -> None:
        self._ranker = LexicalRanker()
        self.gate = threading.Event()

    def rank(self, question: str, passages: list[str]) -> Ranking:
        # Bounded, so that a test that fails never leaves a thread waiting.
        self.gate.wait(timeout=30)
        return self._ranker.rank(question, passages)


def read_manual() -> DoclingDocument:
    return DoclingDocument.model_validate_json(MANUAL_JSON.read_text())


def build_blank() -> DoclingDocument:
    """A page nothing was read on: a scan without a text layer."""
    document = DoclingDocument(name="blank")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    return document


async def add_document(
    doc_id: str, analysis_id: str, filename: str, document: DoclingDocument
) -> None:
    """One document with one completed analysis of `document`, its current one."""
    await SqliteDocumentRepository().insert(
        Document(id=doc_id, filename=filename, storage_path=f"/tmp/{filename}", page_count=2)
    )
    await add_analysis(doc_id, analysis_id, filename, document)


async def add_analysis(
    doc_id: str, analysis_id: str, filename: str, document: DoclingDocument
) -> None:
    """A completed analysis of `document`, which becomes the current one of
    the document `doc_id`."""
    pages, _ = extract_pages_detail(document)
    job = AnalysisJob(
        id=analysis_id,
        document_id=doc_id,
        status=AnalysisStatus.COMPLETED,
        content_markdown=filename,
        content_html=f"<p>{filename}</p>",
        pages_json=json.dumps([asdict(page) for page in pages]),
        document_json=document.model_dump_json(),
    )
    analyses = SqliteAnalysisRepository()
    await analyses.insert(job)
    await analyses.update_status(job)
    await set_selection(doc_id, analysis_id)


async def seed_library() -> None:
    """The schema, the manual, and the blank page."""
    await database.init_db()
    await add_document(MANUAL, MANUAL_ANALYSIS, "manual.pdf", read_manual())
    await add_document(BLANK, BLANK_ANALYSIS, "scan.pdf", build_blank())


def build_current_analysis() -> CurrentAnalysisResolver:
    return CurrentAnalysisResolver(
        state_repo=SqliteDocumentAnalysisRepository(), analysis_repo=SqliteAnalysisRepository()
    )


def build_edits() -> AnalysisEditService:
    return AnalysisEditService(
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        analysis_state_repo=SqliteDocumentAnalysisRepository(),
        current_analysis=build_current_analysis(),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )


async def build_cards() -> int:
    """The card of every analysed document that has none: what the
    application does in the background. How many were built."""
    cards = DocumentCardService(
        card_repo=SqliteDocumentCardRepository(),
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        current_analysis=build_current_analysis(),
        results=build_edits(),
        tree_reader=DoclingTreeReader(),
    )
    return await cards.backfill()


def build_loader() -> AskDocumentLoader:
    """What loads an analysis with its saved edits, as Ask and Chat share it."""
    return AskDocumentLoader(
        analysis_repo=SqliteAnalysisRepository(),
        document_repo=SqliteDocumentRepository(),
        results=build_edits(),
        tree_reader=DoclingTreeReader(),
    )


def build_pipeline(
    *,
    ranker: Any = LEXICAL,
    clock: Any = None,
    sections_per_round: int = 3,
    selection: SelectionConfig | None = None,
    chat: Any = None,
    budget: ChatBudget = DEFAULT_BUDGET,
    page_text: Any = None,
    relates: Any = None,
) -> ChatTurnService:
    """The pipeline of a turn over the database of the test, its two rankers
    built around `ranker` as the application builds them. `chat` is the
    model that writes the answers: without one, a turn stops at what it read;
    `page_text` reads the characters of a page, to place a quote on it;
    `relates` is the `RelatesCheck` of the proof, off without one."""
    loader = build_loader()
    ranker = LexicalRanker() if ranker == LEXICAL else ranker
    selection = selection or SelectionConfig()
    cards = PrefilteredRanker(ranker, LexicalRanker(), limit=selection.card_prefilter)
    return ChatTurnService(
        selector=ChatDocumentSelector(
            documents=loader,
            card_ranker=TurnRanker(cards) if ranker else None,
            config=selection,
        ),
        ranker=TurnRanker(ranker) if ranker else None,
        answering=build_answering(
            AnsweringParts(
                reading=AskConfig(sections_per_round=sections_per_round).reading,
                budget=budget,
                chat=chat,
                page_text=page_text,
                ranker=ranker or None,
                signals=ExtractionSignalsService(
                    analyses=SqliteAnalysisRepository(),
                    reviews=SqlitePageReviewRepository(),
                    edits=SqliteAnalysisEditRepository(),
                ),
                relates=relates,
            )
        ),
        now=clock or TickingClock(),
    )
