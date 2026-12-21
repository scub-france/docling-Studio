"""Document service — file upload, storage, and lookup."""

from __future__ import annotations

import asyncio
import io
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.access_context import current_access_scope
from domain.authorization import Action, AuthorizationError, Resource
from domain.models import Document, get_utc_now
from domain.value_objects import DocumentVisibility, WorkspaceRole, WorkspaceVisibility
from services.errors import ServiceError

if TYPE_CHECKING:
    from datetime import datetime
    from typing import BinaryIO

    from domain.ports import (
        AnalysisRepository,
        DocumentFileStore,
        DocumentRepository,
        DocumentStoreLinkRepository,
        OrgMemberRepository,
        PdfInspector,
        StoreRepository,
        WorkspaceRepository,
    )
    from domain.value_objects import DocumentStoreLinkState


# PDF magic bytes: %PDF
_PDF_MAGIC = b"%PDF"
_VALID_VISIBILITIES: frozenset[str] = frozenset(
    {DocumentVisibility.ORG.value, DocumentVisibility.PRIVATE.value}
)


class UploadRefusedError(ServiceError):
    """An upload over the size or page limit, or one that is not a PDF."""

    http_status = 400


class DocumentWorkspaceNotFoundError(ServiceError):
    """The target workspace does not exist or is not visible to the caller."""

    http_status = 404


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
        workspace_repo: WorkspaceRepository | None = None,
        org_member_repo: OrgMemberRepository | None = None,
    ):
        self._document_repo = document_repo
        self._analysis_repo = analysis_repo
        self._link_repo = link_repo
        self._store_repo = store_repo
        self._pdf_inspector = pdf_inspector
        self._file_store = file_store
        self._workspace_repo = workspace_repo
        self._org_member_repo = org_member_repo
        self._config = config

    @property
    def max_file_size(self) -> int:
        return self._config.max_file_size_bytes

    @property
    def max_file_size_mb(self) -> int:
        return self._config.max_file_size_mb

    async def _validate_target_workspace(
        self, workspace_id: str, *, is_sample: bool = False
    ) -> None:
        if self._workspace_repo is None:
            return
        ws = await self._workspace_repo.find_by_id(workspace_id)
        if ws is None:
            raise DocumentWorkspaceNotFoundError("Workspace not found")
        if is_sample and ws.visibility == WorkspaceVisibility.RESTRICTED.value:
            raise UploadRefusedError(
                "The shared sample document cannot be assigned to a restricted workspace."
            )
        scope = current_access_scope()
        if scope is None or scope.auth_mode == "disabled":
            return
        if scope.api_key_id is not None:
            if scope.workspace_id is not None and scope.workspace_id != workspace_id:
                raise AuthorizationError("API key is pinned to a different workspace.")
            if not scope.can(Action.WRITE, Resource.DOCUMENT):
                raise AuthorizationError("API key lacks write permission.")
            return
        if scope.can(Action.MANAGE, Resource.ORG) or scope.can(Action.MANAGE, Resource.PLATFORM):
            return
        member_role = await self._workspace_repo.find_member_role_for_current_user(workspace_id)
        is_ws_admin = (ws.created_by_user_id == scope.user_id) or (
            member_role == WorkspaceRole.ADMIN.value
        )
        can_write_ws = (
            is_ws_admin
            or member_role == WorkspaceRole.EDITOR.value
            or (
                ws.visibility == WorkspaceVisibility.ORG.value
                and scope.can(Action.WRITE, Resource.DOCUMENT)
            )
        )
        if not can_write_ws:
            raise AuthorizationError("You do not have write access to this workspace.")

    async def upload(
        self,
        filename: str,
        content_type: str,
        content: BinaryIO,
        *,
        visibility: str = DocumentVisibility.ORG.value,
        workspace_id: str | None = None,
    ) -> Document:
        """Save uploaded file to disk and persist metadata.

        `content` is a seekable file, copied to the file store without ever
        being read whole into memory. Reading it, writing it and counting its
        pages (a poppler subprocess behind the inspector) all block: they run
        together in a worker thread, so the event loop stays free.
        """
        if visibility not in _VALID_VISIBILITIES:
            raise UploadRefusedError(f"Invalid visibility: {visibility!r}")

        scope = current_access_scope()
        clean_ws = workspace_id.strip() if workspace_id and workspace_id.strip() else None
        effective_ws = (
            clean_ws
            if clean_ws is not None
            else (scope.workspace_id if scope is not None else None)
        )
        if (
            scope is not None
            and scope.workspace_id is not None
            and effective_ws != scope.workspace_id
        ):
            raise AuthorizationError("Cannot upload outside the pinned workspace.")
        if effective_ws is not None:
            await self._validate_target_workspace(effective_ws, is_sample=False)

        storage_path, file_size, page_count = await asyncio.to_thread(
            self._check_save_and_count, content
        )

        await self._check_page_count(storage_path, page_count)

        return await self._insert(
            Document(
                filename=filename,
                content_type=content_type,
                file_size=file_size,
                page_count=page_count,
                storage_path=storage_path,
                org_id=scope.org_id if scope is not None else "default",
                created_by_user_id=scope.user_id if scope is not None else "system",
                visibility=visibility,
                workspace_id=effective_ws,
            )
        )

    async def add_sample(self, filename: str, content: BinaryIO) -> Document:
        """Store the sample document shipped with the application (#458).

        Not an upload: the size and page limits bound what users send and
        what gets converted, and the sample is neither.
        """
        storage_path, file_size, page_count = await asyncio.to_thread(self._save_and_count, content)
        return await self._insert(
            Document(
                filename=filename,
                content_type="application/pdf",
                file_size=file_size,
                page_count=page_count,
                storage_path=storage_path,
                is_sample=True,
            )
        )

    async def find_sample(self) -> Document | None:
        """The sample document, or None while it has not been opened."""
        return await self._document_repo.find_sample()

    async def _insert(self, doc: Document) -> Document:
        try:
            await self._document_repo.insert(doc)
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

    async def find_all(self, *, workspace_id: str | None = None) -> list[Document]:
        """Return all documents, newest first, optionally filtered by workspace."""
        if workspace_id is not None:
            return await self._document_repo.find_all(workspace_id=workspace_id)
        return await self._document_repo.find_all()

    async def find_by_id(self, doc_id: str) -> Document | None:
        """Find a document by its ID, or return None."""
        return await self._document_repo.find_by_id(doc_id)

    async def find_with_store_links(
        self, doc_id: str
    ) -> tuple[Document, list[DocumentStoreLinkView]] | None:
        """A document with its per-store links, or None when it does not exist.

        Each link carries the store slug, the frontend's stable identity for a
        store, rather than the opaque store_id. No links gives an empty list.
        """
        doc = await self._document_repo.find_by_id(doc_id)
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

    async def update_visibility(self, doc_id: str, visibility: str) -> Document | None:
        """Change a document's visibility (`org` or `private`), enforcing ownership."""
        if visibility not in _VALID_VISIBILITIES:
            raise UploadRefusedError(f"Invalid visibility: {visibility!r}")

        doc = await self._document_repo.find_by_id(doc_id)
        if doc is None:
            return None

        scope = current_access_scope()
        if scope is not None and not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner or an organization administrator can change document visibility."
            )

        if doc.is_sample and visibility != DocumentVisibility.ORG.value:
            raise UploadRefusedError("The shared sample document cannot be made private.")

        return await self._document_repo.update_visibility(doc_id, visibility)

    async def update_access(
        self,
        doc_id: str,
        *,
        visibility: str | None = None,
        workspace_id: str | None = None,
        update_workspace: bool = False,
    ) -> Document | None:
        """Partially update a document's visibility and/or workspace assignment."""
        if visibility is not None and visibility not in _VALID_VISIBILITIES:
            raise UploadRefusedError(f"Invalid visibility: {visibility!r}")

        doc = await self._document_repo.find_by_id(doc_id)
        if doc is None:
            return None

        scope = current_access_scope()
        if scope is not None and not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner, workspace administrator, or organization administrator "
                "can change document access."
            )

        if doc.is_sample and visibility is not None and visibility != DocumentVisibility.ORG.value:
            raise UploadRefusedError("The shared sample document cannot be made private.")

        clean_ws = workspace_id.strip() if workspace_id and workspace_id.strip() else None
        if update_workspace and clean_ws is not None:
            await self._validate_target_workspace(clean_ws, is_sample=doc.is_sample)

        return await self._document_repo.update_access(
            doc_id,
            visibility=visibility,
            workspace_id=clean_ws,
            update_workspace=update_workspace,
        )

    async def transfer_owner(self, doc_id: str, owner_user_id: str) -> Document | None:
        """Transfer document ownership to another member of the active organization.

        Allowed strictly for the current document owner or a same-org administrator.
        """
        doc = await self._document_repo.find_by_id(doc_id)
        if doc is None:
            return None

        scope = current_access_scope()
        if scope is not None and not scope.can_transfer_ownership(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner or an organization administrator can transfer "
                "document ownership."
            )

        if doc.is_sample:
            raise UploadRefusedError("The shared sample document cannot change ownership.")

        clean_owner = owner_user_id.strip()
        if not clean_owner:
            raise UploadRefusedError("ownerUserId must not be empty")

        if self._org_member_repo is None:
            raise UploadRefusedError("Organization member directory is not available.")

        target_member = await self._org_member_repo.find_by_user_id(clean_owner)
        if target_member is None:
            raise UploadRefusedError(
                "Target owner must be an existing member of this organization."
            )

        return await self._document_repo.update_owner(doc_id, clean_owner)

    async def list_trash(self) -> list[Document]:
        """Return soft-deleted documents in Trash visible to the caller (owner or org admin)."""
        return await self._document_repo.find_trash()

    async def soft_delete(self, doc_id: str) -> bool:
        """Move an active document to Trash without removing its file or analyses."""
        doc = await self._document_repo.find_by_id(doc_id)
        if not doc:
            return False

        scope = current_access_scope()
        if scope is not None and not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner or an organization administrator can delete this document."
            )

        deleted_by = scope.user_id if scope is not None else "system"
        return await self._document_repo.soft_delete(
            doc_id,
            deleted_at=get_utc_now(),
            deleted_by_user_id=deleted_by,
        )

    async def restore(self, doc_id: str) -> Document | None:
        """Restore a soft-deleted document from Trash."""
        doc = await self._document_repo.find_by_id_including_deleted(doc_id)
        if doc is None or doc.deleted_at is None:
            return None

        scope = current_access_scope()
        if scope is not None and not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner or an organization administrator can restore this document."
            )

        return await self._document_repo.restore(doc_id)

    async def delete(self, doc_id: str, *, include_deleted: bool = False) -> bool:
        """Permanently delete document file, associated analyses, and database record."""
        doc = (
            await self._document_repo.find_by_id_including_deleted(doc_id)
            if include_deleted
            else await self._document_repo.find_by_id(doc_id)
        )
        if not doc:
            return False

        scope = current_access_scope()
        if scope is not None and not scope.can_manage_owned(doc.created_by_user_id):
            raise AuthorizationError(
                "Only the document owner or an organization administrator can delete this document."
            )

        # Delete associated analyses first (cascade)
        await self._analysis_repo.delete_by_document(doc_id)

        # Delete file from disk (the store only deletes inside the upload dir)
        self._file_store.delete(doc.storage_path)

        return await self._document_repo.delete(doc_id)

    def _check_save_and_count(self, content: BinaryIO) -> tuple[str, int, int | None]:
        """Validate the upload, write it to disk, and return where, with its
        size and page count. Blocks: run it through `asyncio.to_thread`."""
        self._check_upload(content)
        return self._save_and_count(content)

    def _save_and_count(self, content: BinaryIO) -> tuple[str, int, int | None]:
        """Write a PDF to disk and return where, with its size and page count."""
        content.seek(0, io.SEEK_END)
        file_size = content.tell()
        content.seek(0)
        # Stored under a generated name, whatever the document is called.
        storage_path = self._file_store.save(f"{uuid.uuid4()}.pdf", content)
        return storage_path, file_size, self._pdf_inspector.count_uploaded_pages(storage_path)
