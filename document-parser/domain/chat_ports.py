"""Ports of the Chat tab (#483) and of what it reads in the library.

Kept apart from `domain/ports.py`, which re-exports them: every port stays
reachable from there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.tags import Tag, TagCount


class TagRepository(Protocol):
    """Port for the tags documents carry (#485).

    A row is one tag on one document; a tag no document carries has no row.
    """

    async def add(self, document_ids: Sequence[str], tag: Tag) -> None:
        """Put the tag on each document; one that already carries it is left as is."""
        ...

    async def remove(self, document_ids: Sequence[str], key: str) -> None:
        """Take the tag off each document; one that does not carry it is left as is."""
        ...

    async def find_label(self, key: str) -> str | None:
        """The label the tag is shown under, or None when no document carries it."""
        ...

    async def list_with_counts(self) -> list[TagCount]:
        """Every tag a document carries, in the order of their keys."""
        ...

    async def list_for_documents(self, document_ids: Sequence[str]) -> dict[str, tuple[str, ...]]:
        """The labels each document carries, in the order of their keys.

        A document without a tag is absent from the mapping.
        """
        ...


# --- Document cards (#486) ---------------------------------------------------

if TYPE_CHECKING:
    from domain.document_card import DocumentCard


class DocumentCardRepository(Protocol):
    """Port for the cards of analysed documents (#486): one per analysis,
    gone with it."""

    async def upsert(self, card: DocumentCard) -> None:
        """Store the card of its analysis, in place of an older one. A card
        built at an earlier saved-edit sequence than the one stored is left
        out: two builds may finish out of order."""
        ...

    async def list_for_analyses(self, analysis_ids: Sequence[str]) -> list[DocumentCard]:
        """The cards of these analyses, in the order asked; an analysis
        without a card is absent."""
        ...

    async def list_missing(self, analysis_ids: Sequence[str], builder_version: int) -> list[str]:
        """Those of these analyses that have no card built by this version of
        the rule, in the order asked."""
        ...


class AnalysisCompletionListener(Protocol):
    """Told when an analysis has completed and is its document's current one (#486)."""

    async def on_analysis_completed(self, analysis_id: str) -> None: ...
