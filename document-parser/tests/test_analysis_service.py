"""Tests for AnalysisService — callbacks, concurrency, orchestration, and batching."""

from __future__ import annotations

import asyncio
import functools
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.authorization import AccessScope
from domain.models import AnalysisJob, AnalysisStatus, Document
from domain.services import extract_html_body, merge_results
from domain.value_objects import (
    AnalysisSetup,
    ConversionOptions,
    ConversionResult,
    EngineKind,
    PageDetail,
)
from infra.pdf_inspector import PdfiumInspector
from services.analysis_service import (
    AnalysisConfig,
    AnalysisDocumentNotFoundError,
    AnalysisNotFoundError,
    AnalysisNotReproducibleError,
    AnalysisRefusedError,
    AnalysisRun,
    AnalysisService,
    AnalysisSetupNotFoundError,
    InvalidDoclingDocumentError,
    PageBatching,
)

_SCOPE = AccessScope.system_default()


def _make_service(**kwargs) -> AnalysisService:
    """Create an AnalysisService with mock repos for testing."""
    defaults = {
        "converter": MagicMock(),
        "analysis_repo": MagicMock(),
        "document_repo": MagicMock(),
    }
    defaults.update(kwargs)
    return AnalysisService(**defaults)


class TestOnTaskDone:
    """Bug #1: _on_task_done must call _mark_failed when the task raises."""

    @pytest.mark.asyncio
    async def test_exception_marks_job_failed(self):
        """When a background task raises, the job should be marked FAILED."""
        job_id = "job-123"
        service = _make_service()

        async def failing_task():
            raise RuntimeError("unexpected failure")

        task = asyncio.create_task(failing_task())
        await asyncio.sleep(0)

        with patch.object(service, "_mark_failed", new_callable=AsyncMock) as mock_mark:
            service._on_task_done(task, analysis_id=job_id, scope=_SCOPE)
            await asyncio.sleep(0)

        mock_mark.assert_called_once_with(job_id, "unexpected failure", scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_exception_uses_classify_error(self):
        """_on_task_done should route exceptions through classify_error."""
        job_id = "job-classify"
        service = _make_service()

        async def timeout_task():
            raise TimeoutError("timeout exceeded while processing")

        task = asyncio.create_task(timeout_task())
        await asyncio.sleep(0)

        with patch.object(service, "_mark_failed", new_callable=AsyncMock) as mock_mark:
            service._on_task_done(task, analysis_id=job_id, scope=_SCOPE)
            await asyncio.sleep(0)

        mock_mark.assert_called_once_with(
            job_id,
            "Processing took too long — try with fewer pages or simpler options",
            scope=_SCOPE,
        )

    @pytest.mark.asyncio
    async def test_cancelled_task_marks_job_failed(self):
        """When a background task is cancelled, the job should be marked FAILED."""
        job_id = "job-456"
        service = _make_service()

        async def slow_task():
            await asyncio.sleep(999)

        import contextlib

        task = asyncio.create_task(slow_task())
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        with patch.object(service, "_mark_failed", new_callable=AsyncMock) as mock_mark:
            service._on_task_done(task, analysis_id=job_id, scope=_SCOPE)
            await asyncio.sleep(0)

        mock_mark.assert_called_once_with(job_id, "Task was cancelled", scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_successful_task_does_not_mark_failed(self):
        """When a background task succeeds, _mark_failed should not be called."""
        job_id = "job-789"
        service = _make_service()

        async def ok_task():
            return "done"

        task = asyncio.create_task(ok_task())
        await task

        with patch.object(service, "_mark_failed", new_callable=AsyncMock) as mock_mark:
            service._on_task_done(task, analysis_id=job_id, scope=_SCOPE)
            await asyncio.sleep(0)

        mock_mark.assert_not_called()


class TestAnalysisServiceCancellation:
    """Verify delete cancels running tasks."""

    @pytest.mark.asyncio
    async def test_delete_cancels_running_task(self):
        """Deleting a job while running should cancel its task."""
        mock_analysis_repo = MagicMock()
        mock_analysis_repo.delete = AsyncMock(return_value=True)
        service = _make_service(analysis_repo=mock_analysis_repo)

        blocker = asyncio.Event()

        async def slow_analysis():
            await blocker.wait()

        task = asyncio.create_task(slow_analysis())
        service._running_tasks["j1"] = task

        result = await service.delete("j1", scope=_SCOPE)

        assert result is True
        assert task.cancelling() or task.cancelled()
        assert "j1" not in service._running_tasks

    @pytest.mark.asyncio
    async def test_cross_tenant_delete_does_not_cancel_running_task(self):
        """A failed/cross-tenant delete must never cancel another org's running task."""
        mock_analysis_repo = MagicMock()
        mock_analysis_repo.delete = AsyncMock(return_value=False)
        service = _make_service(analysis_repo=mock_analysis_repo)

        blocker = asyncio.Event()

        async def slow_analysis():
            await blocker.wait()

        task = asyncio.create_task(slow_analysis())
        service._running_tasks["j1"] = task
        other_org = AccessScope.system_default(org_id="org-beta", user_id="usr_charlie")

        result = await service.delete("j1", scope=other_org)

        assert result is False
        assert not task.cancelling() and not task.cancelled()
        assert "j1" in service._running_tasks
        blocker.set()
        await task

    @pytest.mark.asyncio
    async def test_delete_completed_job_no_error(self):
        """Deleting a completed job should not raise even if no task tracked."""
        mock_analysis_repo = MagicMock()
        mock_analysis_repo.delete = AsyncMock(return_value=True)
        service = _make_service(analysis_repo=mock_analysis_repo)

        result = await service.delete("j-gone", scope=_SCOPE)

        assert result is True

    @pytest.mark.asyncio
    async def test_task_cleaned_from_running_on_completion(self):
        """After a task completes, it should be removed from _running_tasks."""
        service = _make_service()

        async def instant():
            pass

        task = asyncio.create_task(instant())
        service._running_tasks["j1"] = task
        task.add_done_callback(
            functools.partial(service._on_task_done, analysis_id="j1", scope=_SCOPE)
        )
        await asyncio.gather(task)

        assert "j1" not in service._running_tasks


class TestDoclingDocumentImport:
    @pytest.mark.asyncio
    async def test_import_persists_completed_analysis(self):
        from docling_core.types.doc import DoclingDocument

        stored: dict[str, AnalysisJob] = {}
        analysis_repo = MagicMock()

        async def insert(job: AnalysisJob, *, scope: AccessScope) -> None:
            del scope
            stored[job.id] = job

        analysis_repo.insert = AsyncMock(side_effect=insert)
        analysis_repo.find_by_id = AsyncMock(
            side_effect=lambda job_id, *, scope: stored.get(job_id)
        )
        analysis_repo.update_status = AsyncMock()
        analysis_repo.complete_and_select = AsyncMock()
        document_repo = MagicMock()
        document_repo.find_by_id = AsyncMock(return_value=Document(id="d1", filename="source.pdf"))
        document_repo.update_page_count = AsyncMock()
        document_repo.update_lifecycle = AsyncMock()
        importer = MagicMock()
        importer.deserialize.return_value = ConversionResult(
            page_count=0,
            content_markdown="",
            content_html="",
            pages=[],
            document_json="{}",
        )
        service = _make_service(
            analysis_repo=analysis_repo,
            document_repo=document_repo,
            docling_importer=importer,
        )

        job = await service.import_docling_document(
            "d1", DoclingDocument(name="source").export_to_dict(), scope=_SCOPE
        )

        assert job.status is AnalysisStatus.COMPLETED
        assert job.content_markdown == ""
        assert job.content_html is not None
        assert job.document_json is not None
        document_repo.update_lifecycle.assert_awaited_once()
        importer.deserialize.assert_called_once()

    @pytest.mark.asyncio
    async def test_import_rejects_invalid_docling_document(self):
        analysis_repo = MagicMock()
        analysis_repo.insert = AsyncMock()
        document_repo = MagicMock()
        document_repo.find_by_id = AsyncMock(return_value=Document(id="d1", filename="source.pdf"))
        importer = MagicMock()
        importer.deserialize.side_effect = ValueError("Invalid Docling document: invalid payload")
        service = _make_service(
            analysis_repo=analysis_repo,
            document_repo=document_repo,
            docling_importer=importer,
        )

        with pytest.raises(InvalidDoclingDocumentError, match="Invalid Docling document"):
            await service.import_docling_document("d1", {}, scope=_SCOPE)

        analysis_repo.insert.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_import_rejects_a_missing_document(self):
        analysis_repo = MagicMock()
        analysis_repo.insert = AsyncMock()
        document_repo = MagicMock()
        document_repo.find_by_id = AsyncMock(return_value=None)
        service = _make_service(
            analysis_repo=analysis_repo, document_repo=document_repo, docling_importer=MagicMock()
        )

        with pytest.raises(AnalysisDocumentNotFoundError, match=r"^Document not found: d1$") as exc:
            await service.import_docling_document("d1", {}, scope=_SCOPE)

        assert exc.value.http_status == 404
        analysis_repo.insert.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_import_deserializes_off_the_event_loop(self):
        """Validating and exporting a large document must not block the loop."""
        loop_seen_by_importer: list[bool] = []

        def deserialize(_document: dict) -> ConversionResult:
            try:
                asyncio.get_running_loop()
                loop_seen_by_importer.append(True)
            except RuntimeError:
                loop_seen_by_importer.append(False)
            raise ValueError("Invalid Docling document: stop here")

        document_repo = MagicMock()
        document_repo.find_by_id = AsyncMock(return_value=Document(id="d1", filename="source.pdf"))
        importer = MagicMock()
        importer.deserialize.side_effect = deserialize
        service = _make_service(document_repo=document_repo, docling_importer=importer)

        with pytest.raises(InvalidDoclingDocumentError, match="stop here"):
            await service.import_docling_document("d1", {}, scope=_SCOPE)

        assert loop_seen_by_importer == [False]


class TestAnalysisServiceConcurrency:
    """Verify that the semaphore limits concurrent analysis jobs."""

    def test_semaphore_initialized_with_max_concurrent(self):
        service = _make_service(config=AnalysisConfig(max_concurrent=5))
        assert service._semaphore._value == 5

    def test_default_max_concurrent(self):
        service = _make_service()
        assert service._semaphore._value == 3

    @pytest.mark.asyncio
    async def test_semaphore_limits_parallel_jobs(self):
        """Only max_concurrent jobs should run in parallel; others must wait."""
        call_order: list[str] = []
        blocker = asyncio.Event()

        service = _make_service(config=AnalysisConfig(max_concurrent=1))

        async def fake_inner(self, *args, **kwargs):
            call_order.append("start")
            await blocker.wait()
            call_order.append("end")

        with patch.object(AnalysisService, "_run_analysis_inner", fake_inner):
            t1 = asyncio.create_task(
                service._run_analysis(AnalysisRun("j1", "/f", "f.pdf", scope=_SCOPE))
            )
            t2 = asyncio.create_task(
                service._run_analysis(AnalysisRun("j2", "/f", "f.pdf", scope=_SCOPE))
            )
            await asyncio.sleep(0.05)

            # With max_concurrent=1, only one task should have started
            assert call_order.count("start") == 1

            blocker.set()
            await asyncio.gather(t1, t2)

            # Both should have completed
            assert call_order.count("start") == 2
            assert call_order.count("end") == 2


# ---------------------------------------------------------------------------
# Batch helper tests
# ---------------------------------------------------------------------------


class TestCountPdfPages:
    """Page count for batching, through the real `PdfInspector` adapter."""

    @staticmethod
    async def _count(path: str) -> int:
        return await _make_service(pdf_inspector=PdfiumInspector())._count_pages(path)

    async def test_valid_pdf(self, tmp_path):
        """A real (minimal) PDF should return its page count."""
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument.new()
        pdf.new_page(612, 792)
        path = tmp_path / "test.pdf"
        pdf.save(str(path))
        pdf.close()

        assert await self._count(str(path)) == 1

    async def test_non_pdf_file(self, tmp_path):
        """A non-PDF file should return 0."""
        path = tmp_path / "test.docx"
        path.write_bytes(b"PK\x03\x04 not a pdf")
        assert await self._count(str(path)) == 0

    async def test_nonexistent_file(self):
        """A nonexistent file should return 0."""
        assert await self._count("/no/such/file.pdf") == 0

    async def test_empty_file(self, tmp_path):
        """An empty file should return 0."""
        path = tmp_path / "empty.pdf"
        path.write_bytes(b"")
        assert await self._count(str(path)) == 0


class TestExtractHtmlBody:
    def test_extracts_body(self):
        html = '<html><head></head><body class="x"><p>Hello</p></body></html>'
        assert extract_html_body(html) == "<p>Hello</p>"

    def test_no_body_tag_returns_raw(self):
        html = "<p>No body tag</p>"
        assert extract_html_body(html) == html

    def test_empty_body(self):
        html = "<html><body></body></html>"
        assert extract_html_body(html) == ""


class TestMergeResults:
    def test_empty_list(self):
        result = merge_results([])
        assert result.page_count == 0
        assert result.content_markdown == ""
        assert result.pages == []
        assert result.document_json is None

    def test_single_result_passthrough(self):
        r = ConversionResult(
            page_count=3,
            content_markdown="# Page 1",
            content_html="<html><body><p>Page 1</p></body></html>",
            pages=[PageDetail(page_number=1, width=612, height=792)],
            document_json='{"pages": {}}',
        )
        merged = merge_results([r])
        assert merged.page_count == 3
        assert merged.content_markdown == "# Page 1"
        assert merged.pages == [PageDetail(page_number=1, width=612, height=792)]
        assert merged.document_json is None  # intentionally dropped

    def test_merges_multiple_results(self):
        r1 = ConversionResult(
            page_count=2,
            content_markdown="# Batch 1",
            content_html="<html><body><p>B1</p></body></html>",
            pages=[
                PageDetail(page_number=1, width=612, height=792),
                PageDetail(page_number=2, width=612, height=792),
            ],
            skipped_items=1,
        )
        r2 = ConversionResult(
            page_count=2,
            content_markdown="# Batch 2",
            content_html="<html><body><p>B2</p></body></html>",
            pages=[
                PageDetail(page_number=3, width=612, height=792),
                PageDetail(page_number=4, width=612, height=792),
            ],
            skipped_items=2,
        )
        merged = merge_results([r1, r2])
        assert merged.page_count == 4
        assert merged.content_markdown == "# Batch 1\n\n# Batch 2"
        assert len(merged.pages) == 4
        assert merged.pages[0].page_number == 1
        assert merged.pages[3].page_number == 4
        assert merged.skipped_items == 3
        assert merged.document_json is None
        assert "<p>B1</p>" in merged.content_html
        assert "<p>B2</p>" in merged.content_html
        # Valid HTML structure
        assert merged.content_html.startswith("<!DOCTYPE html>")
        assert "</body></html>" in merged.content_html


# ---------------------------------------------------------------------------
# Batched conversion integration tests
# ---------------------------------------------------------------------------


class TestBatchedConversion:
    @pytest.mark.asyncio
    async def test_batched_conversion_produces_merged_result(self):
        """When batch_page_size is set and document exceeds it, the converter
        merges the batch results, in page order (#344)."""
        converter = AsyncMock()
        converter.merge_batches = AsyncMock(side_effect=merge_results)

        # Simulate 2 batches: pages 1-5 and 6-8
        converter.convert.side_effect = [
            ConversionResult(
                page_count=5,
                content_markdown="# Batch 1",
                content_html="<html><body><p>B1</p></body></html>",
                pages=[PageDetail(page_number=i, width=612, height=792) for i in range(1, 6)],
            ),
            ConversionResult(
                page_count=3,
                content_markdown="# Batch 2",
                content_html="<html><body><p>B2</p></body></html>",
                pages=[PageDetail(page_number=i, width=612, height=792) for i in range(6, 9)],
            ),
        ]

        mock_analysis_repo = MagicMock()
        mock_analysis_repo.find_by_id = AsyncMock(return_value=MagicMock())
        mock_analysis_repo.update_progress = AsyncMock()

        service = _make_service(
            converter=converter,
            analysis_repo=mock_analysis_repo,
            config=AnalysisConfig(conversion_timeout=60),
        )

        result = await service._run_batched_conversion(
            "job-1",
            "/fake.pdf",
            MagicMock(),
            PageBatching(total_pages=8, batch_size=5),
            scope=_SCOPE,
        )

        assert result is not None
        assert result.page_count == 8
        assert len(result.pages) == 8
        assert converter.convert.call_count == 2
        converter.merge_batches.assert_awaited_once()
        batches = converter.merge_batches.await_args.args[0]
        assert [b.content_markdown for b in batches] == ["# Batch 1", "# Batch 2"]

        # Verify page_range was passed correctly
        call1_kwargs = converter.convert.call_args_list[0].kwargs
        call2_kwargs = converter.convert.call_args_list[1].kwargs
        assert call1_kwargs["page_range"] == (1, 5)
        assert call2_kwargs["page_range"] == (6, 8)

    @pytest.mark.asyncio
    async def test_a_converter_that_cannot_merge_converts_in_one_call(self):
        """Only a `PageBatchMerger` is sliced into page batches (#344)."""

        class OneCallConverter:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            async def convert(self, file_path, options, *, page_range=None):
                self.calls.append({"page_range": page_range})
                return ConversionResult(
                    page_count=8, content_markdown="# All", content_html="", pages=[]
                )

        converter = OneCallConverter()
        service = _make_service(
            converter=converter,
            config=AnalysisConfig(batch_page_size=5, conversion_timeout=60),
        )
        service._count_pages = AsyncMock(return_value=8)

        result = await service._run_conversion("job-1", "/fake.pdf", MagicMock(), scope=_SCOPE)

        assert result is not None
        assert result.content_markdown == "# All"
        assert converter.calls == [{"page_range": None}]

    @pytest.mark.asyncio
    async def test_batch_failure_raises_with_enriched_message(self):
        """If a batch fails, RuntimeError is raised with batch info."""
        converter = AsyncMock()
        converter.convert.side_effect = [
            ConversionResult(
                page_count=5,
                content_markdown="ok",
                content_html="<html><body>ok</body></html>",
                pages=[PageDetail(page_number=i, width=612, height=792) for i in range(1, 6)],
            ),
            RuntimeError("OOM"),
        ]

        mock_analysis_repo = MagicMock()
        mock_analysis_repo.find_by_id = AsyncMock(return_value=MagicMock())
        mock_analysis_repo.update_progress = AsyncMock()

        service = _make_service(
            converter=converter,
            analysis_repo=mock_analysis_repo,
            config=AnalysisConfig(conversion_timeout=60),
        )

        with pytest.raises(RuntimeError, match=r"Batch 2/2 \(pages 6-8\) failed: OOM"):
            await service._run_batched_conversion(
                "job-fail",
                "/fake.pdf",
                MagicMock(),
                PageBatching(total_pages=8, batch_size=5),
                scope=_SCOPE,
            )

    @pytest.mark.asyncio
    async def test_progress_preserved_through_full_analysis_flow(self):
        """Progress written during batches must survive the final update_status.

        Regression: _run_analysis_inner used to re-read the job from DB at the
        start, then call update_status(job) at the end — overwriting
        progress_current/progress_total with None because the in-memory object
        was stale.  The fix re-reads the job before mark_completed.
        """
        from domain.models import AnalysisJob, AnalysisStatus

        converter = AsyncMock()
        converter.merge_batches = AsyncMock(side_effect=merge_results)
        converter.convert.side_effect = [
            ConversionResult(
                page_count=5,
                content_markdown="# B1",
                content_html="<html><body><p>B1</p></body></html>",
                pages=[PageDetail(page_number=i, width=612, height=792) for i in range(1, 6)],
            ),
            ConversionResult(
                page_count=3,
                content_markdown="# B2",
                content_html="<html><body><p>B2</p></body></html>",
                pages=[PageDetail(page_number=i, width=612, height=792) for i in range(6, 9)],
            ),
        ]

        # Simulated DB state: find_by_id is called 4 times:
        #   1) start of _run_analysis_inner (initial load)
        #   2) batch 1 mid-flight deletion check
        #   3) batch 2 mid-flight deletion check
        #   4) re-read before mark_completed (must carry progress)
        initial_job = AnalysisJob(
            id="job-progress",
            document_id="doc-1",
            status=AnalysisStatus.PENDING,
        )
        batch_check_job = AnalysisJob(
            id="job-progress",
            document_id="doc-1",
            status=AnalysisStatus.RUNNING,
        )
        refreshed_job = AnalysisJob(
            id="job-progress",
            document_id="doc-1",
            status=AnalysisStatus.RUNNING,
            progress_current=8,
            progress_total=8,
        )

        saved_jobs: list[AnalysisJob] = []

        async def capture_update_status(job, *, scope):
            del scope
            saved_jobs.append(job)

        async def capture_completion(job, *, scope):
            del scope
            assert job.status == AnalysisStatus.COMPLETED
            saved_jobs.append(job)

        mock_analysis_repo = MagicMock()
        mock_analysis_repo.find_by_id = AsyncMock(
            side_effect=[initial_job, batch_check_job, batch_check_job, refreshed_job]
        )
        mock_analysis_repo.update_status = AsyncMock(side_effect=capture_update_status)
        mock_analysis_repo.complete_and_select = AsyncMock(side_effect=capture_completion)
        mock_analysis_repo.update_progress = AsyncMock()

        mock_document_repo = MagicMock()
        mock_document_repo.update_page_count = AsyncMock()

        config = AnalysisConfig(
            default_table_mode="accurate", batch_page_size=5, conversion_timeout=60
        )

        service = AnalysisService(
            converter=converter,
            analysis_repo=mock_analysis_repo,
            document_repo=mock_document_repo,
            config=config,
            pdf_inspector=MagicMock(count_pages=MagicMock(return_value=8)),
        )

        await service._run_analysis_inner(
            AnalysisRun("job-progress", "/fake.pdf", "fake.pdf", scope=_SCOPE)
        )

        # The last write is the COMPLETED one, which also selects the analysis
        completed_job = saved_jobs[-1]
        assert completed_job.status == AnalysisStatus.COMPLETED
        mock_analysis_repo.complete_and_select.assert_awaited_once()
        assert completed_job.progress_current == 8, (
            "progress_current must be preserved (was the bug: got None)"
        )
        assert completed_job.progress_total == 8, (
            "progress_total must be preserved (was the bug: got None)"
        )

    @pytest.mark.asyncio
    async def test_job_deleted_mid_batch_returns_none(self):
        """If the job is deleted between batches, conversion aborts with None."""
        converter = AsyncMock()
        converter.convert.return_value = ConversionResult(
            page_count=5,
            content_markdown="ok",
            content_html="<html><body>ok</body></html>",
            pages=[PageDetail(page_number=i, width=612, height=792) for i in range(1, 6)],
        )

        mock_analysis_repo = MagicMock()
        # First check returns job, second returns None (deleted)
        mock_analysis_repo.find_by_id = AsyncMock(side_effect=[MagicMock(), None])
        mock_analysis_repo.update_progress = AsyncMock()

        service = _make_service(
            converter=converter,
            analysis_repo=mock_analysis_repo,
            config=AnalysisConfig(conversion_timeout=60),
        )

        result = await service._run_batched_conversion(
            "job-del",
            "/fake.pdf",
            MagicMock(),
            PageBatching(total_pages=10, batch_size=5),
            scope=_SCOPE,
        )

        assert result is None
        # Only first batch should have been converted
        assert converter.convert.call_count == 1


class TestCreate:
    @pytest.mark.asyncio
    async def test_create_rejects_a_missing_document(self):
        analysis_repo = MagicMock()
        analysis_repo.insert = AsyncMock()
        document_repo = MagicMock()
        document_repo.find_by_id = AsyncMock(return_value=None)
        service = _make_service(analysis_repo=analysis_repo, document_repo=document_repo)

        with pytest.raises(AnalysisDocumentNotFoundError, match=r"^Document not found: d9$") as exc:
            await service.create("d9", scope=_SCOPE)

        assert exc.value.http_status == 404
        analysis_repo.insert.assert_not_awaited()


class TestRechunkRefusals:
    """What `rechunk` refuses, each a 400 carrying the reason."""

    @staticmethod
    def _completed_job(document_json: str | None = "{}") -> MagicMock:
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.document_json = document_json
        return job

    @pytest.mark.asyncio
    async def test_without_a_chunker(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=self._completed_job())
        service = _make_service(analysis_repo=repo, chunker=None)

        with pytest.raises(AnalysisRefusedError, match=r"^Chunking is not available$") as exc:
            await service.rechunk("j1", {}, scope=_SCOPE)

        assert exc.value.http_status == 400

    @pytest.mark.asyncio
    async def test_a_document_the_chunker_cannot_read(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=self._completed_job())
        repo.update_chunks = AsyncMock()
        chunker = AsyncMock()
        chunker.chunk.side_effect = ValueError("Malformed document JSON: boom")
        service = _make_service(analysis_repo=repo, chunker=chunker)

        with pytest.raises(AnalysisRefusedError, match=r"^Malformed document JSON: boom$"):
            await service.rechunk("j1", {}, scope=_SCOPE)

        repo.update_chunks.assert_not_awaited()


class TestUpdateChunkText:
    """Tests for AnalysisService.update_chunk_text."""

    @pytest.mark.asyncio
    async def test_update_chunk_text_success(self):
        chunks = [
            {"text": "original", "headings": [], "sourcePage": 1, "tokenCount": 5, "bboxes": []},
            {"text": "second", "headings": [], "sourcePage": 2, "tokenCount": 3, "bboxes": []},
        ]
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = json.dumps(chunks)

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        repo.update_chunks = AsyncMock(return_value=True)

        service = _make_service(analysis_repo=repo)
        result = await service.update_chunk_text("j1", 0, "updated text", scope=_SCOPE)

        assert result[0]["text"] == "updated text"
        assert result[0]["modified"] is True
        assert result[1]["text"] == "second"
        assert result[1].get("modified", False) is False
        repo.update_chunks.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_chunk_text_not_found(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=None)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="Analysis not found"):
            await service.update_chunk_text("missing", 0, "text", scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_update_chunk_text_not_completed(self):
        job = MagicMock()
        job.status = AnalysisStatus.RUNNING

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="not completed"):
            await service.update_chunk_text("j1", 0, "text", scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_update_chunk_text_index_out_of_range(self):
        chunks = [
            {"text": "only one", "headings": [], "sourcePage": 1, "tokenCount": 5, "bboxes": []}
        ]
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = json.dumps(chunks)

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="out of range"):
            await service.update_chunk_text("j1", 5, "text", scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_update_chunk_text_no_chunks(self):
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = None

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="No chunks available"):
            await service.update_chunk_text("j1", 0, "text", scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_update_chunk_text_unreadable_chunks(self):
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = "not json"

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="Expecting value") as exc:
            await service.update_chunk_text("j1", 0, "text", scope=_SCOPE)

        assert exc.value.http_status == 400


class TestDeleteChunk:
    """Tests for AnalysisService.delete_chunk."""

    @pytest.mark.asyncio
    async def test_delete_chunk_success(self):
        chunks = [
            {"text": "chunk1", "headings": [], "sourcePage": 1, "tokenCount": 5, "bboxes": []},
            {"text": "chunk2", "headings": [], "sourcePage": 2, "tokenCount": 3, "bboxes": []},
        ]
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = json.dumps(chunks)

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        repo.update_chunks = AsyncMock(return_value=True)

        service = _make_service(analysis_repo=repo)
        result = await service.delete_chunk("j1", 0, scope=_SCOPE)

        assert result[0]["deleted"] is True
        assert result[1].get("deleted", False) is False
        repo.update_chunks.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_chunk_not_found(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=None)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="Analysis not found"):
            await service.delete_chunk("missing", 0, scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_delete_chunk_index_out_of_range(self):
        chunks = [{"text": "only", "headings": [], "sourcePage": 1, "tokenCount": 5, "bboxes": []}]
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = json.dumps(chunks)

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="out of range"):
            await service.delete_chunk("j1", 5, scope=_SCOPE)

    @pytest.mark.asyncio
    async def test_delete_chunk_no_chunks(self):
        job = MagicMock()
        job.status = AnalysisStatus.COMPLETED
        job.chunks_json = None

        repo = MagicMock()
        repo.find_by_id = AsyncMock(return_value=job)
        service = _make_service(analysis_repo=repo)

        with pytest.raises(AnalysisRefusedError, match="No chunks available"):
            await service.delete_chunk("j1", 0, scope=_SCOPE)


