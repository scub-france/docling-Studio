"""Link 3 of the proof of a citation (#490): how far the reading of its page
can be trusted, from what Studio knows of it."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from domain.analysis_editing import AnalysisEditError, EditCommand, StoredEditCommand
from domain.ask import AskCitation
from domain.confidence import (
    GOOD_FROM,
    BlockConfidence,
    PageConfidence,
    build_confidence,
    parse_confidence,
    serialize_confidence,
)
from domain.evidence import PassageProof
from domain.extraction import (
    MATCH_IOU,
    ExtractionProof,
    ExtractionSignals,
    judge_extraction,
    list_edited_refs,
)
from domain.page_review import PageReview

AT = datetime(2026, 12, 14, tzinfo=UTC)
BOX = (50.0, 100.0, 550.0, 130.0)
ON_PAGE = PassageProof("exact", "sha256:feed", on_page=True)
SCAN = PassageProof("selected", "sha256:feed", on_page=False)


def _citation(ref: str = "#/texts/5", label: str = "text", page: int | None = 2, bbox=BOX):
    return AskCitation(
        n=1,
        ref=ref,
        label=label,
        section_ref="#/texts/4",
        section_title="Maintenance",
        page=page,
        bbox=bbox,
        quote="Replace the filter.",
        verified=True,
    )


def _page(number: int = 2, **scores) -> dict[int, PageConfidence]:
    measured = {"parse": 0.95, "layout": 0.9, **scores}
    return {number: PageConfidence(page_number=number, **measured)}


def _review(page: int = 2, *, modified: bool = False) -> dict[int, PageReview]:
    return {page: PageReview("analysis-1", page, "hash", AT, modified_since=modified)}


def _judge(signals: ExtractionSignals, citation=None, passage=ON_PAGE) -> ExtractionProof:
    return judge_extraction(signals, citation or _citation(), passage)


# --- The status: the first rule that applies ----------------------------------------


def test_a_page_marked_verified_and_unchanged_is_checked():
    proof = _judge(ExtractionSignals(pages=_page(ocr=0.4), reviews=_review()))

    # Whatever Docling thought of it: a reader looked.
    assert proof.status == "checked"
    assert proof.reasons == ("ocr_low",)


def test_a_verified_page_modified_since_is_not_checked_any_more():
    proof = _judge(ExtractionSignals(pages=_page(), reviews=_review(modified=True)))

    assert proof.status == "sound"


def test_a_review_of_another_page_checks_nothing():
    assert _judge(ExtractionSignals(pages=_page(), reviews=_review(page=1))).status == "sound"


def test_an_element_a_saved_edit_changed_is_corrected():
    signals = ExtractionSignals(pages=_page(ocr=0.4), edited_refs=frozenset({"#/texts/5"}))

    assert _judge(signals).status == "corrected"
    assert _judge(signals, _citation(ref="#/texts/6")).status == "fragile"
    # A run of elements one end of which was corrected.
    assert _judge(signals, _citation(ref="#/texts/4..#/texts/5")).status == "corrected"


@pytest.mark.parametrize(
    ("scores", "reasons"),
    [
        ({"ocr": 0.79}, ("ocr_low",)),
        ({"parse": 0.5}, ("parse_low",)),
        ({"layout": 0.1}, ("layout_low",)),
        ({"ocr": 0.3, "parse": 0.3, "layout": 0.3}, ("ocr_low", "parse_low", "layout_low")),
    ],
)
def test_a_page_score_under_docling_s_good_is_fragile_and_says_which(scores, reasons):
    proof = _judge(ExtractionSignals(pages=_page(**scores)))

    assert (proof.status, proof.reasons) == ("fragile", reasons)


def test_the_boundary_is_the_one_docling_calls_a_page_good_from():
    assert GOOD_FROM == 0.8
    assert _judge(ExtractionSignals(pages=_page(ocr=0.8))).status == "sound"
    assert _judge(ExtractionSignals(pages=_page(ocr=0.7999))).status == "fragile"


def test_an_analysis_without_scores_is_unmeasured():
    proof = _judge(ExtractionSignals())

    assert proof == ExtractionProof("unmeasured")


def test_a_page_docling_did_not_score_is_unmeasured_in_a_document_it_scored():
    signals = ExtractionSignals(pages=_page(number=1))

    assert _judge(signals).status == "unmeasured"
    assert _judge(signals, _citation(page=None)).status == "unmeasured"
    # Scores that are all absent measure nothing.
    empty = {2: PageConfidence(page_number=2)}
    assert _judge(ExtractionSignals(pages=empty)).status == "unmeasured"


def test_a_page_whose_scores_are_all_good_is_sound_and_says_them():
    proof = _judge(ExtractionSignals(pages=_page(ocr=0.93)))

    assert proof == ExtractionProof(
        "sound", ocr=True, scores={"ocr": 0.93, "parse": 0.95, "layout": 0.9}
    )
    # No OCR ran on a page that has no OCR score.
    assert _judge(ExtractionSignals(pages=_page())).ocr is False


# --- What is observed, whatever the status ------------------------------------------


def test_a_table_is_never_measured_and_that_alone_is_not_fragile():
    for label in ("table", "document_index"):
        proof = _judge(ExtractionSignals(pages=_page()), _citation(label=label))

        assert (proof.status, proof.reasons) == ("sound", ("table_not_measured",))


def test_words_that_are_not_in_the_text_layer_are_said_so():
    proof = _judge(ExtractionSignals(pages=_page()), passage=SCAN)

    assert (proof.status, proof.reasons) == ("sound", ("not_in_text_layer",))


# --- The score of the block ---------------------------------------------------------


def _with_block(box: list[float], score: float) -> ExtractionSignals:
    page = PageConfidence(2, parse=0.95, layout=0.9, blocks=[BlockConfidence(box, score)])
    return ExtractionSignals(pages={2: page})


def test_the_block_of_the_element_gives_its_score_and_a_low_one_is_fragile():
    proof = _judge(_with_block([50.0, 100.0, 550.0, 130.0], 0.52))

    assert (proof.status, proof.reasons, proof.block) == ("fragile", ("block_low",), 0.52)
    assert _judge(_with_block([50.0, 100.0, 550.0, 130.0], 0.91)).block == 0.91


def test_a_block_belongs_to_an_element_when_their_boxes_overlap_as_the_panel_draws_them():
    assert MATCH_IOU == 0.85
    nearly = _judge(_with_block([52.0, 101.0, 548.0, 131.0], 0.5))
    elsewhere = _judge(_with_block([50.0, 300.0, 550.0, 330.0], 0.5))
    half = _judge(_with_block([50.0, 100.0, 300.0, 130.0], 0.5))

    assert nearly.block == 0.5
    assert (elsewhere.block, elsewhere.status) == (None, "sound")
    assert half.block is None
    assert _judge(_with_block(list(BOX), 0.5), _citation(bbox=None)).block is None


# --- The elements a reader corrected ------------------------------------------------

BASE = "analysis-1"
MODEL = {
    "elements": [
        {"id": f"{BASE}:#/texts/5", "selfRef": "#/texts/4"},
        {"id": f"{BASE}:#/texts/7", "selfRef": "#/texts/6"},
        {"id": f"{BASE}:#/tables/0", "selfRef": "#/tables/0"},
        {"id": f"{BASE}:#/texts/9", "selfRef": "#/texts/8"},
        "noise",
    ]
}


def _saved(*commands: tuple[str, dict]) -> list[StoredEditCommand]:
    return [
        StoredEditCommand(f"c{n}", BASE, n, EditCommand(kind, payload), f"h{n}", AT)
        for n, (kind, payload) in enumerate(commands, start=1)
    ]


def test_the_edits_that_change_a_text_name_their_elements_as_the_edited_document_does():
    saved = _saved(
        ("deleteElement", {"elementId": f"{BASE}:#/texts/2"}),
        ("replaceText", {"elementId": f"{BASE}:#/texts/5", "text": "Corrected."}),
        ("editTable", {"elementId": f"{BASE}:#/tables/0", "operation": "setCell"}),
        ("mergeText", {"elementIds": [f"{BASE}:#/texts/7", f"{BASE}:#/texts/8"]}),
    )

    # The paragraph renumbered by the deletion is named by its ref of now;
    # the paragraph merged away is gone, the one it was merged into stays.
    assert list_edited_refs(saved, MODEL) == {"#/texts/4", "#/tables/0", "#/texts/6"}


def test_an_edit_that_moves_retitles_or_deletes_corrects_no_text():
    saved = _saved(
        ("moveElement", {"elementId": f"{BASE}:#/texts/5", "targetElementId": "x"}),
        ("setHeadingLevel", {"elementId": f"{BASE}:#/texts/7", "level": 2}),
        ("deleteElements", {"elementIds": [f"{BASE}:#/texts/9"]}),
    )

    assert list_edited_refs(saved, MODEL) == frozenset()


def test_an_edit_that_was_reverted_counts_for_nothing_until_it_is_applied_again():
    edit = ("replaceText", {"elementId": f"{BASE}:#/texts/5", "text": "Corrected."})
    off = ("setCommandActive", {"targetSequence": 1, "active": False})
    on = ("setCommandActive", {"targetSequence": 1, "active": True})

    assert list_edited_refs(_saved(edit, off), MODEL) == frozenset()
    assert list_edited_refs(_saved(edit, off, on), MODEL) == {"#/texts/4"}
    assert list_edited_refs([], MODEL) == frozenset()
    assert list_edited_refs(_saved(edit), {}) == frozenset()


def test_saved_edits_that_cannot_be_read_are_said_so():
    broken = _saved(("setCommandActive", {"targetSequence": 9, "active": False}))

    with pytest.raises(AnalysisEditError):
        list_edited_refs(broken, MODEL)


# --- The report as stored -----------------------------------------------------------


def test_a_stored_report_is_read_back_page_by_page():
    pages = [
        PageConfidence(
            1, parse=0.91, layout=0.88, ocr=0.62, blocks=[BlockConfidence([1, 2, 3, 4], 0.5)]
        ),
        PageConfidence(2, parse=0.97),
    ]

    read = parse_confidence(serialize_confidence(build_confidence(pages)))

    assert read == {1: pages[0], 2: pages[1]}
    assert parse_confidence({}) == {}
    assert parse_confidence({"pages": [{"page_number": "x"}, "noise", {"page_number": 3}]}) == {
        3: PageConfidence(3)
    }
