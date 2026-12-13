"""Docling implementation of the analysis editor engine port (#394)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from domain.analysis_editing import AnalysisEditError
from infra.docling_editor import DoclingDocumentEditor
from infra.docling_projector import DoclingAnalysisProjector

if TYPE_CHECKING:
    from domain.analysis_editing import EditCommand, ProjectedAnalysis


class DoclingAnalysisEngine:
    """Compose the Docling editor and projector behind `AnalysisDocumentEngine`.

    The edited `DoclingDocument` goes straight from the editor to the
    projector here, so no Docling type crosses into the service layer.
    """

    def __init__(
        self,
        editor: DoclingDocumentEditor | None = None,
        projector: DoclingAnalysisProjector | None = None,
    ) -> None:
        self._editor = editor or DoclingDocumentEditor()
        self._projector = projector or DoclingAnalysisProjector()

    def project(
        self,
        document_json: str,
        *,
        base_analysis_id: str,
        commands: list[EditCommand],
    ) -> ProjectedAnalysis:
        mutation = self._editor.apply(
            document_json,
            base_analysis_id=base_analysis_id,
            commands=commands,
        )
        return self._projector.project(
            mutation.document,
            base_analysis_id=base_analysis_id,
            logical_ids=mutation.logical_ids,
        )

    def project_serialized(
        self,
        document_json: str,
        *,
        base_analysis_id: str,
        editor_model_json: str,
        content_markdown: str | None = None,
        content_html: str | None = None,
        pages_json: str | None = None,
    ) -> ProjectedAnalysis:
        return self._projector.project_serialized(
            document_json,
            base_analysis_id=base_analysis_id,
            editor_model_json=editor_model_json,
            content_markdown=content_markdown,
            content_html=content_html,
            pages_json=pages_json,
        )

    def apply_on_cached(
        self,
        cache_document_json: str,
        *,
        base_analysis_id: str,
        editor_model_json: str,
        commands: list[EditCommand],
    ) -> ProjectedAnalysis:
        model = json.loads(editor_model_json)
        if model.get("baseAnalysisId") != base_analysis_id:
            raise AnalysisEditError("The working copy belongs to another analysis")
        mutation = self._editor.apply_on_cached(
            cache_document_json,
            base_analysis_id=base_analysis_id,
            logical_ids={element["id"]: element["selfRef"] for element in model["elements"]},
            commands=commands,
        )
        return self._projector.project(
            mutation.document,
            base_analysis_id=base_analysis_id,
            logical_ids=mutation.logical_ids,
        )
