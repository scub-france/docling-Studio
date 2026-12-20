"""What the Ask tests share (#462): a small manual as a Docling document, a
database seeded with it, and the doubles a turn is driven with.

The manual: a title with a sentence under it, then numbered sections, two
elements each at most, over two pages. Small enough to read in a test,
shaped like the documents Ask meets (a title above everything, text before
the first section, a table).
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from domain.ask import Ranking
from domain.ask_markers import format_mark
from domain.authorization import AccessScope
from domain.models import AnalysisJob, AnalysisStatus, Document
from domain.quote_marks import Glyph
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_pages import extract_pages_detail
from infra.docling_tree import DoclingTreeReader
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.ask_thread_repo import SqliteAskThreadRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.analysis_edit_service import AnalysisEditService
from services.ask_document import AskDocumentLoader
from services.ask_service import AskConfig, AskService
from services.current_analysis import CurrentAnalysisResolver
from tests.analysis_state_helpers import set_selection

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Callable

    from domain.ask import ChatMessage

DOC = "doc-1"
ANALYSIS = "analysis-1"

INTRO = "This manual covers the installation, the upkeep and the guarantee of the unit."
SECTIONS = (
    (
        "1 Installation",
        "Fix the unit on a level base. Tighten the four bolts with a torque wrench.",
    ),
    ("2 Maintenance", "Replace the water filter every six months. Clean the fins with a brush."),
    ("3 Warranty", "The compressor is covered for five years. Other parts for two years."),
    ("4 Safety", "Disconnect the power supply before opening the casing."),
    ("5 Disposal", "Hand the unit to an approved recycling centre."),
    ("6 Spare parts", "Order spare parts with the serial number of the unit."),
    ("7 Contact", "Write to the service desk for anything else."),
)
PAGE_WIDTH, PAGE_HEIGHT = 600, 800
# The mark of the first citation, as an answer carries it.
MARK_1 = format_mark(1)
# A sentence whose text layer is shifted: what a PDF without character map
# gives for "cet appareil peut être utilisé par des enfants s'il est utilisé
# sous surveillance".
GARBLED = "FHW DSSDUHLO SHXW rWUH XWLOLVp SDU GHV HQIDQWV V·LO HVW XWLOLVp VRXV VXUYHLOODQFH"


def build_manual(sections: int = 4, *, with_table: bool = False) -> DoclingDocument:
    """The manual with its first `sections` sections: two on the first page,
    the others on the second."""
    document = DoclingDocument(name="manual")
    for page_no in (1, 2):
        document.add_page(page_no=page_no, size=Size(width=PAGE_WIDTH, height=PAGE_HEIGHT))
    tops = {1: 40, 2: 40}

    def prov(page_no: int) -> ProvenanceItem:
        top = tops[page_no]
        tops[page_no] += 40
        return ProvenanceItem(
            page_no=page_no, bbox=BoundingBox(l=50, t=top, r=550, b=top + 30), charspan=(0, 1)
        )

    document.add_title(text="Heat pump manual", prov=prov(1))
    document.add_text(label=DocItemLabel.TEXT, text=INTRO, prov=prov(1))
    for position, (heading, body) in enumerate(SECTIONS[:sections]):
        page_no = 1 if position < 2 else 2
        document.add_heading(text=heading, level=1, prov=prov(page_no))
        document.add_text(label=DocItemLabel.TEXT, text=body, prov=prov(page_no))
        if with_table and heading == "2 Maintenance":
            document.add_table(data=_intervals(), prov=prov(page_no))
    return document


def _intervals() -> TableData:
    rows = (("Task", "Interval"), ("Water filter", "6 months"), ("Fins", "12 months"))
    cells = [
        TableCell(
            text=text,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
            column_header=r == 0,
        )
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    ]
    return TableData(table_cells=cells, num_rows=3, num_cols=2)


def build_nested() -> DoclingDocument:
    """A chapter with a sentence of its own and two subsections, then a
    chapter without subsections."""
    document = DoclingDocument(name="nested")
    document.add_page(page_no=1, size=Size(width=PAGE_WIDTH, height=PAGE_HEIGHT))
    document.add_text(label=DocItemLabel.TEXT, text="Read this before anything else.")
    document.add_heading(text="2 Maintenance", level=1)
    document.add_text(label=DocItemLabel.TEXT, text="Upkeep is yearly.")
    document.add_heading(text="2.1 Filters", level=2)
    document.add_text(label=DocItemLabel.TEXT, text="Replace the water filter.")
    document.add_heading(text="2.2 Fins", level=2)
    document.add_text(label=DocItemLabel.TEXT, text="Brush the fins.")
    document.add_heading(text="3 Warranty", level=1)
    document.add_text(label=DocItemLabel.TEXT, text="Five years.")
    return document


def index_of(document: DoclingDocument):
    from domain.parse_index import build_index

    return build_index(json.loads(document.model_dump_json()), DoclingTreeReader())


class FixedRanker:
    """Scores a passage by the first of the given words it holds: the order
    of a turn is the test's, not a model's."""

    def __init__(self, weights: dict[str, float], *, none_score: float | None = None) -> None:
        self._weights = weights
        self._none_score = none_score
        self.questions: list[str] = []

    def rank(self, question: str, passages: list[str]) -> Ranking:
        self.questions.append(question)
        scores = tuple(
            next((weight for word, weight in self._weights.items() if word in passage), 0.0)
            for passage in passages
        )
        return Ranking(scores=scores, none_score=self._none_score)


# Maintenance, then Warranty, then Installation; the rest in reading order.
BY_RELEVANCE = {"2 Maintenance": 9.0, "3 Warranty": 6.0, "1 Installation": 3.0}


class ScriptedChat:
    """A chat model that says what the test wrote, a few characters at a
    time, and keeps what it was asked.

    A reply is a text, an error to raise, or a function returning the pieces
    of a reply that a text cannot be (one that never ends, one that waits).
    """

    def __init__(
        self,
        *replies: str | Exception | Callable[[], AsyncIterator[str]],
        piece: int = 7,
    ) -> None:
        self._replies = list(replies)
        self._piece = piece
        self.prompts: list[list[ChatMessage]] = []
        self.contexts: list[int | None] = []
        # Streams opened, and those closed before the reply was read whole.
        self.opened = 0
        self.cut_short = 0

    @property
    def model_id(self) -> str:
        return "scripted"

    @property
    def remote_provider(self) -> str | None:
        return None

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        self.prompts.append(messages)
        self.contexts.append(context_tokens)
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        self.opened += 1
        read_whole = False
        try:
            if callable(reply):
                async for piece in reply():
                    yield piece
            else:
                for start in range(0, len(reply), self._piece):
                    yield reply[start : start + self._piece]
            read_whole = True
        finally:
            self.cut_short += not read_whole


class PrintedPages:
    """A text layer made from the document itself: each paragraph's
    characters laid along its box, as a PDF printed from it would have them."""

    def __init__(self, document: DoclingDocument) -> None:
        self._document = document
        self.pages_read: list[int] = []

    def read_glyphs(self, storage_path: str, *, page: int) -> list[Glyph]:
        self.pages_read.append(page)
        glyphs: list[Glyph] = []
        for item in self._document.texts:
            for prov in item.prov:
                if prov.page_no != page:
                    continue
                box = prov.bbox
                step = (box.r - box.l) / max(len(item.text), 1)
                for position, char in enumerate(item.text):
                    left = box.l + position * step
                    glyphs.append(
                        Glyph(
                            char,
                            (
                                left / PAGE_WIDTH,
                                box.t / PAGE_HEIGHT,
                                (left + step) / PAGE_WIDTH,
                                box.b / PAGE_HEIGHT,
                            ),
                        )
                    )
        return glyphs


class Wired:
    """A database seeded with one analysis, and the services over it."""

    def __init__(self, document: DoclingDocument, edits: AnalysisEditService) -> None:
        self.document = document
        self.edits = edits
        self.analyses = SqliteAnalysisRepository()
        self.threads = SqliteAskThreadRepository()
        self.loader = AskDocumentLoader(
            analysis_repo=self.analyses,
            document_repo=SqliteDocumentRepository(),
            results=edits,
            tree_reader=DoclingTreeReader(),
        )

    def service(
        self,
        *,
        ranker: Any = None,
        chat: Any = None,
        page_text: Any = None,
        config: AskConfig | None = None,
        no_ranker: bool = False,
        rank_executor: Any = None,
    ) -> AskService:
        return AskService(
            documents=self.loader,
            threads=self.threads,
            ranker=None if no_ranker else (ranker or FixedRanker(BY_RELEVANCE)),
            chat=chat,
            page_text=page_text,
            config=config,
            rank_executor=rank_executor,
        )

    async def id_of(self, text: str) -> str:
        snapshot = await self.edits.load_editor(DOC, ANALYSIS, scope=AccessScope.system_default())
        return next(e.id for e in snapshot.projection.elements if e.text == text)


async def seed(
    document: DoclingDocument | None = None,
    *,
    status: AnalysisStatus = AnalysisStatus.COMPLETED,
    with_docling: bool = True,
) -> Wired:
    """Create the schema and one document with one analysis of `document`."""
    await database.init_db()
    documents = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    state = SqliteDocumentAnalysisRepository()
    scope = AccessScope.system_default()
    document = document or build_manual()
    await documents.insert(
        Document(id=DOC, filename="manual.pdf", storage_path="/tmp/manual.pdf"),
        scope=scope,
    )
    pages, _ = extract_pages_detail(document)
    job = AnalysisJob(
        id=ANALYSIS,
        document_id=DOC,
        status=status,
        content_markdown="manual",
        content_html="<p>manual</p>",
        pages_json=json.dumps([asdict(page) for page in pages]),
        document_json=document.model_dump_json() if with_docling else None,
    )
    await analyses.insert(job, scope=scope)
    await analyses.update_status(job, scope=scope)
    if status == AnalysisStatus.COMPLETED:
        await set_selection(DOC, ANALYSIS)
    edits = AnalysisEditService(
        analysis_repo=analyses,
        document_repo=documents,
        analysis_state_repo=state,
        current_analysis=CurrentAnalysisResolver(state_repo=state, analysis_repo=analyses),
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )
    return Wired(document, edits)


async def collect(service: AskService, question: str, **options: Any) -> list:
    """The events of one turn."""
    options.setdefault("scope", AccessScope.system_default())
    turn = await service.prepare(ANALYSIS, question, **options)
    return [event async for event in service.run(turn)]


def names(events: list) -> list[str]:
    """The kinds of the events, in order, as the stream names them."""
    return [type(event).__name__.removesuffix("Event").lower() for event in events]


def only(events: list, kind: type):
    """The one event of a kind in a turn."""
    (event,) = [event for event in events if isinstance(event, kind)]
    return event