class TestFindAllSummaries:
    async def test_reads_the_light_listing(self):
        # #354 — polled while a batch runs, so it must not load the content.
        analysis_repo = MagicMock()
        analysis_repo.find_all_summaries = AsyncMock(return_value=["summary"])
        service = _make_service(analysis_repo=analysis_repo)

        assert await service.find_all_summaries(scope=_SCOPE) == ["summary"]
        analysis_repo.find_all_summaries.assert_awaited_once_with(scope=_SCOPE)

    async def test_reads_one_document_s_light_listing(self):
        analysis_repo = MagicMock()
        analysis_repo.find_summaries_by_document = AsyncMock(return_value=["summary"])
        service = _make_service(analysis_repo=analysis_repo)

        assert await service.find_summaries_by_document("doc-1", scope=_SCOPE) == ["summary"]
        analysis_repo.find_summaries_by_document.assert_awaited_once_with("doc-1", scope=_SCOPE)


class TestReproduceUnit:
    async def test_reproduce_raises_for_missing_job_or_setup_or_import(self):
        analysis_repo = MagicMock()
        setup_repo = MagicMock()
        service = _make_service(analysis_repo=analysis_repo, setup_repo=setup_repo)

        analysis_repo.find_summary_by_id = AsyncMock(return_value=None)
        with pytest.raises(AnalysisNotFoundError):
            await service.reproduce("missing", scope=_SCOPE)

        analysis_repo.find_summary_by_id = AsyncMock(
            return_value=AnalysisJob(id="a1", document_id="d1", setup_hash=None)
        )
        with pytest.raises(AnalysisSetupNotFoundError):
            await service.reproduce("a1", scope=_SCOPE)

        imported_setup = AnalysisSetup(
            conversion_options=ConversionOptions(),
            batch_page_size=0,
            engine_kind=EngineKind.JSON_IMPORT,
            engine_version="docling-core 2.0",
        )
        analysis_repo.find_summary_by_id = AsyncMock(
            return_value=AnalysisJob(
                id="a2", document_id="d1", setup_hash=imported_setup.setup_hash
            )
        )
        setup_repo.find_by_hash = AsyncMock(return_value=imported_setup)
        with pytest.raises(AnalysisNotReproducibleError):
            await service.reproduce("a2", scope=_SCOPE)

    async def test_find_setup_returns_none_without_hash_or_repo(self):
        service = _make_service()
        assert await service.find_setup("abc") is None
        setup_repo = MagicMock()
        setup_repo.find_by_hash = AsyncMock()
        service_with_repo = _make_service(setup_repo=setup_repo)
        assert await service_with_repo.find_setup(None) is None
        setup_repo.find_by_hash.assert_not_awaited()


