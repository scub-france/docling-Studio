"""The perimeter of a chat conversation, read in the library (#487).

Resolved once per question, before its turn exists: a perimeter with nothing
to read refuses the question, it never makes a turn that fails at once.

One document is read through its current analysis. The library and a tag
are chosen from by the cards of their documents (`domain.document_card`):
until cards are built for them, they have nothing ready to offer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from domain.chat import PerimeterEmptyError
from domain.perimeter import PerimeterDocument, PerimeterScope, PerimeterSnapshot

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.perimeter import Perimeter
    from domain.ports import CurrentAnalysisReader, DocumentRepository, TagRepository


class PerimeterService:
    def __init__(
        self,
        *,
        documents: DocumentRepository,
        current_analysis: CurrentAnalysisReader,
        tags: TagRepository,
    ) -> None:
        self._documents = documents
        self._current = current_analysis
        self._tags = tags

    async def label(self, perimeters: Sequence[Perimeter]) -> dict[Perimeter, str]:
        """What each perimeter is called now: the label of its tag, the name
        of its document. Empty for the library, and for what is gone."""
        document_ids = [p.document_id for p in perimeters if p.document_id]
        documents = await self._documents.find_by_ids(document_ids) if document_ids else {}
        labels: dict[Perimeter, str] = {}
        for perimeter in dict.fromkeys(perimeters):
            if perimeter.tag_key:
                labels[perimeter] = await self._tags.find_label(perimeter.tag_key) or ""
            else:
                document = documents.get(perimeter.document_id or "")
                labels[perimeter] = document.filename if document else ""
        return labels

    async def resolve(self, perimeter: Perimeter) -> PerimeterScope:
        """What a question asked now may read.

        Raises:
            PerimeterEmptyError: nothing of the perimeter can be read.
        """
        if perimeter.document_id is None:
            raise PerimeterEmptyError(
                "preparing", "The documents of this perimeter are not ready to be chosen from"
            )
        document = await self._documents.find_by_id(perimeter.document_id)
        if document is None:
            raise PerimeterEmptyError("document_gone", "This document no longer exists")
        current = await self._current.find_current_parse_ids([document.id])
        if document.id not in current:
            raise PerimeterEmptyError("none_analysed", "This document has no analysis to read")
        return PerimeterScope(
            snapshot=PerimeterSnapshot(kind="document", label=document.filename, size=1),
            documents=(
                PerimeterDocument(
                    document_id=document.id,
                    analysis_id=current[document.id],
                    # A document is named by its file until it has a card.
                    title=document.filename,
                    filename=document.filename,
                    page_count=document.page_count,
                ),
            ),
        )
