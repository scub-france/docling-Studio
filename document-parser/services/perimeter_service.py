"""The perimeter of a chat conversation, read in the library (#487, #488).

Resolved once per question, before its turn exists: a perimeter with nothing
to read refuses the question, it never makes a turn that fails at once. What
is resolved is what the turn keeps: the documents it may read, and the
snapshot it shows.

A document can be read once its current analysis has a card that holds at
least one section (`domain.document_card`). One whose card is not built yet
is counted as preparing, and whoever finds some asks for them to be built.
One document asked for by name is read whether or not it has a card.

The same reading serves the menu a perimeter is chosen from (`search`): what
it offers is what a question could be asked over.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.chat import PerimeterEmptyError
from domain.document_card import CARD_BUILDER_VERSION
from domain.perimeter import (
    PerimeterDocument,
    PerimeterMenu,
    PerimeterScope,
    PerimeterSnapshot,
    TagChoice,
)
from domain.tags import fold_text

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from domain.document_card import DocumentCard
    from domain.models import Document
    from domain.perimeter import Perimeter
    from domain.ports import (
        CurrentAnalysisReader,
        DocumentCardRepository,
        DocumentRepository,
        TagRepository,
    )

# Tags, and documents, the menu offers at most.
MENU_LIMIT = 8
# Documents read from the library per query.
_PAGE = 200


@dataclass(frozen=True)
class _Shelf:
    """Some documents of the library, as a question finds them."""

    # Those that can be read, by title.
    readable: tuple[PerimeterDocument, ...] = ()
    # How many there are; those with an analysis; and among these, those
    # whose card is not built.
    total: int = 0
    analysed: int = 0
    preparing: int = 0

    def join(self, other: _Shelf) -> _Shelf:
        return _Shelf(
            readable=tuple(sorted((*self.readable, *other.readable), key=_sort_key)),
            total=self.total + other.total,
            analysed=self.analysed + other.analysed,
            preparing=self.preparing + other.preparing,
        )


def _sort_key(document: PerimeterDocument) -> tuple[str, str]:
    return (fold_text(document.title), document.document_id)


def _describe(document: Document, analysis_id: str, card: DocumentCard | None) -> PerimeterDocument:
    return PerimeterDocument(
        document_id=document.id,
        analysis_id=analysis_id,
        title=card.title if card else document.filename,
        filename=document.filename,
        page_count=document.page_count or (card.page_count if card else None),
        card=card,
    )


class PerimeterService:
    def __init__(
        self,
        *,
        documents: DocumentRepository,
        current_analysis: CurrentAnalysisReader,
        tags: TagRepository,
        cards: DocumentCardRepository,
        prepare_cards: Callable[[Collection[str]], int],
    ) -> None:
        self._documents = documents
        self._current = current_analysis
        self._tags = tags
        self._cards = cards
        # Asks for the cards that are missing to be built, without waiting:
        # how many of them are being built.
        self._prepare_cards = prepare_cards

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
        if perimeter.document_id is not None:
            return await self._resolve_document(perimeter.document_id)
        label = ""
        if perimeter.tag_key is None:
            shelf = await self._read_library()
        else:
            label = await self._tags.find_label(perimeter.tag_key) or ""
            if not label:
                raise PerimeterEmptyError("tag_gone", "No document carries this tag any more")
            tagged = await self._tags.list_document_ids(perimeter.tag_key)
            shelf = await self._read(list((await self._documents.find_by_ids(tagged)).values()))
        if not shelf.readable:
            raise _refuse(shelf)
        return PerimeterScope(
            snapshot=PerimeterSnapshot(
                kind=perimeter.kind,
                label=label,
                size=len(shelf.readable),
                preparing=shelf.preparing,
            ),
            documents=shelf.readable,
        )

    async def search(self, text: str) -> PerimeterMenu:
        """The perimeters a reader may choose for the text typed: the
        library, the tags whose label holds it and the readable documents
        whose title or file name holds it, `MENU_LIMIT` of each at most."""
        needle = fold_text(text)
        shelf = await self._read_library()
        return PerimeterMenu(
            library=PerimeterSnapshot(
                kind="library", label="", size=len(shelf.readable), preparing=shelf.preparing
            ),
            tags=await self._offer_tags(needle, shelf),
            documents=tuple(
                document
                for document in shelf.readable
                if needle in fold_text(document.title) or needle in fold_text(document.filename)
            )[:MENU_LIMIT],
        )

    async def _offer_tags(self, needle: str, shelf: _Shelf) -> tuple[TagChoice, ...]:
        """The tags whose label holds `needle`, each with how many of the
        documents carrying it can be read."""
        readable = {document.document_id for document in shelf.readable}
        counted = await self._tags.list_with_counts()
        offered = [c.tag for c in counted if needle in c.tag.key][:MENU_LIMIT]
        return tuple(
            [
                TagChoice(
                    tag, len(readable.intersection(await self._tags.list_document_ids(tag.key)))
                )
                for tag in offered
            ]
        )

    async def _resolve_document(self, document_id: str) -> PerimeterScope:
        document = await self._documents.find_by_id(document_id)
        if document is None:
            raise PerimeterEmptyError("document_gone", "This document no longer exists")
        current = await self._current.find_current_parse_ids([document.id])
        if document.id not in current:
            raise PerimeterEmptyError("none_analysed", "This document has no analysis to read")
        cards = await self._cards.list_for_analyses([current[document.id]])
        return PerimeterScope(
            snapshot=PerimeterSnapshot(kind="document", label=document.filename, size=1),
            documents=(_describe(document, current[document.id], cards[0] if cards else None),),
        )

    async def _read_library(self) -> _Shelf:
        shelf = _Shelf()
        offset = 0
        while documents := await self._documents.find_all(limit=_PAGE, offset=offset):
            offset += len(documents)
            shelf = shelf.join(await self._read(documents))
        return shelf

    async def _read(self, documents: Sequence[Document]) -> _Shelf:
        """Which of these documents can be read: those whose current
        analysis has a card of this version of the rule, with a section."""
        current = await self._current.find_current_parse_ids([doc.id for doc in documents])
        analysis_ids = list(current.values())
        missing = set(await self._cards.list_missing(analysis_ids, CARD_BUILDER_VERSION))
        cards = {
            card.document_id: card
            for card in await self._cards.list_for_analyses(analysis_ids)
            if card.analysis_id not in missing and card.section_count
        }
        preparing = self._prepare_cards(missing) if missing else 0
        readable = (
            _describe(document, current[document.id], cards[document.id])
            for document in documents
            if document.id in cards
        )
        return _Shelf(
            readable=tuple(sorted(readable, key=_sort_key)),
            total=len(documents),
            analysed=len(current),
            preparing=preparing,
        )


def _refuse(shelf: _Shelf) -> PerimeterEmptyError:
    """Why a perimeter gives a question nothing to read."""
    if shelf.preparing:
        return PerimeterEmptyError(
            "preparing", "The documents of this perimeter are not ready to be chosen from"
        )
    if shelf.total:
        return PerimeterEmptyError(
            "none_analysed", "No document of this perimeter has an analysis that can be read"
        )
    return PerimeterEmptyError("no_document", "This perimeter holds no document")