class TestBackgroundWorkerTenantIsolation:
    """Background analysis tasks must carry and enforce the initiating org's AccessScope."""

    @pytest.mark.asyncio
    async def test_background_worker_completes_strictly_within_initiating_org(
        self, tmp_path, monkeypatch
    ):
        from domain.value_objects import DocumentLifecycleState
        from persistence import database
        from persistence.analysis_repo import SqliteAnalysisRepository
        from persistence.chunk_repo import SqliteChunkRepository
        from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
        from persistence.document_repo import SqliteDocumentRepository
        from persistence.document_version_repo import SqliteDocumentVersionRepository
        from services.current_analysis import CurrentAnalysisResolver
        from services.version_service import VersionService

        monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "bg-tenant.db"))
        monkeypatch.setattr(database, "ARTIFACT_DIR", None)
        await database.init_db()

        org_a = AccessScope.system_default(org_id="org-acme", user_id="usr_alice")
        org_b = AccessScope.system_default(org_id="org-beta", user_id="usr_charlie")
        docs = SqliteDocumentRepository()
        analyses = SqliteAnalysisRepository()
        states = SqliteDocumentAnalysisRepository()
        versions_repo = SqliteDocumentVersionRepository()
        versions = VersionService(
            version_repo=versions_repo,
            chunk_repo=SqliteChunkRepository(),
            document_repo=docs,
            analysis_repo=analyses,
            analysis_state_repo=states,
            current_analysis=CurrentAnalysisResolver(state_repo=states, analysis_repo=analyses),
        )
        await docs.insert(
            Document(id="doc-a", filename="acme.pdf", storage_path="/tmp/acme.pdf"),
            scope=org_a,
        )

        converter = AsyncMock()
        converter.convert.return_value = ConversionResult(
            page_count=3,
            content_markdown="# Acme",
            content_html="<h1>Acme</h1>",
            pages=[PageDetail(page_number=1, width=612, height=792)],
            document_json='{"name": "acme"}',
        )
        graph_writer = AsyncMock()
        service = AnalysisService(
            converter=converter,
            analysis_repo=analyses,
            document_repo=docs,
            graph_writer=graph_writer,
        )
        service.set_version_recorder(versions)

        job = await service.create("doc-a", scope=org_a)
        await asyncio.gather(*list(service._running_tasks.values()))

        completed = await analyses.find_by_id(job.id, scope=org_a)
        assert completed is not None
        assert completed.status is AnalysisStatus.COMPLETED
        assert completed.org_id == "org-acme"
        assert await analyses.find_by_id(job.id, scope=org_b) is None
        assert await analyses.find_by_id(job.id, scope=_SCOPE) is None

        doc_a = await docs.find_by_id("doc-a", scope=org_a)
        assert doc_a is not None
        assert doc_a.page_count == 3
        assert doc_a.lifecycle_state is DocumentLifecycleState.PARSED

        org_a_versions = await versions.list_for_document("doc-a", scope=org_a)
        assert len(org_a_versions) == 1
        assert org_a_versions[0].analysis_id == job.id
        assert await versions_repo.find_for_document("doc-a", scope=org_b) == []
        graph_writer.write_document_tree.assert_awaited_once()
        assert (tmp_path / "artifacts" / "org-acme" / job.id).is_dir()

    @pytest.mark.asyncio
    async def test_background_worker_failure_marks_failed_in_initiating_org(
        self, tmp_path, monkeypatch
    ):
        from domain.value_objects import DocumentLifecycleState
        from persistence import database
        from persistence.analysis_repo import SqliteAnalysisRepository
        from persistence.document_repo import SqliteDocumentRepository

        monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "bg-fail.db"))
        monkeypatch.setattr(database, "ARTIFACT_DIR", None)
        await database.init_db()

        org_a = AccessScope.system_default(org_id="org-acme", user_id="usr_alice")
        docs = SqliteDocumentRepository()
        analyses = SqliteAnalysisRepository()
        await docs.insert(
            Document(id="doc-a", filename="acme.pdf", storage_path="/tmp/acme.pdf"),
            scope=org_a,
        )

        converter = AsyncMock()
        converter.convert.side_effect = RuntimeError("conversion crashed")
        service = AnalysisService(
            converter=converter,
            analysis_repo=analyses,
            document_repo=docs,
        )

        job = await service.create("doc-a", scope=org_a)
        await asyncio.gather(*list(service._running_tasks.values()))

        failed = await analyses.find_by_id(job.id, scope=org_a)
        assert failed is not None
        assert failed.status is AnalysisStatus.FAILED
        assert "conversion crashed" in (failed.error_message or "")
        doc_a = await docs.find_by_id("doc-a", scope=org_a)
        assert doc_a is not None
        assert doc_a.lifecycle_state is DocumentLifecycleState.FAILED
