"""Wiring of the Chat tab (#483) and of what it reads in the library."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from infra.docling_tree import DoclingTreeReader
from persistence.document_card_repo import SqliteDocumentCardRepository
from services.document_card_service import DocumentCardService

if TYPE_CHECKING:
    from domain.ports import AnalysisRepository, CurrentAnalysisReader, DocumentRepository
    from services.analysis_edit_service import AnalysisEditService
    from services.analysis_service import AnalysisService


@dataclass(frozen=True)
class DocumentCardParts:
    """What the cards are built from and who tells them to build."""

    document_repo: DocumentRepository
    analysis_repo: AnalysisRepository
    current_analysis: CurrentAnalysisReader
    analysis_service: AnalysisService
    analysis_edit_service: AnalysisEditService


def wire_document_cards(parts: DocumentCardParts) -> DocumentCardService:
    """The card service (#486), told of every completed analysis and of every
    saved edit. It is added to the listeners of both: the page reviews keep
    hearing of saved edits."""
    service = DocumentCardService(
        card_repo=SqliteDocumentCardRepository(),
        analysis_repo=parts.analysis_repo,
        document_repo=parts.document_repo,
        current_analysis=parts.current_analysis,
        results=parts.analysis_edit_service,
        tree_reader=DoclingTreeReader(),
    )
    parts.analysis_service.add_completion_listener(service)
    parts.analysis_edit_service.add_result_listener(service)
    return service
