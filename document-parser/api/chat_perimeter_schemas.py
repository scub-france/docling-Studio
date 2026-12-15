"""Wire models of the perimeter menu of Chat (#488,
docs/design/chat-tab.md §9.2): what a conversation can be asked over."""

from __future__ import annotations

from typing import TYPE_CHECKING

from api.schemas import _CamelModel

if TYPE_CHECKING:
    from domain.perimeter import PerimeterMenu


class LibraryChoiceResponse(_CamelModel):
    # Documents that can be read, and those whose card is still being built.
    size: int
    preparing: int


class TagChoiceResponse(_CamelModel):
    # What a tag perimeter names its tag by.
    key: str
    label: str
    # Documents carrying the tag that can be read.
    size: int


class DocumentChoiceResponse(_CamelModel):
    document_id: str
    title: str
    filename: str
    page_count: int | None


class PerimeterMenuResponse(_CamelModel):
    library: LibraryChoiceResponse
    tags: list[TagChoiceResponse]
    documents: list[DocumentChoiceResponse]

    @classmethod
    def from_menu(cls, menu: PerimeterMenu) -> PerimeterMenuResponse:
        return cls(
            library=LibraryChoiceResponse(size=menu.library.size, preparing=menu.library.preparing),
            tags=[
                TagChoiceResponse(key=choice.tag.key, label=choice.tag.label, size=choice.size)
                for choice in menu.tags
            ],
            documents=[
                DocumentChoiceResponse(
                    document_id=document.document_id,
                    title=document.title,
                    filename=document.filename,
                    page_count=document.page_count,
                )
                for document in menu.documents
            ],
        )
