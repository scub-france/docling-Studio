"""Tags on documents (#485): put one on several documents, take it off, list them."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from domain.tags import Tag, normalise_tag
from services.errors import ServiceError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.ports import DocumentRepository, TagRepository
    from domain.tags import TagCount


class UnknownDocumentError(ServiceError):
    """A document named in the request does not exist."""

    http_status = 422


class TagService:
    def __init__(self, *, tag_repo: TagRepository, document_repo: DocumentRepository) -> None:
        self._tags = tag_repo
        self._documents = document_repo
        # Reading the label a tag already has and writing it are two steps:
        # one writer at a time, so two first uses of a tag agree on its label.
        self._writing = asyncio.Lock()

    async def tag_documents(self, document_ids: Sequence[str], text: str) -> None:
        """Put the tag on each document. The tag keeps the label it already
        has; documents that carry it are left as they are."""
        tag = normalise_tag(text)
        ids = await self._check_documents(document_ids)
        async with self._writing:
            label = await self._tags.find_label(tag.key)
            await self._tags.add(ids, Tag(key=tag.key, label=label or tag.label))

    async def untag_documents(self, document_ids: Sequence[str], text: str) -> None:
        """Take the tag off each document; those without it are left as they are."""
        tag = normalise_tag(text)
        ids = await self._check_documents(document_ids)
        await self._tags.remove(ids, tag.key)

    async def list_tags(self) -> list[TagCount]:
        """Every tag a document carries, with how many do."""
        return await self._tags.list_with_counts()

    async def list_labels(self, document_ids: Sequence[str]) -> dict[str, tuple[str, ...]]:
        """The labels each document carries; absent when it carries none."""
        return await self._tags.list_for_documents(document_ids)

    async def _check_documents(self, document_ids: Sequence[str]) -> list[str]:
        """The ids, each once, or a refusal when one names no document."""
        ids = list(dict.fromkeys(document_ids))
        known = await self._documents.find_by_ids(ids)
        unknown = [document_id for document_id in ids if document_id not in known]
        if unknown:
            raise UnknownDocumentError(f"Unknown document: {', '.join(unknown)}")
        return ids
