"""Chat (#487): the pipeline of one turn, over a real database, with the
lexical ranker and a clock that the test moves."""

from __future__ import annotations

import pytest

from domain.chat_events import (
    DocumentsSelected,
    SectionOpened,
    SectionsRanked,
    SourcesSummarised,
    TurnCompleted,
    TurnDurations,
)
from domain.chat_failures import TurnAbortedError
from domain.chat_view import SkippedDocument
from domain.perimeter import PerimeterDocument, PerimeterScope, PerimeterSnapshot
from persistence import database
from services.chat_documents import TurnPlan
from services.chat_ranking import RANKER_FAILED
from services.chat_turn_service import NOTHING_READABLE
from tests.chat_library import (
    BLANK,
    BLANK_ANALYSIS,
    FILTER_QUESTION,
    MANUAL,
    MANUAL_ANALYSIS,
    build_pipeline,
    seed_library,
)
from tests.chat_samples import T0

IN_MANUAL = PerimeterDocument(MANUAL, MANUAL_ANALYSIS, "manual.pdf", "manual.pdf", 2)
IN_BLANK = PerimeterDocument(BLANK, BLANK_ANALYSIS, "scan.pdf", "scan.pdf", 1)
GONE = PerimeterDocument("doc-gone", "analysis-gone", "gone.pdf", "gone.pdf", None)
LABELS = {MANUAL: "D1", BLANK: "D2", "doc-gone": "D3"}


@pytest.fixture
async def library(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "pipeline.db"))
    await seed_library()


def _plan(*documents: PerimeterDocument, question: str = FILTER_QUESTION) -> TurnPlan:
    scope = PerimeterScope(
        PerimeterSnapshot(kind="document", label=documents[0].filename, size=1), documents
    )
    return TurnPlan(question=question, scope=scope, labels=LABELS)


async def _run(pipeline, plan: TurnPlan) -> list:
    return [event async for event in pipeline.run(plan)]


async def _run_until_it_stops(pipeline, plan: TurnPlan) -> tuple[list, TurnAbortedError]:
    events = []
    with pytest.raises(TurnAbortedError) as stopped:
        async for event in pipeline.run(plan):
            events.append(event)
    return events, stopped.value


async def test_a_turn_over_one_document_sends_its_events_in_order(library):
    events = await _run(build_pipeline(), _plan(IN_MANUAL))

    assert [type(event) for event in events] == [
        DocumentsSelected,
        SectionsRanked,
        SectionOpened,
        SectionOpened,
        SectionOpened,
        SourcesSummarised,
        TurnCompleted,
    ]


async def test_the_one_document_of_the_perimeter_is_kept_without_being_ranked(library):
    selected, *_ = await _run(build_pipeline(), _plan(IN_MANUAL))

    (document,) = selected.documents
    assert (selected.confidence, selected.ranked, selected.not_shown, selected.skipped) == (
        "ok",
        0,
        0,
        (),
    )
    assert (document.label, document.document_id, document.analysis_id) == (
        "D1",
        MANUAL,
        MANUAL_ANALYSIS,
    )
    assert (document.kept, document.reason, document.rank, document.score) == (
        True,
        "perimeter",
        1,
        1.0,
    )
    assert (document.title, document.filename, document.page_count) == (
        "manual.pdf",
        "manual.pdf",
        2,
    )
    assert (document.section_count, document.applied_sequence) == (5, 0)


async def test_every_section_is_ranked_and_the_one_that_answers_comes_first(library):
    _, ranked, *_ = await _run(build_pipeline(), _plan(IN_MANUAL))

    assert (ranked.section_count, ranked.unreadable_sections) == (5, 0)
    assert [c.rank for c in ranked.candidates] == [1, 2, 3, 4, 5]
    best = ranked.candidates[0]
    assert (best.title, best.label, best.document_id, best.score) == (
        "2 Maintenance",
        "D1",
        MANUAL,
        1.0,
    )
    assert "water filter" in best.snippet
    # Its place among the sections of its document: the preamble is 0.
    assert best.position == 2


