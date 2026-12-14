"""Document cards (#486): the service wired as at boot, on a real editor and
a real database."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import asdict, dataclass, replace
from unittest.mock import MagicMock

import pytest
from docling_core.types.doc import DocItemLabel, DoclingDocument, Size

from bootstrap.chat_wiring import DocumentCardParts, wire_document_cards
from domain.analysis_editing import EditCommand
from domain.document_card import CARD_BUILDER_VERSION, PASSAGE_MAX_CHARS, DocumentCard
from domain.models import AnalysisJob, AnalysisStatus, Document
from infra.docling_analysis_engine import DoclingAnalysisEngine
from infra.docling_importer import DoclingDocumentImporter
from infra.docling_pages import extract_pages_detail
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_card_repo import SqliteDocumentCardRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.page_review_repo import SqlitePageReviewRepository
from services.analysis_edit_service import AnalysisEditService
from services.analysis_service import AnalysisService
from services.current_analysis import CurrentAnalysisResolver
from services.document_card_service import BACKFILL_CONCURRENCY, DocumentCardService
from services.page_review_service import PageReviewService
from tests.analysis_state_helpers import set_selection
from tests.ask_helpers import build_manual

DOC = "doc-1"


@dataclass
class Wired:
    """The services of an analysis as the builder wires them, cards included."""

    analyses: AnalysisService
    edits: AnalysisEditService
    reviews: PageReviewService
    cards: DocumentCardService
    card_repo: SqliteDocumentCardRepository

    async def complete(self, document: DoclingDocument, doc_id: str = DOC) -> str:
        """Run the completion path on a new document; the id of its analysis."""
        await _insert_document(doc_id)
        job = await self.analyses.import_docling_document(doc_id, document.export_to_dict())
        return job.id

    async def card_of(self, analysis_id: str) -> DocumentCard | None:
        return next(iter(await self.card_repo.list_for_analyses([analysis_id])), None)

    async def id_of(self, analysis_id: str, text: str, doc_id: str = DOC) -> str:
        snapshot = await self.edits.load_editor(doc_id, analysis_id)
        return next(e.id for e in snapshot.projection.elements if e.text == text)


@pytest.fixture
async def wired(tmp_path, monkeypatch) -> Wired:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "cards.db"))
    await database.init_db()
    documents, analyses = SqliteDocumentRepository(), SqliteAnalysisRepository()
    state = SqliteDocumentAnalysisRepository()
    current = CurrentAnalysisResolver(state_repo=state, analysis_repo=analyses)
    analysis_service = AnalysisService(
        MagicMock(), analyses, documents, docling_importer=DoclingDocumentImporter()
    )
    edits = AnalysisEditService(
        analysis_repo=analyses,
        document_repo=documents,
        analysis_state_repo=state,
        current_analysis=current,
        edit_repo=SqliteAnalysisEditRepository(),
        engine=DoclingAnalysisEngine(),
    )
    reviews = PageReviewService(
        analysis_repo=analyses, review_repo=SqlitePageReviewRepository(), results=edits
    )
    edits.add_result_listener(reviews)
    cards = wire_document_cards(
        DocumentCardParts(
            document_repo=documents,
            analysis_repo=analyses,
            current_analysis=current,
            analysis_service=analysis_service,
            analysis_edit_service=edits,
        )
    )
    return Wired(analysis_service, edits, reviews, cards, SqliteDocumentCardRepository())


async def _insert_document(doc_id: str) -> None:
    await SqliteDocumentRepository().insert(
        Document(id=doc_id, filename=f"{doc_id}.pdf", storage_path=f"/tmp/{doc_id}.pdf")
    )


async def _insert_old_analysis(
    doc_id: str, analysis_id: str, *, document_json: str | None = None, select: bool = True
) -> None:
    """A completed analysis as 0.7.5 left it: stored, selected, no card."""
    document = build_manual()
    pages, _ = extract_pages_detail(document)
    job = AnalysisJob(
        id=analysis_id,
        document_id=doc_id,
        status=AnalysisStatus.COMPLETED,
        content_markdown="manual",
        content_html="<p>manual</p>",
        pages_json=json.dumps([asdict(page) for page in pages]),
        document_json=document_json or document.model_dump_json(),
    )
    analyses = SqliteAnalysisRepository()
    await analyses.insert(job)
    await analyses.update_status(job)
    if select:
        await set_selection(doc_id, analysis_id)


async def _seed_old_library(count: int) -> list[str]:
    """`count` documents analysed before cards existed; their analysis ids."""
    for number in range(count):
        await _insert_document(f"doc-{number}")
        await _insert_old_analysis(f"doc-{number}", f"old-{number}")
    return [f"old-{number}" for number in range(count)]


def _rows() -> list[tuple]:
    with sqlite3.connect(database.DB_PATH) as db:
        return db.execute("SELECT * FROM document_cards ORDER BY analysis_id").fetchall()


def _long_document() -> DoclingDocument:
    document = DoclingDocument(name="long")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    for number in range(80):
        document.add_heading(text=f"Chapter {number} of the handbook", level=1)
        document.add_text(label=DocItemLabel.TEXT, text=f"Paragraph {number}. " * 40)
    return document


# --- On completion ------------------------------------------------------------


async def test_a_completed_analysis_has_a_card(wired: Wired):
    analysis_id = await wired.complete(build_manual(sections=2))

    card = await wired.card_of(analysis_id)

    assert card is not None
    assert (card.document_id, card.applied_sequence) == (DOC, 0)
    assert card.builder_version == CARD_BUILDER_VERSION
    assert card.title == "Heat pump manual"
    assert card.passage.startswith(
        "Heat pump manual (doc-1.pdf): 1 Installation; 2 Maintenance. This manual covers"
    )
    assert (card.page_count, card.section_count) == (2, 3)


async def test_the_passage_of_a_completed_analysis_holds_at_most_800_characters(wired: Wired):
    analysis_id = await wired.complete(_long_document())

    card = await wired.card_of(analysis_id)

    assert PASSAGE_MAX_CHARS == 800
    assert 700 < len(card.passage) <= 800


async def test_a_card_that_cannot_be_built_does_not_fail_the_analysis(wired: Wired, monkeypatch):
    async def fail(card: DocumentCard) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(SqliteDocumentCardRepository, "upsert", staticmethod(fail))
    await _insert_document(DOC)

    job = await wired.analyses.import_docling_document(DOC, build_manual().export_to_dict())

    assert job.status is AnalysisStatus.COMPLETED
    assert _rows() == []


async def test_deleting_an_analysis_deletes_its_card(wired: Wired):
    analysis_id = await wired.complete(build_manual())
    assert len(_rows()) == 1

    await wired.analyses.delete(analysis_id)

    assert _rows() == []


# --- On a saved edit ----------------------------------------------------------


async def test_a_saved_edit_that_changes_a_heading_changes_the_card(wired: Wired):
    analysis_id = await wired.complete(build_manual(sections=2))
    before = await wired.card_of(analysis_id)
    heading = await wired.id_of(analysis_id, "2 Maintenance")

    await wired.edits.save(
        DOC, [EditCommand("replaceText", {"elementId": heading, "text": "2 Upkeep"})], 0
    )
    await wired.cards.settle()
    after = await wired.card_of(analysis_id)

    assert "2 Maintenance" in before.passage
    assert after.passage == before.passage.replace("2 Maintenance", "2 Upkeep")
    assert (before.applied_sequence, after.applied_sequence) == (0, 1)
    assert len(_rows()) == 1


async def test_a_verified_page_still_turns_modified_since_after_a_saved_edit(wired: Wired):
    """The cards are one more listener of the editor: the page reviews keep
    hearing of saved edits, and so do the cards."""
    analysis_id = await wired.complete(build_manual(sections=2))
    await wired.reviews.verify(analysis_id, 1)
    await wired.reviews.verify(analysis_id, 2)
    assert await wired.reviews.count_verified([analysis_id]) == {analysis_id: 2}
    heading = await wired.id_of(analysis_id, "1 Installation")

    await wired.edits.save(
        DOC, [EditCommand("replaceText", {"elementId": heading, "text": "1 Setting up"})], 0
    )

    # Read from the stored flags, as the listings do: no read brought them up to date.
    assert await wired.reviews.count_verified([analysis_id]) == {analysis_id: 1}
    state = await wired.reviews.read(analysis_id)
    assert {r.page_number: r.modified_since for r in state.reviews} == {1: True, 2: False}
    await wired.cards.settle()
    assert "1 Setting up" in (await wired.card_of(analysis_id)).passage


async def test_saving_an_edit_does_not_wait_for_the_card(wired: Wired, monkeypatch):
    """The card is built after the save returns; edits saved while it is
    built make one more build, of the last state."""
    analysis_id = await wired.complete(build_manual(sections=2))
    gate, builds, build = asyncio.Event(), [], wired.cards.build

    async def held(analysis_id: str) -> DocumentCard | None:
        builds.append(analysis_id)
        await gate.wait()
        return await build(analysis_id)

    monkeypatch.setattr(wired.cards, "build", held)
    heading = await wired.id_of(analysis_id, "2 Maintenance")

    for sequence, text in enumerate(("2 Upkeep", "2 Care", "2 Service")):
        edit = EditCommand("replaceText", {"elementId": heading, "text": text})
        await asyncio.wait_for(wired.edits.save(DOC, [edit], sequence), 10)
    assert "2 Maintenance" in (await wired.card_of(analysis_id)).passage

    gate.set()
    await wired.cards.settle()

    assert builds == [analysis_id, analysis_id]
    card = await wired.card_of(analysis_id)
    assert ("2 Service" in card.passage, card.applied_sequence) == (True, 3)


async def test_a_card_that_cannot_be_built_starts_no_backfill_again(wired: Wired, monkeypatch):
    await _insert_document("doc-broken")
    await _insert_old_analysis("doc-broken", "broken", document_json='{"texts": 3}')
    assert await wired.cards.backfill() == 0
    started: list[str] = []
    monkeypatch.setattr(wired.cards, "start_backfill", lambda: started.append("started"))

    assert wired.cards.prepare(["broken"]) == 0
    assert wired.cards.prepare(["broken", "other"]) == 1
    assert started == ["started"]


# --- The backfill -------------------------------------------------------------


async def _until(condition, *, timeout: float = 10.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


async def test_older_analyses_get_their_card_in_the_background_two_at_a_time(
    wired: Wired, monkeypatch
):
    old = await _seed_old_library(5)
    running, peak, build = 0, 0, wired.cards.build

    async def counted(analysis_id: str) -> DocumentCard | None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        try:
            return await build(analysis_id)
        finally:
            running -= 1

    monkeypatch.setattr(wired.cards, "build", counted)

    wired.cards.start_backfill()

    # The call returned and nothing is built yet: whoever asked did not wait.
    assert _rows() == []
    await _until(lambda: len(_rows()) == 5)
    assert peak == BACKFILL_CONCURRENCY == 2
    assert [card.analysis_id for card in await wired.card_repo.list_for_analyses(old)] == old


async def test_wiring_the_cards_builds_none(wired: Wired):
    """Booting does not wait for the cards: wiring starts no build."""
    await _seed_old_library(2)
    await asyncio.sleep(0)

    assert _rows() == []


async def test_asking_for_the_backfill_while_it_runs_starts_no_second_one(
    wired: Wired, monkeypatch
):
    await _seed_old_library(3)
    builds: list[str] = []
    build = wired.cards.build

    async def recorded(analysis_id: str) -> DocumentCard | None:
        builds.append(analysis_id)
        return await build(analysis_id)

    monkeypatch.setattr(wired.cards, "build", recorded)

    wired.cards.start_backfill()
    wired.cards.start_backfill()
    await _until(lambda: len(_rows()) == 3)

    assert sorted(builds) == ["old-0", "old-1", "old-2"]


async def test_running_the_backfill_twice_writes_nothing_the_second_time(wired: Wired, monkeypatch):
    await _seed_old_library(3)
    assert await wired.cards.backfill() == 3
    first = _rows()
    upsert = MagicMock(side_effect=AssertionError("a second run must not write"))
    monkeypatch.setattr(SqliteDocumentCardRepository, "upsert", upsert)

    assert await wired.cards.backfill() == 0

    upsert.assert_not_called()
    # Same rows, `built_at` included.
    assert _rows() == first


async def test_the_backfill_leaves_the_cards_built_on_completion_alone(wired: Wired):
    await wired.complete(build_manual())
    first = _rows()

    assert await wired.cards.backfill() == 0
    assert _rows() == first


async def test_a_card_built_by_an_older_rule_is_built_again(wired: Wired):
    analysis_id = await wired.complete(build_manual())
    fresh = await wired.card_of(analysis_id)
    with sqlite3.connect(database.DB_PATH) as db:
        db.execute("UPDATE document_cards SET builder_version = 0, passage = 'old'")

    assert await wired.cards.backfill() == 1

    assert await wired.card_of(analysis_id) == fresh


async def test_the_backfill_builds_the_current_analysis_of_a_document_only(wired: Wired):
    await _insert_document(DOC)
    await _insert_old_analysis(DOC, "superseded", select=False)
    await _insert_old_analysis(DOC, "current")

    assert await wired.cards.backfill() == 1

    assert [row[0] for row in _rows()] == ["current"]


async def test_an_analysis_that_cannot_be_read_does_not_stop_the_backfill(wired: Wired):
    await _seed_old_library(2)
    await _insert_document("doc-broken")
    await _insert_old_analysis("doc-broken", "broken", document_json='{"texts": 3}')

    assert await wired.cards.backfill() == 2

    assert [row[0] for row in _rows()] == ["old-0", "old-1"]


async def test_no_card_for_an_analysis_that_did_not_complete(wired: Wired):
    await _insert_document(DOC)
    job = AnalysisJob(id="running", document_id=DOC, status=AnalysisStatus.RUNNING)
    await SqliteAnalysisRepository().insert(job)
    await SqliteAnalysisRepository().update_status(job)

    assert await wired.cards.build("running") is None
    assert await wired.cards.build("unknown") is None
    assert _rows() == []


# --- The repository -----------------------------------------------------------


async def test_a_card_built_at_an_earlier_sequence_does_not_replace_a_later_one(wired: Wired):
    analysis_id = await wired.complete(build_manual())
    card = await wired.card_of(analysis_id)
    later = replace(card, applied_sequence=2, passage="as edited")

    await wired.card_repo.upsert(later)
    await wired.card_repo.upsert(replace(card, applied_sequence=1, passage="late arrival"))

    assert await wired.card_of(analysis_id) == later


async def test_cards_are_listed_in_the_order_asked_and_missing_ones_are_named(wired: Wired):
    old = await _seed_old_library(3)
    await wired.cards.build("old-2")
    await wired.cards.build("old-0")

    listed = await wired.card_repo.list_for_analyses(["old-2", "old-1", "old-0"])

    assert [card.analysis_id for card in listed] == ["old-2", "old-0"]
    assert await wired.card_repo.list_missing(old, CARD_BUILDER_VERSION) == ["old-1"]
    assert await wired.card_repo.list_missing(old, CARD_BUILDER_VERSION + 1) == old
    assert await wired.card_repo.list_for_analyses([]) == []
    assert await wired.card_repo.list_missing([], CARD_BUILDER_VERSION) == []
