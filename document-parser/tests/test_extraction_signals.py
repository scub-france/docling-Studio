"""What Studio knows of the reading of an analysis (#490), read from where
it is kept, on a real database."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from domain.analysis_editing import CommandActivation, EditCommand
from domain.extraction import ExtractionSignals
from domain.page_review import PageReview
from persistence import database
from persistence.analysis_edit_repo import SqliteAnalysisEditRepository
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.database import get_connection
from persistence.page_review_repo import SqlitePageReviewRepository
from services.extraction_signals import ExtractionSignalsService
from tests.chat_library import MANUAL, MANUAL_ANALYSIS, build_edits, seed_library

REPORT = {
    "pages": [
        {"page_number": 1, "parse": 0.95, "layout": 0.9, "ocr": 0.62, "table": None, "blocks": []},
        {"page_number": 2, "parse": 0.97, "layout": None, "ocr": None, "table": None},
    ]
}


@pytest.fixture
async def signals(tmp_path, monkeypatch) -> ExtractionSignalsService:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "signals.db"))
    await seed_library()
    return ExtractionSignalsService(
        analyses=SqliteAnalysisRepository(),
        reviews=SqlitePageReviewRepository(),
        edits=SqliteAnalysisEditRepository(),
    )


async def _store_report(report: str | None) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE analysis_jobs SET confidence_json = ? WHERE id = ?", (report, MANUAL_ANALYSIS)
        )
        await db.commit()


async def _correct(sequence: int, text: str) -> None:
    edit = EditCommand("replaceText", {"elementId": f"{MANUAL_ANALYSIS}:#/texts/5", "text": text})
    await build_edits().save(MANUAL, [edit], sequence)


async def test_an_analysis_nothing_is_known_of_has_no_signal(signals):
    assert await signals.read_signals(MANUAL_ANALYSIS, 0) == ExtractionSignals()
    assert await signals.read_signals("no-such-analysis", 0) == ExtractionSignals()


async def test_the_scores_of_docling_are_read_page_by_page(signals):
    await _store_report(json.dumps(REPORT))

    read = await signals.read_signals(MANUAL_ANALYSIS, 0)

    assert (read.pages[1].ocr, read.pages[1].parse, read.pages[2].ocr) == (0.62, 0.95, None)
    assert await SqliteAnalysisRepository().find_confidence_json("no-such-analysis") is None


@pytest.mark.parametrize("stored", ["not json", "[1, 2]", ""])
async def test_a_report_that_cannot_be_read_measures_nothing(signals, stored: str):
    await _store_report(stored)

    assert (await signals.read_signals(MANUAL_ANALYSIS, 0)).pages == {}


async def test_the_pages_a_reader_verified_are_read_with_whether_they_changed_since(signals):
    reviews = SqlitePageReviewRepository()
    at = datetime(2026, 12, 14, tzinfo=UTC)
    await reviews.save(PageReview(MANUAL_ANALYSIS, 1, "one", at))
    await reviews.save(PageReview(MANUAL_ANALYSIS, 2, "two", at))
    await reviews.set_modified_since(MANUAL_ANALYSIS, {2: True})

    read = await signals.read_signals(MANUAL_ANALYSIS, 0)

    assert {page: review.modified_since for page, review in read.reviews.items()} == {
        1: False,
        2: True,
    }


async def test_the_elements_corrected_are_known_for_the_sequence_a_turn_read(signals):
    await _correct(0, "Replace the water filter every three months.")

    assert (await signals.read_signals(MANUAL_ANALYSIS, 1)).edited_refs == {"#/texts/5"}
    # Before any edit there is none; and for a sequence the working copy is
    # not at, which element each edit names is not known: none is given.
    assert (await signals.read_signals(MANUAL_ANALYSIS, 0)).edited_refs == frozenset()
    await _correct(1, "Replace the water filter every four months.")
    assert (await signals.read_signals(MANUAL_ANALYSIS, 1)).edited_refs == frozenset()
    assert (await signals.read_signals(MANUAL_ANALYSIS, 2)).edited_refs == {"#/texts/5"}


async def test_a_correction_that_was_reverted_is_one_no_more(signals):
    await _correct(0, "Replace the water filter every three months.")
    await build_edits().set_command_active(MANUAL, CommandActivation(1, active=False), 1)

    assert (await signals.read_signals(MANUAL_ANALYSIS, 2)).edited_refs == frozenset()


async def test_a_working_copy_that_cannot_be_read_gives_no_corrected_element(signals):
    await _correct(0, "Replace the water filter every three months.")
    async with get_connection() as db:
        await db.execute("UPDATE edited_analysis_cache SET editor_model_json = 'not json'")
        await db.commit()

    assert (await signals.read_signals(MANUAL_ANALYSIS, 1)).edited_refs == frozenset()
