"""Docling's confidence scores as the local engine hands them over.

Apart from `test_confidence.py` because the local converter imports the
`docling` library, which the light test job does not install.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("docling", reason="docling library not installed")

from docling_core.types.doc.base import BoundingBox, CoordOrigin

from domain.confidence import BlockConfidence, DocumentConfidence, PageConfidence
from domain.value_objects import ConversionResult
from infra import local_converter as lc_mod

NAN = float("nan")


def _cluster(score, left=10.0, top=20.0, right=110.0, bottom=60.0):
    return SimpleNamespace(
        confidence=score,
        bbox=BoundingBox(l=left, t=top, r=right, b=bottom, coord_origin=CoordOrigin.TOPLEFT),
    )


def _docling_result(page_scores: dict, pages: list, document_pages=(1, 2)):
    return SimpleNamespace(
        confidence=SimpleNamespace(pages=page_scores),
        pages=pages,
        document=SimpleNamespace(pages={n: object() for n in document_pages}),
    )


def _scores(**kwargs):
    base = {"parse_score": NAN, "layout_score": NAN, "ocr_score": NAN, "table_score": NAN}
    return SimpleNamespace(**{**base, **kwargs})


def _page(page_no, clusters, height=800.0):
    return SimpleNamespace(
        page_no=page_no,
        size=SimpleNamespace(width=600.0, height=height),
        predictions=SimpleNamespace(layout=SimpleNamespace(clusters=clusters)),
    )


class TestLocalEngine:
    def test_page_scores_and_block_scores_are_read(self):
        result = _docling_result(
            {1: _scores(parse_score=1.0, layout_score=0.7), 2: _scores(layout_score=0.9)},
            [_page(1, [_cluster(0.52), _cluster(NAN)]), _page(2, [])],
        )
        confidence = lc_mod._read_confidence(result)
        first, second = confidence.pages
        assert (first.parse, first.layout, first.ocr, first.table) == (1.0, 0.7, None, None)
        assert first.blocks == [BlockConfidence(bbox=[10.0, 20.0, 110.0, 60.0], score=0.52)]
        assert second.blocks == []

    def test_bottom_left_boxes_are_flipped_to_the_page_frame(self):
        cluster = SimpleNamespace(
            confidence=0.8,
            bbox=BoundingBox(l=10, t=780, r=110, b=740, coord_origin=CoordOrigin.BOTTOMLEFT),
        )
        result = _docling_result({1: _scores(layout_score=0.8)}, [_page(1, [cluster])], (1,))
        assert lc_mod._read_confidence(result).pages[0].blocks[0].bbox == [10, 20, 110, 60]

    def test_a_report_numbered_from_zero_lands_on_the_document_pages(self):
        result = _docling_result(
            {0: _scores(layout_score=0.7), 1: _scores(layout_score=0.9)},
            [_page(0, [_cluster(0.6)]), _page(1, [])],
        )
        confidence = lc_mod._read_confidence(result)
        assert [p.page_number for p in confidence.pages] == [1, 2]
        assert len(confidence.pages[0].blocks) == 1

    def test_blocks_follow_the_page_scores_when_the_first_page_has_none(self):
        # A blank first page has scores and no block: the blocks alone would
        # look numbered like the document and stay one page behind.
        result = _docling_result(
            {0: _scores(parse_score=1.0), 1: _scores(layout_score=0.9)},
            [_page(0, []), _page(1, [_cluster(0.6)])],
        )
        first, second = lc_mod._read_confidence(result).pages
        assert first.blocks == []
        assert [block.score for block in second.blocks] == [0.6]

    def test_no_report_means_no_scores(self):
        assert lc_mod._read_confidence(_docling_result({}, [])) is None
        assert lc_mod._read_confidence(SimpleNamespace()) is None

    def test_a_broken_report_never_fails_the_conversion(self):
        broken = SimpleNamespace(confidence=SimpleNamespace(pages={1: _scores()}), document=None)
        assert lc_mod._read_confidence(broken) is None

    def test_merged_batches_keep_their_scores(self, monkeypatch):
        def batch(page_no: int) -> ConversionResult:
            return ConversionResult(
                page_count=1,
                content_markdown="",
                content_html="",
                pages=[],
                document_json=None,
                confidence=DocumentConfidence(
                    pages=[PageConfidence(page_number=page_no, layout=0.5)]
                ),
            )

        merged = lc_mod._merge_batches_sync([batch(2), batch(1)])
        assert [p.page_number for p in merged.confidence.pages] == [1, 2]
