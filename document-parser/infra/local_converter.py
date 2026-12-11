"""Local Docling converter — runs Docling as a Python library in-process.

This adapter implements the DocumentConverter port using the Docling library
directly. It wraps the blocking DocumentConverter in asyncio.to_thread for
non-blocking execution.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import replace
from typing import TYPE_CHECKING

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    TableFormerMode,
    TableStructureOptions,
)
from docling.document_converter import DocumentConverter as DoclingConverter
from docling.document_converter import PdfFormatOption
from docling_core.types.doc import DoclingDocument

from domain.confidence import (
    CRITERIA,
    BlockConfidence,
    build_confidence,
    clean_score,
    merge_confidence,
    page_from_docling_scores,
    report_page_offset,
    shift_pages,
)
from domain.services import merge_results
from domain.value_objects import (
    DEFAULT_PAGE_HEIGHT,
    DEFAULT_PAGE_WIDTH,
    ConversionOptions,
    ConversionResult,
    PageDetail,
)
from infra.bbox import EMPTY_BBOX, to_topleft_list
from infra.docling_pages import extract_pages_detail
from infra.settings import settings

if TYPE_CHECKING:
    from docling.datamodel.document import ConversionResult as DoclingConversionResult

    from domain.confidence import DocumentConfidence

logger = logging.getLogger(__name__)

# Thread lock — DoclingConverter is not thread-safe.
# Uses a timeout to prevent a frozen conversion from blocking all others.
_converter_lock = threading.Lock()

# Default converter (lazy-init on first request)
_default_converter: DoclingConverter | None = None


# ---------------------------------------------------------------------------
# Pipeline factory
# ---------------------------------------------------------------------------


def _build_docling_converter(options: ConversionOptions) -> DoclingConverter:
    table_options = TableStructureOptions(
        do_cell_matching=True,
        mode=TableFormerMode.ACCURATE if options.table_mode == "accurate" else TableFormerMode.FAST,
    )

    pipeline_options = PdfPipelineOptions(
        do_ocr=options.do_ocr,
        do_table_structure=options.do_table_structure,
        table_structure_options=table_options,
        do_code_enrichment=options.do_code_enrichment,
        do_formula_enrichment=options.do_formula_enrichment,
        do_picture_classification=options.do_picture_classification,
        do_picture_description=options.do_picture_description,
        generate_page_images=options.generate_page_images,
        generate_picture_images=options.generate_picture_images,
        images_scale=options.images_scale,
        document_timeout=settings.document_timeout,
    )

    return DoclingConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
        }
    )


def _ensure_default_converter() -> DoclingConverter:
    global _default_converter
    if _default_converter is None:
        try:
            _default_converter = _build_docling_converter(ConversionOptions())
        except Exception:
            raise
    return _default_converter


def _select_converter(options: ConversionOptions) -> DoclingConverter:
    if options.is_default():
        return _ensure_default_converter()
    return _build_docling_converter(options)


# ---------------------------------------------------------------------------
# Synchronous conversion (called via asyncio.to_thread)
# ---------------------------------------------------------------------------


def _convert_sync(
    file_path: str,
    options: ConversionOptions,
    *,
    page_range: tuple[int, int] | None = None,
) -> ConversionResult:
    acquired = _converter_lock.acquire(timeout=settings.lock_timeout)
    if not acquired:
        raise TimeoutError(
            f"Could not acquire converter lock within {settings.lock_timeout}s — "
            "a previous conversion may be frozen"
        )
    try:
        conv = _select_converter(options)
        kwargs: dict = {}
        if settings.max_page_count > 0:
            kwargs["max_num_pages"] = settings.max_page_count
        if settings.max_file_size > 0:
            kwargs["max_file_size"] = settings.max_file_size
        if page_range is not None:
            kwargs["page_range"] = page_range
        result = conv.convert(file_path, **kwargs)
    finally:
        _converter_lock.release()

    return replace(_to_conversion_result(result.document), confidence=_read_confidence(result))


def _read_confidence(result: DoclingConversionResult) -> DocumentConfidence | None:
    """Docling's confidence report of a conversion, with the layout score of
    each block. Only the PDF pipeline fills it; reading it must never fail a
    conversion that succeeded, so anything unexpected leaves the analysis
    without scores."""
    try:
        report = getattr(result, "confidence", None)
        page_scores = dict(getattr(report, "pages", None) or {})
        if not page_scores:
            return None
        document_pages = [int(key) for key in result.document.pages]
        # One offset for both: the page scores cover every page, the blocks
        # skip the pages without any, so they cannot tell where the report starts.
        offset = report_page_offset(page_scores, document_pages)
        page_scores = shift_pages(page_scores, offset)
        blocks = shift_pages(_read_blocks(result), offset)
        return build_confidence(
            [
                page_from_docling_scores(
                    page_no,
                    {f"{name}_score": getattr(scores, f"{name}_score", None) for name in CRITERIA},
                    blocks.get(page_no),
                )
                for page_no, scores in page_scores.items()
            ]
        )
    except Exception:
        logger.warning("Could not read Docling's confidence scores, keeping none", exc_info=True)
        return None


def _read_blocks(result: DoclingConversionResult) -> dict[int, list[BlockConfidence]]:
    """Layout score of every block the layout model kept, per page."""
    blocks: dict[int, list[BlockConfidence]] = {}
    for page in getattr(result, "pages", None) or []:
        layout = getattr(getattr(page, "predictions", None), "layout", None)
        size = getattr(page, "size", None)
        if layout is None or size is None:
            continue
        kept: list[BlockConfidence] = []
        for cluster in layout.clusters:
            score = clean_score(getattr(cluster, "confidence", None))
            bbox = to_topleft_list(cluster.bbox, size.height)
            if score is not None and bbox != EMPTY_BBOX:
                kept.append(BlockConfidence(bbox=bbox, score=score))
        if kept:
            blocks[page.page_no] = kept
    return blocks


def _to_conversion_result(doc: DoclingDocument) -> ConversionResult:
    """Everything the app stores about a conversion, derived from its document."""
    page_count = len(doc.pages)
    pages_detail, skipped = extract_pages_detail(doc)

    if not pages_detail and page_count > 0:
        pages_detail = [
            PageDetail(
                page_number=i + 1,
                width=doc.pages[i + 1].size.width if (i + 1) in doc.pages else DEFAULT_PAGE_WIDTH,
                height=doc.pages[i + 1].size.height
                if (i + 1) in doc.pages
                else DEFAULT_PAGE_HEIGHT,
            )
            for i in range(page_count)
        ]

    if skipped > 0:
        logger.info("Parsed: %d pages, %d items skipped", page_count, skipped)

    return ConversionResult(
        page_count=page_count or len(pages_detail) or 1,
        content_markdown=doc.export_to_markdown(),
        content_html=doc.export_to_html(),
        pages=pages_detail,
        skipped_items=skipped,
        document_json=json.dumps(doc.export_to_dict()),
    )


def _merge_batches_sync(results: list[ConversionResult]) -> ConversionResult:
    """Merge page batches into the result a single pass would have produced.

    The batch documents are concatenated, then everything is derived from the
    merged document again, page details included: concatenation renumbers the
    refs of the second batch onwards (`#/texts/0` becomes `#/texts/<n>`), so
    page details kept per batch would point at the wrong items of the tree.
    When a batch has no document, or the concatenation fails, the merge falls
    back to `merge_results`, which keeps no document.
    """
    confidence = merge_confidence([r.confidence for r in results])
    document_jsons = [r.document_json for r in results]
    if not all(document_jsons):
        if results:
            logger.warning("A batch has no Docling document, the merged analysis keeps none")
        return merge_results(results)
    try:
        documents = [DoclingDocument.model_validate_json(j) for j in document_jsons if j]
        merged = _to_conversion_result(DoclingDocument.concatenate(documents))
        return replace(merged, confidence=confidence)
    except Exception:
        # Any failure of the third-party merge must not fail an analysis
        # whose batches all converted: keep the merge without a document.
        logger.warning("Could not merge the batch documents, keeping none", exc_info=True)
        return merge_results(results)


# ---------------------------------------------------------------------------
# Public adapter class
# ---------------------------------------------------------------------------


class LocalConverter:
    """Adapter that runs Docling locally as a Python library.

    Implements `PageBatchMerger`: in-process, the orchestrator may slice a
    long document into page batches and have them merged here
    (cf. `AnalysisService._run_batched_conversion`)."""

    async def convert(
        self,
        file_path: str,
        options: ConversionOptions,
        *,
        page_range: tuple[int, int] | None = None,
    ) -> ConversionResult:
        return await asyncio.to_thread(_convert_sync, file_path, options, page_range=page_range)

    async def merge_batches(self, results: list[ConversionResult]) -> ConversionResult:
        return await asyncio.to_thread(_merge_batches_sync, results)
