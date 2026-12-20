"""Document export application service."""

from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath
from typing import TYPE_CHECKING
from urllib.parse import quote

from domain.analysis_editing import AnalysisEditUnavailableError
from services.errors import ServiceError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator

    from domain.authorization import AccessScope
    from domain.models import AnalysisJob, Document
    from domain.ports import (
        AnalysisRepository,
        CurrentAnalysisResultReader,
        DocLangSerializer,
        DocumentFileStore,
        DocumentRepository,
    )


class ExportFormat(StrEnum):
    PDF = "pdf"
    MD = "md"
    JSON = "json"
    DOCLANG = "doclang"


logger = logging.getLogger(__name__)

# DocLang is plain XML: `.dclg` is the doclang tool's markup suffix, and the
# `.xml` tail lets any editor open it (docling-core names it `document.dclg.xml`).
_EXTENSIONS = {ExportFormat.DOCLANG: "dclg.xml"}


@dataclass(frozen=True)
class ExportResult:
    media_type: str
    filename: str
    content: str | None = None
    file_path: str | None = None


class ExportService:
    """Orchestrates document exports across document + analysis state."""

    def __init__(
        self,
        document_repo: DocumentRepository,
        analysis_repo: AnalysisRepository,
        current_result_service: CurrentAnalysisResultReader,
        *,
        file_store: DocumentFileStore,
        doclang_serializer: DocLangSerializer | None = None,
    ) -> None:
        self._document_repo = document_repo
        self._doclang_serializer = doclang_serializer
        self._analysis_repo = analysis_repo
        self._file_store = file_store
        self._current_result_service = current_result_service

    async def export(
        self,
        doc_id: str,
        format: ExportFormat,
        analysis_id: str | None = None,
        *,
        scope: AccessScope,
    ) -> ExportResult:
        """Export the source PDF, or the Markdown / JSON / DocLang of an analysis.

        `analysis_id` selects an immutable analysis, as stored; omission
        selects the document's current analysis with its saved edits. The PDF
        is always the source file.
        """
        return await self._export(
            doc_id,
            format,
            lambda: self._load_exported_analysis(doc_id, analysis_id, scope=scope),
            scope=scope,
        )

    async def export_edited(
        self,
        doc_id: str,
        format: ExportFormat,
        analysis_id: str | None,
        *,
        scope: AccessScope,
    ) -> ExportResult:
        """Export like `export`, with the analysis formats taken from the saved editor result."""
        return await self._export(
            doc_id,
            format,
            lambda: self._load_edited_analysis(doc_id, analysis_id, scope=scope),
            scope=scope,
        )

    async def _export(
        self,
        doc_id: str,
        format: ExportFormat,
        resolve_analysis: Callable[[], Awaitable[AnalysisJob | None]],
        *,
        scope: AccessScope,
    ) -> ExportResult:
        doc = await self._document_repo.find_by_id(doc_id, scope=scope)
        if not doc:
            raise ExportNotFoundError("Document not found")

        if format is ExportFormat.PDF:
            return self._export_source_pdf(doc, scope=scope)

        analysis = await resolve_analysis()
        if format is ExportFormat.MD:
            if not analysis:
                raise ExportNotFoundError("No completed analysis found for this document")
            if not analysis.content_markdown:
                raise ExportNotFoundError("Markdown content not available")
            return ExportResult(
                content=analysis.content_markdown,
                media_type="text/markdown",
                filename=_build_export_filename(doc.filename, doc_id, ExportFormat.MD),
            )

        if not analysis or not analysis.document_json:
            raise ExportNotFoundError("JSON content not available")
        if format is ExportFormat.DOCLANG:
            return await self._export_doclang(doc, analysis)
        return ExportResult(
            content=analysis.document_json,
            media_type="application/json",
            filename=_build_export_filename(doc.filename, doc_id, ExportFormat.JSON),
        )

    async def _export_doclang(self, doc: Document, analysis: AnalysisJob) -> ExportResult:
        """DocLang of the Docling JSON the JSON export returns, so saved edits carry over."""
        if self._doclang_serializer is None:
            raise ExportNotFoundError("DocLang export is not available")
        try:
            content = await asyncio.to_thread(
                self._doclang_serializer.serialize, analysis.document_json
            )
        except ValueError as exc:
            # The cause stays in the log: the client gets a plain message.
            logger.warning("DocLang export failed for analysis %s", analysis.id, exc_info=exc)
            raise ExportFailedError("This analysis cannot be exported as DocLang") from exc
        return ExportResult(
            content=content,
            media_type="application/xml; charset=utf-8",
            filename=_build_export_filename(doc.filename, doc.id, ExportFormat.DOCLANG),
        )

    def _export_source_pdf(self, doc: Document, *, scope: AccessScope) -> ExportResult:
        # Resolved as the preview does: a path stored by another runtime
        # (Docker, read from the host) still finds the uploaded file.
        path = self._file_store.resolve(doc.storage_path, org_id=scope.org_id)
        if not self._file_store.has_file(path):
            raise ExportNotFoundError("PDF file not found")
        return ExportResult(
            file_path=path,
            media_type="application/pdf",
            filename=doc.filename,
        )

    async def _load_exported_analysis(
        self, doc_id: str, analysis_id: str | None, *, scope: AccessScope
    ) -> AnalysisJob:
        """The requested analysis as stored, or else the current one with its edits."""
        if analysis_id:
            return await self._load_requested_analysis(doc_id, analysis_id, scope=scope)
        return await self._load_current_edited(doc_id, scope=scope)

    async def _load_requested_analysis(
        self, doc_id: str, analysis_id: str, *, scope: AccessScope
    ) -> AnalysisJob:
        """The analysis the caller asked for: it must be a completed one of `doc_id`."""
        analysis = await self._analysis_repo.find_by_id(analysis_id, scope=scope)
        if not analysis or not analysis.can_be_current_of(doc_id):
            raise ExportNotFoundError(f"Analysis not found: {analysis_id}")
        return analysis

    async def _load_current_edited(self, doc_id: str, *, scope: AccessScope) -> AnalysisJob:
        with _unavailable_as_not_found():
            return (await self._current_result_service.load_current_edited(doc_id, scope=scope)).job

    async def _load_edited_analysis(
        self, doc_id: str, analysis_id: str | None, *, scope: AccessScope
    ) -> AnalysisJob:
        if not analysis_id:
            raise ExportNotFoundError("Edited analysis export is unavailable")
        await self._load_requested_analysis(doc_id, analysis_id, scope=scope)
        with _unavailable_as_not_found():
            return (
                await self._current_result_service.load_editor(doc_id, analysis_id, scope=scope)
            ).job


class ExportNotFoundError(ServiceError):
    """Requested export payload is not available."""

    http_status = 404


class ExportFailedError(ServiceError):
    """The stored analysis could not be rendered in the requested format."""

    http_status = 422


def build_content_disposition(filename: str) -> str:
    """Match FileResponse-style UTF-8 filename handling for attachments."""
    quoted = quote(filename)
    if quoted != filename:
        return f"attachment; filename*=utf-8''{quoted}"
    return f'attachment; filename="{filename}"'


def _build_export_filename(source_filename: str, doc_id: str, format: ExportFormat) -> str:
    stem = PurePath(source_filename).stem if source_filename else doc_id
    return f"{stem}.{_EXTENSIONS.get(format, format.value)}"


@contextmanager
def _unavailable_as_not_found() -> Iterator[None]:
    """An edited result the editor cannot give is one this export cannot find."""
    try:
        yield
    except AnalysisEditUnavailableError as exc:
        raise ExportNotFoundError(str(exc)) from exc