async def test_the_best_sections_are_opened_in_one_round_in_the_order_ranked(library):
    events = await _run(build_pipeline(), _plan(IN_MANUAL))
    ranked = events[1]

    reads = [event.read for event in events if isinstance(event, SectionOpened)]

    assert [read.order for read in reads] == [1, 2, 3]
    assert {read.round for read in reads} == {1}
    assert [read.ref for read in reads] == [c.ref for c in ranked.candidates[:3]]
    assert [read.position for read in reads] == [c.position for c in ranked.candidates[:3]]
    assert all(read.tokens > 0 and read.element_refs for read in reads)
    assert {(read.label, read.document_id, read.analysis_id) for read in reads} == {
        ("D1", MANUAL, MANUAL_ANALYSIS)
    }


async def test_a_turn_reads_no_more_sections_than_its_round_allows(library):
    events = await _run(build_pipeline(sections_per_round=1), _plan(IN_MANUAL))

    assert [e.read.title for e in events if isinstance(e, SectionOpened)] == ["2 Maintenance"]


async def test_a_turn_says_what_it_read_then_completes(library):
    *_, summarised, completed = await _run(build_pipeline(), _plan(IN_MANUAL))

    totals, (manual,) = summarised.sources.totals, summarised.sources.by_document
    assert (totals.sections_read, totals.sections_total) == (3, 5)
    assert 0 < totals.tokens_read <= totals.tokens_total
    assert (manual.label, manual.sections_read, manual.percent) == ("D1", 3, totals.percent)
    assert (completed.found, completed.summary.documents_read) == (True, 1)
    assert (completed.summary.sections_read, completed.summary.sections_total) == (3, 5)


async def test_the_durations_and_the_end_are_read_on_the_clock_given(library):
    *_, completed = await _run(build_pipeline(), _plan(IN_MANUAL))

    # The clock of the tests moves 250 ms each time it is read, and a turn
    # reads it at each of its steps: when it starts, once its documents are
    # selected, once their sections are ranked, at each of the three sections
    # it opens, and at its end.
    assert completed.durations == TurnDurations(
        selection=250, ranking=250, reading=1000, answering=0, proving=0, total=1500
    )
    assert (completed.finished_at - T0).total_seconds() == 1.5


@pytest.mark.parametrize(
    ("document", "reason"),
    [(IN_BLANK, "unreadable"), (GONE, "load_failed")],
    ids=["nothing to read in it", "its analysis is gone"],
)
async def test_a_document_that_cannot_be_read_is_said_and_the_turn_stops(
    library, document: PerimeterDocument, reason: str
):
    events, stopped = await _run_until_it_stops(build_pipeline(), _plan(document))

    (selected,) = events
    assert selected.documents == ()
    assert selected.skipped == (SkippedDocument(document.document_id, document.title, reason),)
    assert (stopped.failure.code, stopped.failure.message, stopped.failure.retryable) == (
        "nothing_readable",
        NOTHING_READABLE,
        False,
    )


async def test_a_turn_goes_on_with_the_documents_that_could_be_read(library):
    events = await _run(build_pipeline(), _plan(IN_BLANK, IN_MANUAL))

    selected = events[0]
    assert [d.label for d in selected.documents] == ["D1"]
    assert [s.document_id for s in selected.skipped] == [BLANK]
    assert isinstance(events[-1], TurnCompleted)


async def test_a_ranker_that_fails_stops_the_turn_with_a_reason_the_reader_can_act_on(library):
    class Broken:
        def rank(self, question, passages):
            raise RuntimeError("model file missing at /srv/models")

    events, stopped = await _run_until_it_stops(build_pipeline(ranker=Broken()), _plan(IN_MANUAL))

    assert [type(event) for event in events] == [DocumentsSelected]
    assert (stopped.failure.code, stopped.failure.message, stopped.failure.retryable) == (
        "ranker_failed",
        RANKER_FAILED,
        True,
    )


async def test_a_question_sharing_no_word_with_the_document_still_reads_and_says_so(library):
    events = await _run(build_pipeline(), _plan(IN_MANUAL, question="zzzz qqqq"))

    ranked, completed = events[1], events[-1]
    assert {candidate.score for candidate in ranked.candidates} == {0.0}
    assert completed.found is True


def test_chat_goes_as_far_as_finding_and_is_off_without_a_ranker():
    assert build_pipeline().level == "find"
    assert build_pipeline(ranker=None).level == "off"
