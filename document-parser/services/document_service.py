"""Document service — file upload, storage, and lookup."""

from __future__ import annotations

import asyncio
import io
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.models import Document
from services.errors import ServiceError

if TYPE_CHECKING:
    from datetime import datetime
    from typing import BinaryIO

    from domain.authorization import AccessScope
    from domain.ports import (
        AnalysisRepository,
        DocumentFileStore,
        DocumentRepository,
        DocumentStoreLinkRepository,
        PdfInspector,
        StoreRepository,
    )
    from domain.value_objects import DocumentStoreLinkState


# PDF magic bytes: %PDF
_PDF_MAGIC = b"%PDF"


class UploadRefusedError(ServiceError):
    """An upload over the size or page limit, or one that is not a PDF."""

    http_status = 400


@dataclass
class DocumentConfig:
    """Configuration values needed by DocumentService, extracted from settings."""

    max_file_size_mb: int = 0
    max_page_count: int = 0

    @property
    def max_file_size_bytes(self) -> int:
        """The upload ceiling in bytes, 0 when there is none."""
        return self.max_file_size_mb * 1024 * 1024 if self.max_file_size_mb > 0 else 0


@dataclass(frozen=True)
class DocumentStoreLinkView:
    """A document's link to one store, named by the store's slug (#283)."""

    store: str
    state: DocumentStoreLinkState
    last_push_at: datetime | None


