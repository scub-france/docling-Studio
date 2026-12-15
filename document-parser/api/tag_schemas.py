"""Request and response models of the tag routes (#485)."""

from __future__ import annotations

from pydantic import Field

from api.schemas import _CamelModel


class TagResponse(_CamelModel):
    """A tag documents carry, and how many do."""

    key: str
    label: str
    count: int


class TagDocumentsRequest(_CamelModel):
    """The documents a tag is put on, or taken off."""

    document_ids: list[str] = Field(min_length=1)
    tag: str
