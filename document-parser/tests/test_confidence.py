"""Docling's confidence scores: the domain rules and what Docling Serve hands over.

What the local engine hands over is in `test_confidence_local.py`: it needs
the `docling` library.
"""

from __future__ import annotations

import json

import pytest

from domain.confidence import (
    BlockConfidence,
    DocumentConfidence,
    PageConfidence,
    build_confidence,
    clean_score,
    confidence_payload,
    grade_of,
    merge_confidence,
    page_from_docling_scores,
    shift_to_document_pages,
)
from domain.services import merge_results
from domain.value_objects import ConversionResult, PageDetail
from infra.serve_converter import _parse_response

NAN = float("nan")


class TestScores:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (0.42, 0.42),
            (None, None),
            (NAN, None),
            ("NaN", None),
            ("0.5", 0.5),
            (float("inf"), None),
            (1.3, 1.0),
            (-0.2, 0.0),
            (True, None),
            ("high", None),
        ],
    )
    def test_clean_score(self, raw, expected):
        assert clean_score(raw) == expected

    @pytest.mark.parametrize(
        ("score", "grade"),
        [
            (None, None),
            (0.0, "poor"),
            (0.49, "poor"),
            (0.5, "fair"),
            (0.79, "fair"),
            (0.8, "good"),
            (0.89, "good"),
            (0.9, "excellent"),
            (1.0, "excellent"),
        ],
    )
    def test_grade_uses_doclings_thresholds(self, score, grade):
        assert grade_of(score) == grade

    def test_page_mean_ignores_what_was_not_measured(self):
        page = PageConfidence(page_number=1, parse=1.0, layout=0.6)
        assert page.mean() == pytest.approx(0.8)

    def test_document_mean_is_the_mean_of_the_page_means(self):
        doc = DocumentConfidence(
            pages=[
                PageConfidence(page_number=1, parse=1.0, layout=0.6),
                PageConfidence(page_number=2, ocr=0.4),
            ]
        )
        assert doc.mean() == pytest.approx(0.6)
        assert doc.criterion("ocr") == pytest.approx(0.4)
        assert doc.criterion("table") is None

    def test_a_report_without_any_score_is_no_report(self):
        assert build_confidence([PageConfidence(page_number=1)]) is None
        assert build_confidence([]) is None

    def test_pages_without_score_are_dropped_and_the_rest_sorted(self):
        doc = build_confidence(
            [
                PageConfidence(page_number=3, layout=0.7),
                PageConfidence(page_number=2),
                PageConfidence(page_number=1, layout=0.9),
            ]
        )
        assert [p.page_number for p in doc.pages] == [1, 3]

    def test_batches_are_put_back_together(self):
        first = DocumentConfidence(pages=[PageConfidence(page_number=1, layout=0.9)])
        second = DocumentConfidence(pages=[PageConfidence(page_number=2, layout=0.5)])
        merged = merge_confidence([second, None, first])
        assert [p.page_number for p in merged.pages] == [1, 2]
        assert merge_confidence([None, None]) is None

    def test_a_report_numbered_from_zero_is_shifted(self):
        assert shift_to_document_pages({0: "a", 1: "b"}, [1, 2]) == {1: "a", 2: "b"}
        assert shift_to_document_pages({10: "a"}, [11, 12]) == {11: "a"}

    def test_a_report_numbered_like_the_document_is_left_alone(self):
        assert shift_to_document_pages({1: "a", 2: "b"}, [1, 2]) == {1: "a", 2: "b"}
        assert shift_to_document_pages({}, [1]) == {}
        assert shift_to_document_pages({1: "a"}, []) == {1: "a"}

    def test_payload_carries_means_grades_and_blocks(self):
        doc = DocumentConfidence(
            pages=[
                PageConfidence(
                    page_number=1,
                    parse=1.0,
                    layout=0.58,
                    ocr=0.71,
                    blocks=[BlockConfidence(bbox=[1.004, 2.0, 30.0, 40.0], score=0.52)],
                )
            ]
        )
        payload = confidence_payload(doc)
        assert payload["mean"] == pytest.approx(0.7633, abs=1e-4)
        assert payload["grade"] == "fair"
        assert payload["table"] is None
        page = payload["pages"][0]
        assert page["page_number"] == 1
        assert page["grade"] == "fair"
        assert page["blocks"] == [{"bbox": [1.0, 2.0, 30.0, 40.0], "score": 0.52}]
        # The payload is stored as JSON: it must not carry NaN.
        assert "NaN" not in json.dumps(payload)

    def test_the_domain_merge_keeps_the_scores(self):
        def batch(page_no: int, layout: float) -> ConversionResult:
            return ConversionResult(
                page_count=1,
                content_markdown="",
                content_html="",
                pages=[PageDetail(page_number=page_no, width=1, height=1)],
                confidence=DocumentConfidence(
                    pages=[PageConfidence(page_number=page_no, layout=layout)]
                ),
            )

        merged = merge_results([batch(1, 0.9), batch(2, 0.7)])
        assert merged.confidence.mean() == pytest.approx(0.8)


def _serve_response(confidence):
    data = {
        "document": {
            "md_content": "x",
            "html_content": "<p>x</p>",
            "json_content": {
                "pages": {
                    "1": {"size": {"width": 600, "height": 800}},
                    "2": {"size": {"width": 600, "height": 800}},
                },
                "texts": [],
                "tables": [],
                "pictures": [],
            },
        }
    }
    if confidence is not None:
        data["confidence"] = confidence
    return data


class TestDoclingServe:
    def test_page_scores_are_read_without_blocks(self):
        result = _parse_response(
            _serve_response(
                {
                    "mean_score": 0.1,
                    "pages": {
                        "1": {"parse_score": 1.0, "layout_score": 0.7, "ocr_score": None},
                        "2": {"layout_score": 0.9, "table_score": "NaN"},
                    },
                }
            )
        )
        first, second = result.confidence.pages
        assert (first.page_number, first.parse, first.layout, first.ocr) == (1, 1.0, 0.7, None)
        assert second.table is None
        assert first.blocks == []
        # The mean is worked out here, not taken from the server.
        assert result.confidence.mean() == pytest.approx((0.85 + 0.9) / 2)

    @pytest.mark.parametrize("confidence", [None, {}, {"pages": {}}, {"pages": None}, "n/a", []])
    def test_older_servers_and_empty_reports_give_no_scores(self, confidence):
        assert _parse_response(_serve_response(confidence)).confidence is None

    def test_odd_entries_are_skipped(self):
        result = _parse_response(
            _serve_response(
                {"pages": {"x": {"layout_score": 0.5}, "2": "oops", "1": {"layout_score": 0.6}}}
            )
        )
        assert [p.page_number for p in result.confidence.pages] == [1]

    def test_page_helper_reads_doclings_field_names(self):
        page = page_from_docling_scores(4, {"layout_score": 0.5, "other": 1})
        assert page == PageConfidence(page_number=4, layout=0.5)