class DocumentService:
    """Orchestrates document upload, storage, and lookup."""

    def __init__(
        self,
        document_repo: DocumentRepository,
        analysis_repo: AnalysisRepository,
        config: DocumentConfig,
        *,
        link_repo: DocumentStoreLinkRepository,
        store_repo: StoreRepository,
        pdf_inspector: PdfInspector,
        file_store: DocumentFileStore,
    ):
        self._document_repo = document_repo
        self._analysis_repo = analysis_repo
        self._link_repo = link_repo
        self._store_repo = store_repo
        self._pdf_inspector = pdf_inspector
        self._file_store = file_store
        self._config = config

    @property
    def max_file_size(self) -> int:
        return self._config.max_file_size_bytes

    @property
    def max_file_size_mb(self) -> int:
        return self._config.max_file_size_mb

    async def upload(
        self,
        filename: str,
        content_type: str,
        content: BinaryIO,
        *,
        scope: AccessScope,
    ) -> Document:
        """Save uploaded file to disk and persist metadata.

        `content` is a seekable file, copied to the file store without ever
        being read whole into memory. Reading it, writing it and counting its
        pages (a poppler subprocess behind the inspector) all block: they run
        together in a worker thread, so the event loop stays free.
        """
        storage_path, file_size, page_count = await asyncio.to_thread(
            self._check_save_and_count, content, scope.org_id
        )

        await self._check_page_count(storage_path, page_count)

        return await self._insert(
            Document(
                filename=filename,
                content_type=content_type,
                file_size=file_size,
                page_count=page_count,
                storage_path=storage_path,
                org_id=scope.org_id,
                created_by_user_id=scope.user_id,
            ),
            scope=scope,
        )

    async def add_sample(self, filename: str, content: BinaryIO, *, scope: AccessScope) -> Document:
        """Store the sample document shipped with the application (#458).

        Not an upload: the size and page limits bound what users send and
        what gets converted, and the sample is neither.
        """
        storage_path, file_size, page_count = await asyncio.to_thread(
            self._save_and_count, content, scope.org_id
        )
        return await self._insert(
            Document(
                filename=filename,
                content_type="application/pdf",
                file_size=file_size,
                page_count=page_count,
                storage_path=storage_path,
                is_sample=True,
                org_id=scope.org_id,
                created_by_user_id=scope.user_id,
            ),
            scope=scope,
        )

    async def find_sample(self, *, scope: AccessScope) -> Document | None:
        """The sample document, or None while it has not been opened."""
        return await self._document_repo.find_sample(scope=scope)

    async def _insert(self, doc: Document, *, scope: AccessScope) -> Document:
        try:
            await self._document_repo.insert(doc, scope=scope)
        except Exception:
            # Without its row, nothing would ever reach or delete the file.
            await asyncio.to_thread(self._file_store.discard, doc.storage_path)
            raise
        return doc

    def _check_upload(self, content: BinaryIO) -> int:
        """Refuse a file over the size limit or one that is not a PDF.

        Returns the size, and leaves `content` at its start.
        """
        content.seek(0, io.SEEK_END)
        file_size = content.tell()
        max_bytes = self._config.max_file_size_bytes
        if max_bytes > 0 and file_size > max_bytes:
            raise UploadRefusedError(f"File too large (max {self._config.max_file_size_mb} MB)")

        content.seek(0)
        if content.read(len(_PDF_MAGIC)) != _PDF_MAGIC:
            raise UploadRefusedError("Invalid file: not a PDF document")
        content.seek(0)
        return file_size

    async def _check_page_count(self, storage_path: str, page_count: int | None) -> None:
        """Refuse a PDF over the page limit, discarding the file already written."""
        if (
            self._config.max_page_count > 0
            and page_count is not None
            and page_count > self._config.max_page_count
        ):
            await asyncio.to_thread(self._file_store.discard, storage_path)
            raise UploadRefusedError(
                f"Too many pages ({page_count}). Maximum allowed: {self._config.max_page_count}"
            )

    async def find_all(self, *, scope: AccessScope) -> list[Document]:
        """Return all documents, newest first."""
        return await self._document_repo.find_all(scope=scope)

    async def find_by_id(self, doc_id: str, *, scope: AccessScope) -> Document | None:
        """Find a document by its ID, or return None."""
        return await self._document_repo.find_by_id(doc_id, scope=scope)

    async def find_with_store_links(
        self, doc_id: str, *, scope: AccessScope
    ) -> tuple[Document, list[DocumentStoreLinkView]] | None:
        """A document with its per-store links, or None when it does not exist.

        Each link carries the store slug, the frontend's stable identity for a
        store, rather than the opaque store_id. No links gives an empty list.
        """
        doc = await self._document_repo.find_by_id(doc_id, scope=scope)
        if not doc:
            return None
        links = await self._link_repo.find_for_document(doc_id)
        if not links:
            return doc, []
        # Store rows are O(1-10) in practice: one `find_all` resolves every slug.
        stores = await self._store_repo.find_all()
        slug_by_id = {s.id: s.slug for s in stores}
        return doc, [
            DocumentStoreLinkView(
                store=slug_by_id.get(link.store_id, link.store_id),
                state=link.state,
                last_push_at=link.last_push_at,
            )
            for link in links
        ]

    async def delete(self, doc_id: str, *, scope: AccessScope) -> bool:
        """Delete document file, associated analyses, and database record."""
        doc = await self._document_repo.find_by_id(doc_id, scope=scope)
        if not doc:
            return False

        # Delete associated analyses first (cascade)
        await self._analysis_repo.delete_by_document(doc_id, scope=scope)

        # Delete file from disk (the store only deletes inside the org's upload dir)
        self._file_store.delete(doc.storage_path, org_id=scope.org_id)

        return await self._document_repo.delete(doc_id, scope=scope)

    def _check_save_and_count(
        self, content: BinaryIO, org_id: str = "default"
    ) -> tuple[str, int, int | None]:
        """Validate the upload, write it to disk, and return where, with its
        size and page count. Blocks: run it through `asyncio.to_thread`."""
        self._check_upload(content)
        return self._save_and_count(content, org_id)

    def _save_and_count(
        self, content: BinaryIO, org_id: str = "default"
    ) -> tuple[str, int, int | None]:
        """Write a PDF to disk and return where, with its size and page count."""
        content.seek(0, io.SEEK_END)
        file_size = content.tell()
        content.seek(0)
        # Stored under a generated name inside the tenant's upload dir.
        storage_path = self._file_store.save(f"{uuid.uuid4()}.pdf", content, org_id=org_id)
        return storage_path, file_size, self._pdf_inspector.count_uploaded_pages(storage_path)
