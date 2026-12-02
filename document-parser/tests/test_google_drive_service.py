"""Comprehensive unit tests for `GoogleDriveService`.

Covers per-user OAuth state sealing & cross-tenant/cross-user CSRF rejection,
automatic access-token refresh, folder listing with `.docling.json` sister
pairing, zero-copy direct-to-analysis open (verifying zero PDF downloads,
MD5 cache reuse, MD5 invalidation re-import, and 409 when sister is absent),
and RFC 9110 byte-range streaming with strict `gdrive://` tenant/user isolation.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from domain.google_drive import (
    DRIVE_FOLDER_MIME_TYPE,
    PDF_MIME_TYPE,
    DriveByteSlice,
    DriveConnection,
    DriveDocumentLink,
    DriveError,
    DriveFileNotFoundError,
    DriveNotConnectedError,
    DriveOAuthError,
    DriveOAuthTokens,
    DriveRawEntry,
    DriveSisterNotFoundError,
    InvalidByteRangeError,
)
from domain.identity import Principal
from domain.models import AnalysisJob, Document
from domain.ports import (
    DriveConnectionRepository,
    DriveDocumentLinkRepository,
    GoogleDriveClient,
    SecretBox,
)
from domain.value_objects import ConversionResult, DocumentLifecycleState, PageDetail
from infra.secrets import FernetBox, generate_key
from services.analysis_service import AnalysisService, InvalidDoclingDocumentError
from services.google_drive_service import GoogleDriveService

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domain.value_objects import ConversionOptions


# ---------------------------------------------------------------------------
# In-memory Hexagonal Port Fakes
# ---------------------------------------------------------------------------


class _ManualClock:
    def __init__(self, initial: datetime | None = None) -> None:
        self.now = initial or datetime(2026, 12, 2, 5, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> datetime:
        self.now = self.now + timedelta(**kwargs)
        return self.now


class _InMemoryConnectionRepo:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], DriveConnection] = {}

    async def get(self, org_id: str, user_id: str) -> DriveConnection | None:
        return self.rows.get((org_id, user_id))

    async def upsert(self, connection: DriveConnection) -> None:
        self.rows[(connection.org_id, connection.user_id)] = connection

    async def delete(self, org_id: str, user_id: str) -> bool:
        return self.rows.pop((org_id, user_id), None) is not None


class _InMemoryLinkRepo:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str], DriveDocumentLink] = {}

    async def get(self, org_id: str, user_id: str, drive_file_id: str) -> DriveDocumentLink | None:
        return self.rows.get((org_id, user_id, drive_file_id))

    async def list_for_files(
        self,
        org_id: str,
        user_id: str,
        drive_file_ids: Sequence[str],
    ) -> dict[str, DriveDocumentLink]:
        result: dict[str, DriveDocumentLink] = {}
        for file_id in drive_file_ids:
            link = self.rows.get((org_id, user_id, file_id))
            if link is not None:
                result[file_id] = link
        return result

    async def find_by_document_id(self, document_id: str) -> DriveDocumentLink | None:
        for link in self.rows.values():
            if link.document_id == document_id:
                return link
        return None

    async def upsert(self, link: DriveDocumentLink) -> None:
        self.rows[(link.org_id, link.user_id, link.drive_file_id)] = link

    async def delete_by_document_id(self, document_id: str) -> bool:
        to_remove = [k for k, v in self.rows.items() if v.document_id == document_id]
        for key in to_remove:
            del self.rows[key]
        return bool(to_remove)


class _InMemoryDocumentRepo:
    def __init__(self) -> None:
        self.docs: dict[str, Document] = {}

    async def insert(self, doc: Document) -> None:
        self.docs[doc.id] = replace(doc)

    async def find_all(
        self, *, limit: int = 200, offset: int = 0, filename_like: str | None = None
    ) -> list[Document]:
        items = list(self.docs.values())
        if filename_like:
            items = [d for d in items if filename_like.lower() in d.filename.lower()]
        return items[offset : offset + limit]

    async def find_by_id(self, doc_id: str) -> Document | None:
        doc = self.docs.get(doc_id)
        return replace(doc) if doc is not None else None

    async def find_by_ids(self, doc_ids: list[str]) -> dict[str, Document]:
        return {doc_id: replace(self.docs[doc_id]) for doc_id in doc_ids if doc_id in self.docs}

    async def update_page_count(self, doc_id: str, page_count: int) -> None:
        if doc_id in self.docs:
            self.docs[doc_id].page_count = page_count

    async def update_lifecycle(
        self,
        doc_id: str,
        state: DocumentLifecycleState,
        at: datetime,
    ) -> None:
        if doc_id in self.docs:
            self.docs[doc_id].lifecycle_state = state
            self.docs[doc_id].lifecycle_state_at = at

    async def delete(self, doc_id: str) -> bool:
        return self.docs.pop(doc_id, None) is not None


class _InMemoryAnalysisRepo:
    def __init__(self) -> None:
        self.jobs: dict[str, AnalysisJob] = {}
        self.active_by_doc: dict[str, str] = {}

    async def insert(self, job: AnalysisJob) -> None:
        self.jobs[job.id] = replace(job)

    async def find_all(self, *, limit: int = 200, offset: int = 0) -> list[AnalysisJob]:
        return list(self.jobs.values())[offset : offset + limit]

    async def find_all_summaries(self, *, limit: int = 200, offset: int = 0) -> list[AnalysisJob]:
        return await self.find_all(limit=limit, offset=offset)

    async def find_summaries_by_document(self, document_id: str) -> list[AnalysisJob]:
        return [j for j in self.jobs.values() if j.document_id == document_id]

    async def find_by_id(self, job_id: str) -> AnalysisJob | None:
        job = self.jobs.get(job_id)
        return replace(job) if job is not None else None

    async def find_by_document(
        self, document_id: str, *, limit: int = 200, offset: int = 0
    ) -> list[AnalysisJob]:
        items = [j for j in self.jobs.values() if j.document_id == document_id]
        return items[offset : offset + limit]

    async def find_latest_parsed_ids(self, document_ids: list[str]) -> dict[str, str]:
        return {d: self.active_by_doc[d] for d in document_ids if d in self.active_by_doc}

    async def find_parsed_document_id(self, job_id: str) -> str | None:
        job = self.jobs.get(job_id)
        return job.document_id if job and job.has_docling_document() else None

    async def find_parsed_ids(self, job_ids: list[str]) -> set[str]:
        return {
            jid for jid in job_ids if jid in self.jobs and self.jobs[jid].has_docling_document()
        }

    async def parse_json(self, job_id: str) -> str | None:
        job = self.jobs.get(job_id)
        return job.document_json if job else None

    async def update_status(self, job: AnalysisJob) -> None:
        self.jobs[job.id] = replace(job)

    async def complete_and_select(self, job: AnalysisJob) -> None:
        self.jobs[job.id] = replace(job)
        self.active_by_doc[job.document_id] = job.id

    async def update_progress(self, job_id: str, current: int, total: int) -> None:
        if job_id in self.jobs:
            self.jobs[job_id].progress_current = current
            self.jobs[job_id].progress_total = total

    async def update_chunks(self, job_id: str, chunks_json: str) -> bool:
        if job_id not in self.jobs:
            return False
        self.jobs[job_id].chunks_json = chunks_json
        return True

    async def delete(self, job_id: str) -> bool:
        return self.jobs.pop(job_id, None) is not None

    async def delete_by_document(self, document_id: str) -> int:
        to_delete = [jid for jid, j in self.jobs.items() if j.document_id == document_id]
        for jid in to_delete:
            del self.jobs[jid]
        self.active_by_doc.pop(document_id, None)
        return len(to_delete)


class _UnusedConverter:
    supports_page_batching = False

    async def convert(
        self,
        file_path: str,
        options: ConversionOptions,
        *,
        page_range: tuple[int, int] | None = None,
    ) -> ConversionResult:
        raise AssertionError("GoogleDriveService must never run OCR/PDF conversion")

    async def merge_batches(self, results: list[ConversionResult]) -> ConversionResult:
        raise AssertionError("GoogleDriveService must never run OCR/PDF conversion")


class _StubDoclingImporter:
    def deserialize(self, document: dict[str, Any]) -> ConversionResult:
        if document.get("invalid"):
            raise ValueError("Malformed DoclingDocument structure")
        pages_dict = document.get("pages", {})
        pages = [
            PageDetail(
                page_number=idx,
                width=612.0,
                height=792.0,
            )
            for idx in range(1, len(pages_dict) + 1)
        ] or [PageDetail(page_number=1, width=612.0, height=792.0)]
        title = document.get("name", "Imported")
        return ConversionResult(
            content_markdown=f"# {title}\n",
            content_html=f"<h1>{title}</h1>",
            pages=pages,
            page_count=len(pages),
            document_json=json.dumps(document),
        )


class _RecordingDriveClient:
    """Controllable in-memory `GoogleDriveClient` recording every call."""

    def __init__(self) -> None:
        self.entries: dict[str, DriveRawEntry] = {}
        self.json_blobs: dict[str, Any] = {}
        self.pdf_bytes: dict[str, bytes] = {}
        self.page_size: int = 100

        self.exchange_tokens = DriveOAuthTokens(
            access_token="access-initial",
            refresh_token="refresh-initial",
            expires_at="2026-12-02T06:00:00Z",
            scopes=("https://www.googleapis.com/auth/drive.readonly",),
            account_email="alice@drive.example",
            account_name="Alice Drive",
        )
        self.refreshed_tokens = DriveOAuthTokens(
            access_token="access-refreshed",
            refresh_token=None,
            expires_at="2026-12-02T08:00:00Z",
            scopes=("https://www.googleapis.com/auth/drive.readonly",),
        )

        self.auth_url_calls: list[dict[str, Any]] = []
        self.exchange_calls: list[dict[str, Any]] = []
        self.refresh_calls: list[str] = []
        self.list_calls: list[tuple[str, str, str | None]] = []
        self.metadata_calls: list[tuple[str, str]] = []
        self.json_read_calls: list[tuple[str, str]] = []
        self.byte_range_calls: list[tuple[str, str, int, int | None]] = []

    def add_folder(
        self,
        folder_id: str,
        name: str,
        *,
        parent_id: str = "root",
        modified_time: str | None = None,
    ) -> DriveRawEntry:
        entry = DriveRawEntry(
            id=folder_id,
            name=name,
            mime_type=DRIVE_FOLDER_MIME_TYPE,
            parent_id=parent_id,
            modified_time=modified_time,
        )
        self.entries[folder_id] = entry
        return entry

    def add_pdf(
        self,
        file_id: str,
        name: str,
        content: bytes = b"%PDF-1.7-0123456789abcdefghijklmnopqrstuvwxyz",
        *,
        parent_id: str = "root",
        md5_checksum: str | None = "pdf-md5-1",
        modified_time: str | None = "2026-12-01T12:00:00Z",
    ) -> DriveRawEntry:
        entry = DriveRawEntry(
            id=file_id,
            name=name,
            mime_type=PDF_MIME_TYPE,
            parent_id=parent_id,
            size_bytes=len(content),
            modified_time=modified_time,
            md5_checksum=md5_checksum,
        )
        self.entries[file_id] = entry
        self.pdf_bytes[file_id] = content
        return entry

    def add_sister(
        self,
        file_id: str,
        name: str,
        docling_dict: Any,
        *,
        parent_id: str = "root",
        md5_checksum: str | None = "sister-md5-1",
        modified_time: str | None = "2026-12-01T12:05:00Z",
    ) -> DriveRawEntry:
        serialized = json.dumps(docling_dict).encode("utf-8")
        entry = DriveRawEntry(
            id=file_id,
            name=name,
            mime_type="application/json",
            parent_id=parent_id,
            size_bytes=len(serialized),
            modified_time=modified_time,
            md5_checksum=md5_checksum,
        )
        self.entries[file_id] = entry
        self.json_blobs[file_id] = docling_dict
        return entry

    def build_authorization_url(
        self,
        *,
        state: str,
        redirect_uri: str,
        code_challenge: str | None = None,
    ) -> str:
        self.auth_url_calls.append(
            {
                "state": state,
                "redirect_uri": redirect_uri,
                "code_challenge": code_challenge,
            }
        )
        return f"https://accounts.google.com/o/oauth2/v2/auth?state={state}&redirect_uri={redirect_uri}"

    async def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str | None = None,
    ) -> DriveOAuthTokens:
        self.exchange_calls.append(
            {"code": code, "redirect_uri": redirect_uri, "code_verifier": code_verifier}
        )
        return self.exchange_tokens

    async def refresh_access_token(self, refresh_token: str) -> DriveOAuthTokens:
        self.refresh_calls.append(refresh_token)
        return self.refreshed_tokens

    async def list_folder_entries(
        self,
        access_token: str,
        *,
        folder_id: str = "root",
        page_token: str | None = None,
    ) -> tuple[list[DriveRawEntry], str | None]:
        self.list_calls.append((access_token, folder_id, page_token))
        if folder_id != "root" and folder_id not in self.entries:
            raise DriveFileNotFoundError(f"Folder not found: {folder_id}")
        children = [e for e in self.entries.values() if e.parent_id == folder_id]
        offset = int(page_token) if page_token is not None else 0
        window = children[offset : offset + self.page_size]
        next_offset = offset + self.page_size
        next_token = str(next_offset) if next_offset < len(children) else None
        return window, next_token

    async def get_entry_metadata(self, access_token: str, file_id: str) -> DriveRawEntry:
        self.metadata_calls.append((access_token, file_id))
        entry = self.entries.get(file_id)
        if entry is None:
            raise DriveFileNotFoundError(f"Drive file not found: {file_id}")
        return entry

    async def read_json_object(self, access_token: str, file_id: str) -> dict[str, Any]:
        self.json_read_calls.append((access_token, file_id))
        if file_id not in self.json_blobs:
            raise DriveFileNotFoundError(f"JSON file not found: {file_id}")
        return self.json_blobs[file_id]

    async def read_byte_range(
        self,
        access_token: str,
        file_id: str,
        *,
        start: int,
        end: int | None = None,
    ) -> DriveByteSlice:
        self.byte_range_calls.append((access_token, file_id, start, end))
        content = self.pdf_bytes.get(file_id)
        if content is None:
            raise DriveFileNotFoundError(f"PDF content not found: {file_id}")
        total = len(content)
        resolved_end = (total - 1) if end is None else min(end, total - 1)
        data = content[start : resolved_end + 1] if total > 0 else b""
        return DriveByteSlice(
            data=data,
            start=start,
            end=max(start, resolved_end),
            total_size=total,
            mime_type=PDF_MIME_TYPE,
            filename="document.pdf",
        )


class _Harness:
    def __init__(self) -> None:
        self.clock = _ManualClock()
        self.secret_box: SecretBox = FernetBox(generate_key())
        self.client = _RecordingDriveClient()
        self.conn_repo = _InMemoryConnectionRepo()
        self.link_repo = _InMemoryLinkRepo()
        self.doc_repo = _InMemoryDocumentRepo()
        self.analysis_repo = _InMemoryAnalysisRepo()
        self.analysis_service = AnalysisService(
            converter=_UnusedConverter(),
            analysis_repo=self.analysis_repo,
            document_repo=self.doc_repo,
            docling_importer=_StubDoclingImporter(),
        )
        self.service = GoogleDriveService(
            drive_client=self.client,
            connection_repo=self.conn_repo,
            link_repo=self.link_repo,
            document_repo=self.doc_repo,
            analysis_repo=self.analysis_repo,
            analysis_importer=self.analysis_service,
            secret_box=self.secret_box,
            state_ttl_seconds=600,
            clock=self.clock,
        )

        assert isinstance(self.client, GoogleDriveClient)
        assert isinstance(self.conn_repo, DriveConnectionRepository)
        assert isinstance(self.link_repo, DriveDocumentLinkRepository)


ALICE = Principal(user_id="alice", org_id="org-alpha", email="alice@alpha.example")
BOB_SAME_ORG = Principal(user_id="bob", org_id="org-alpha", email="bob@alpha.example")
ALICE_OTHER_ORG = Principal(user_id="alice", org_id="org-beta", email="alice@beta.example")


# ---------------------------------------------------------------------------
# 1. OAuth State Sealing, CSRF Binding & Per-User Connection Lifecycle
# ---------------------------------------------------------------------------


class TestOAuthLifecycle:
    def test_create_authorization_url_seals_principal_bound_state_with_nonce(self) -> None:
        h = _Harness()
        url_1, state_1 = h.service.create_authorization_url(
            ALICE,
            redirect_uri="http://localhost:8000/callback",
            code_challenge="pkce-challenge-123",
        )
        _, state_2 = h.service.create_authorization_url(
            ALICE,
            redirect_uri="http://localhost:8000/callback",
        )

        assert state_1 != state_2
        assert state_1 in url_1
        assert h.client.auth_url_calls[0]["code_challenge"] == "pkce-challenge-123"

        payload = json.loads(h.secret_box.open(state_1))
        assert payload["org_id"] == "org-alpha"
        assert payload["user_id"] == "alice"
        assert isinstance(payload["nonce"], str) and len(payload["nonce"]) >= 16
        assert payload["iat"] == int(h.clock.now.timestamp())

    def test_create_authorization_url_rejects_blank_redirect_uri(self) -> None:
        h = _Harness()
        with pytest.raises(DriveOAuthError) as exc_info:
            h.service.create_authorization_url(ALICE, redirect_uri="   ")
        assert exc_info.value.http_status == 400

    @pytest.mark.asyncio
    async def test_connect_with_code_seals_tokens_and_isolates_status_and_disconnect(self) -> None:
        h = _Harness()
        _, state = h.service.create_authorization_url(
            ALICE,
            redirect_uri="http://localhost:8000/callback",
        )

        conn = await h.service.connect_with_code(
            ALICE,
            code="oauth-code-xyz",
            redirect_uri="http://localhost:8000/callback",
            state=state,
            code_verifier="pkce-verifier-123",
        )

        assert conn.org_id == "org-alpha"
        assert conn.user_id == "alice"
        assert conn.account_email == "alice@drive.example"
        assert conn.account_name == "Alice Drive"
        # Ciphertexts never store plaintext tokens directly
        assert conn.sealed_access_token != "access-initial"
        assert conn.sealed_refresh_token is not None
        assert conn.sealed_refresh_token != "refresh-initial"
        assert h.secret_box.open(conn.sealed_access_token) == "access-initial"
        assert h.secret_box.open(conn.sealed_refresh_token) == "refresh-initial"
        assert h.client.exchange_calls[0]["code_verifier"] == "pkce-verifier-123"

        # Tenant & user isolation on status and disconnect
        assert await h.service.get_connection_status(ALICE) == conn
        assert await h.service.get_connection_status(BOB_SAME_ORG) is None
        assert await h.service.get_connection_status(ALICE_OTHER_ORG) is None

        assert await h.service.disconnect(BOB_SAME_ORG) is False
        assert await h.service.get_connection_status(ALICE) is not None
        assert await h.service.disconnect(ALICE) is True
        assert await h.service.get_connection_status(ALICE) is None

    @pytest.mark.asyncio
    async def test_connect_with_code_rejects_cross_user_cross_tenant_tampered_or_expired_state(
        self,
    ) -> None:
        h = _Harness()
        redirect = "http://localhost:8000/callback"
        _, alice_state = h.service.create_authorization_url(ALICE, redirect_uri=redirect)

        # Cross-user within same org
        with pytest.raises(DriveOAuthError, match="does not match"):
            await h.service.connect_with_code(
                BOB_SAME_ORG, code="c1", redirect_uri=redirect, state=alice_state
            )

        # Cross-tenant with identical user_id ("alice" in org-beta)
        with pytest.raises(DriveOAuthError, match="does not match"):
            await h.service.connect_with_code(
                ALICE_OTHER_ORG, code="c1", redirect_uri=redirect, state=alice_state
            )

        # Tampered ciphertext
        tampered = alice_state[:-2] + ("A" if alice_state[-2] != "A" else "B") + alice_state[-1]
        with pytest.raises(DriveOAuthError, match="tampered"):
            await h.service.connect_with_code(
                ALICE, code="c1", redirect_uri=redirect, state=tampered
            )

        # Sealed with a different SecretBox key
        foreign_box = FernetBox(generate_key())
        foreign_state = foreign_box.seal(
            json.dumps(
                {
                    "org_id": ALICE.org_id,
                    "user_id": ALICE.user_id,
                    "nonce": "nonce-1234567890",
                    "iat": int(h.clock.now.timestamp()),
                }
            )
        )
        with pytest.raises(DriveOAuthError):
            await h.service.connect_with_code(
                ALICE, code="c1", redirect_uri=redirect, state=foreign_state
            )

        # Blank state string
        with pytest.raises(DriveOAuthError):
            await h.service.connect_with_code(ALICE, code="c1", redirect_uri=redirect, state="")

        # Expired state after TTL elapses
        h.clock.advance(seconds=601)
        with pytest.raises(DriveOAuthError, match="expired"):
            await h.service.connect_with_code(
                ALICE, code="c1", redirect_uri=redirect, state=alice_state
            )

        # None of the rejected CSRF attempts ever called Google token exchange
        assert h.client.exchange_calls == []

    @pytest.mark.asyncio
    async def test_reconnect_without_new_refresh_token_preserves_existing_refresh_token(
        self,
    ) -> None:
        h = _Harness()
        first = await h.service.connect_fake_default(ALICE)
        assert first.sealed_refresh_token is not None

        h.clock.advance(minutes=5)
        h.client.exchange_tokens = DriveOAuthTokens(
            access_token="access-second",
            refresh_token=None,
            expires_at="2026-12-02T09:00:00Z",
            scopes=("https://www.googleapis.com/auth/drive.readonly",),
            account_email="alice@drive.example",
        )
        second = await h.service.connect_with_code(
            ALICE,
            code="reconsent-code",
            redirect_uri="http://localhost:8000/callback",
        )

        assert h.secret_box.open(second.sealed_access_token) == "access-second"
        assert second.sealed_refresh_token == first.sealed_refresh_token
        assert second.created_at == first.created_at
        assert second.updated_at != first.updated_at


# ---------------------------------------------------------------------------
# 2. Automatic Access-Token Refresh & Unconnected Handling
# ---------------------------------------------------------------------------


class TestTokenLifecycleAndRefresh:
    @pytest.mark.asyncio
    async def test_operations_raise_401_when_not_connected(self) -> None:
        h = _Harness()
        with pytest.raises(DriveNotConnectedError) as exc_info:
            await h.service.list_folder(ALICE)
        assert exc_info.value.http_status == 401

    @pytest.mark.asyncio
    async def test_expired_token_automatically_refreshes_reseals_and_persists(self) -> None:
        h = _Harness()
        h.client.exchange_tokens = DriveOAuthTokens(
            access_token="short-lived-token",
            refresh_token="long-lived-refresh",
            expires_at="2026-12-02T05:10:00Z",
            scopes=("https://www.googleapis.com/auth/drive.readonly",),
            account_email="alice@drive.example",
            account_name="Alice Drive",
        )
        await h.service.connect_fake_default(ALICE)

        # Before expiry: uses initial token without refreshing
        await h.service.list_folder(ALICE)
        assert h.client.refresh_calls == []
        assert h.client.list_calls[-1][0] == "short-lived-token"

        # Advance past expiry: refreshes transparently, updates repo, uses fresh token
        h.clock.advance(minutes=15)
        await h.service.list_folder(ALICE)
        assert h.client.refresh_calls == ["long-lived-refresh"]
        assert h.client.list_calls[-1][0] == "access-refreshed"

        persisted = await h.service.get_connection_status(ALICE)
        assert persisted is not None
        assert persisted.sealed_access_token != "access-refreshed"
        assert h.secret_box.open(persisted.sealed_access_token) == "access-refreshed"
        assert persisted.sealed_refresh_token is not None
        assert h.secret_box.open(persisted.sealed_refresh_token) == "long-lived-refresh"
        assert persisted.token_expires_at == "2026-12-02T08:00:00Z"

    @pytest.mark.asyncio
    async def test_expired_token_without_refresh_token_raises_drive_not_connected(self) -> None:
        h = _Harness()
        h.client.exchange_tokens = DriveOAuthTokens(
            access_token="ephemeral-only",
            refresh_token=None,
            expires_at="2026-12-02T05:05:00Z",
        )
        await h.service.connect_fake_default(ALICE)
        h.clock.advance(minutes=10)

        with pytest.raises(DriveNotConnectedError) as exc_info:
            await h.service.list_folder(ALICE)
        assert exc_info.value.http_status == 401


# ---------------------------------------------------------------------------
# 3. Folder Listing & Sister `.docling.json` Sidecar Pairing
# ---------------------------------------------------------------------------


class TestFolderListingAndSisterPairing:
    @pytest.mark.asyncio
    async def test_list_folder_pairs_sisters_sorts_entries_and_hides_sidecars(self) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)

        # Child folders out of alphabetical order
        h.client.add_folder("dir-z", "Zeta Archive")
        h.client.add_folder("dir-a", "alpha contracts")

        # Paired via primary `<stem>.docling.json`
        h.client.add_pdf("pdf-report", "report.pdf")
        h.client.add_sister(
            "sis-report",
            "report.docling.json",
            {"name": "report", "pages": {"1": {}}},
            md5_checksum="md5-report-sis",
        )

        # Paired via secondary `<name>.docling.json` and case-insensitive `.PDF`
        h.client.add_pdf("pdf-legacy", "Legacy.PDF")
        h.client.add_sister(
            "sis-legacy",
            "legacy.pdf.DOCLING.JSON",
            {"name": "legacy", "pages": {"1": {}}},
            md5_checksum="md5-legacy-sis",
        )

        # Standalone PDF without sister
        h.client.add_pdf("pdf-scan", "scan.pdf")

        # Unrelated non-PDF / orphan sidecar entries must not clutter `pdfs`
        h.client.entries["txt-notes"] = DriveRawEntry(
            id="txt-notes",
            name="notes.txt",
            mime_type="text/plain",
            parent_id="root",
            size_bytes=128,
        )
        h.client.add_sister(
            "sis-orphan",
            "unmatched.docling.json",
            {"name": "orphan", "pages": {"1": {}}},
        )

        listing = await h.service.list_folder(ALICE, folder_id="")
        assert listing.folder_id == "root"
        assert [f.name for f in listing.folders] == ["alpha contracts", "Zeta Archive"]
        assert [p.name for p in listing.pdfs] == ["Legacy.PDF", "report.pdf", "scan.pdf"]

        by_name = {p.name: p for p in listing.pdfs}

        assert by_name["report.pdf"].has_docling_sister is True
        assert by_name["report.pdf"].sister_file is not None
        assert by_name["report.pdf"].sister_file.id == "sis-report"
        assert by_name["report.pdf"].sister_file.md5_checksum == "md5-report-sis"
        assert by_name["report.pdf"].opened_document_id is None

        assert by_name["Legacy.PDF"].has_docling_sister is True
        assert by_name["Legacy.PDF"].sister_file is not None
        assert by_name["Legacy.PDF"].sister_file.id == "sis-legacy"

        assert by_name["scan.pdf"].has_docling_sister is False
        assert by_name["scan.pdf"].sister_file is None

    @pytest.mark.asyncio
    async def test_list_folder_populates_opened_ids_and_drops_deleted_workspace_rows(
        self,
    ) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)
        await h.service.connect_fake_default(BOB_SAME_ORG)

        h.client.add_pdf("pdf-report", "report.pdf")
        h.client.add_sister(
            "sis-report",
            "report.docling.json",
            {"name": "report", "pages": {"1": {}, "2": {}}},
        )

        doc, job, reused = await h.service.open_sister_analysis(ALICE, pdf_file_id="pdf-report")
        assert reused is False

        # Alice sees opened_document_id and opened_analysis_id
        alice_listing = await h.service.list_folder(ALICE)
        assert alice_listing.pdfs[0].opened_document_id == doc.id
        assert alice_listing.pdfs[0].opened_analysis_id == job.id

        # Bob in the same org does NOT see Alice's opened workspace link
        bob_listing = await h.service.list_folder(BOB_SAME_ORG)
        assert bob_listing.pdfs[0].opened_document_id is None
        assert bob_listing.pdfs[0].opened_analysis_id is None

        # Deleting the workspace document clears stale opened IDs on listing
        await h.doc_repo.delete(doc.id)
        after_delete = await h.service.list_folder(ALICE)
        assert after_delete.pdfs[0].opened_document_id is None
        assert after_delete.pdfs[0].opened_analysis_id is None


# ---------------------------------------------------------------------------
# 4. Zero-Copy Direct-to-Analysis Open (`open_sister_analysis`)
# ---------------------------------------------------------------------------


class TestOpenSisterAnalysis:
    @pytest.mark.asyncio
    async def test_open_sister_analysis_zero_pdf_download_cache_hit_and_md5_reimport(
        self,
    ) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)

        h.client.add_folder("folder-q4", "Q4 Reports")
        h.client.add_pdf(
            "pdf-q4",
            "q4-summary.pdf",
            b"%PDF-1.7-large-remote-binary-never-downloaded",
            parent_id="folder-q4",
        )
        h.client.add_sister(
            "sis-q4",
            "q4-summary.docling.json",
            {"name": "Q4 v1", "pages": {"1": {}, "2": {}}},
            parent_id="folder-q4",
            md5_checksum="md5-v1",
        )

        # First open: imports sister JSON, creates gdrive:// virtual Document, ZERO PDF bytes read
        doc_1, job_1, reused_1 = await h.service.open_sister_analysis(ALICE, pdf_file_id="pdf-q4")
        assert reused_1 is False
        assert h.client.byte_range_calls == []
        assert len(h.client.json_read_calls) == 1
        assert doc_1.storage_path == "gdrive://org-alpha/alice/pdf-q4"
        assert doc_1.filename == "q4-summary.pdf"
        assert doc_1.content_type == "application/pdf"
        assert doc_1.file_size == len(b"%PDF-1.7-large-remote-binary-never-downloaded")
        assert doc_1.page_count == 2
        assert doc_1.lifecycle_state == DocumentLifecycleState.PARSED
        assert job_1.document_id == doc_1.id
        assert job_1.has_docling_document()
        assert "Q4 v1" in (job_1.content_markdown or "")

        # Second open with identical sister_md5: reuses existing rows without re-downloading JSON
        doc_2, job_2, reused_2 = await h.service.open_sister_analysis(ALICE, pdf_file_id="pdf-q4")
        assert reused_2 is True
        assert doc_2.id == doc_1.id
        assert job_2.id == job_1.id
        assert len(h.client.json_read_calls) == 1
        assert h.client.byte_range_calls == []

        # Sister file updated in Drive (new md5 + 3 pages): re-imports onto same Document
        h.client.add_sister(
            "sis-q4",
            "q4-summary.docling.json",
            {"name": "Q4 v2", "pages": {"1": {}, "2": {}, "3": {}}},
            parent_id="folder-q4",
            md5_checksum="md5-v2",
        )
        doc_3, job_3, reused_3 = await h.service.open_sister_analysis(ALICE, pdf_file_id="pdf-q4")
        assert reused_3 is False
        assert doc_3.id == doc_1.id
        assert doc_3.page_count == 3
        assert job_3.id != job_1.id
        assert "Q4 v2" in (job_3.content_markdown or "")
        assert len(h.client.json_read_calls) == 2
        assert h.client.byte_range_calls == []

        updated_link = await h.link_repo.get("org-alpha", "alice", "pdf-q4")
        assert updated_link is not None
        assert updated_link.sister_md5 == "md5-v2"
        assert updated_link.analysis_id == job_3.id

    @pytest.mark.asyncio
    async def test_open_sister_analysis_raises_409_when_no_sister_exists(self) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)
        h.client.add_pdf("pdf-standalone", "scan.pdf")

        with pytest.raises(DriveSisterNotFoundError) as exc_info:
            await h.service.open_sister_analysis(ALICE, pdf_file_id="pdf-standalone")
        assert exc_info.value.http_status == 409
        assert h.doc_repo.docs == {}
        assert h.client.byte_range_calls == []

    @pytest.mark.asyncio
    async def test_open_sister_analysis_supports_explicit_sister_id_and_rolls_back_bad_import(
        self,
    ) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)
        h.client.add_pdf("pdf-custom", "custom.pdf")
        h.client.add_sister(
            "sis-bad",
            "custom.docling.json",
            {"invalid": True},
        )

        # Invalid Docling payload rolls back the newly inserted virtual Document
        with pytest.raises(InvalidDoclingDocumentError):
            await h.service.open_sister_analysis(
                ALICE,
                pdf_file_id="pdf-custom",
                sister_file_id="sis-bad",
            )
        assert h.doc_repo.docs == {}

        # Explicit sister_file_id that does not exist raises DriveSisterNotFoundError (409)
        with pytest.raises(DriveSisterNotFoundError) as exc_info:
            await h.service.open_sister_analysis(
                ALICE,
                pdf_file_id="pdf-custom",
                sister_file_id="missing-sister",
            )
        assert exc_info.value.http_status == 409

        # Reject attempting to open a folder as a PDF
        h.client.add_folder("folder-1", "Folder")
        with pytest.raises(DriveError):
            await h.service.open_sister_analysis(ALICE, pdf_file_id="folder-1")


# ---------------------------------------------------------------------------
# 5. RFC 9110 Byte-Range Streaming & Cross-Tenant `gdrive://` Isolation
# ---------------------------------------------------------------------------


class TestByteRangeStreamingAndIsolation:
    @pytest.mark.asyncio
    async def test_stream_pdf_slice_supports_explicit_open_suffix_and_full_stream(self) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)
        payload = b"%PDF-1.7-" + bytes(range(40))  # 49 bytes total
        h.client.add_pdf("pdf-stream", "contract.pdf", payload)

        # Explicit range -> 206 Partial Content
        part, is_partial = await h.service.stream_pdf_slice(
            ALICE, pdf_file_id="pdf-stream", range_header="bytes=0-8"
        )
        assert is_partial is True
        assert part.data == b"%PDF-1.7-"
        assert (part.start, part.end, part.total_size) == (0, 8, 49)
        assert part.filename == "contract.pdf"

        # Open-ended range -> 206 Partial Content
        tail, is_partial_tail = await h.service.stream_pdf_slice(
            ALICE, pdf_file_id="pdf-stream", range_header="bytes=40-"
        )
        assert is_partial_tail is True
        assert (tail.start, tail.end, tail.total_size) == (40, 48, 49)
        assert tail.data == payload[40:]

        # Suffix range -> 206 Partial Content
        suffix, is_partial_suffix = await h.service.stream_pdf_slice(
            ALICE, pdf_file_id="pdf-stream", range_header="bytes=-5"
        )
        assert is_partial_suffix is True
        assert (suffix.start, suffix.end, suffix.total_size) == (44, 48, 49)
        assert suffix.data == payload[-5:]

        # Omitted Range header -> 200 full stream in memory (start=0, end=None)
        full, is_partial_full = await h.service.stream_pdf_slice(
            ALICE, pdf_file_id="pdf-stream", range_header=None
        )
        assert is_partial_full is False
        assert full.data == payload
        assert full.filename == "contract.pdf"
        assert h.client.byte_range_calls[-1] == ("access-initial", "pdf-stream", 0, None)

    @pytest.mark.asyncio
    async def test_stream_pdf_slice_raises_416_on_invalid_or_out_of_bounds_range(self) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)
        h.client.add_pdf("pdf-small", "small.pdf", b"%PDF-1.7-tiny")

        with pytest.raises(InvalidByteRangeError) as exc_info:
            await h.service.stream_pdf_slice(
                ALICE, pdf_file_id="pdf-small", range_header="bytes=500-600"
            )
        assert exc_info.value.http_status == 416
        assert getattr(exc_info.value, "total_size", None) == len(b"%PDF-1.7-tiny")
        assert h.client.byte_range_calls == []

    @pytest.mark.asyncio
    async def test_stream_linked_document_pdf_enforces_strict_org_and_user_ownership(
        self,
    ) -> None:
        h = _Harness()
        await h.service.connect_fake_default(ALICE)
        await h.service.connect_fake_default(BOB_SAME_ORG)
        await h.service.connect_fake_default(ALICE_OTHER_ORG)

        pdf_content = b"%PDF-1.7-confidential-alice-document"
        h.client.add_pdf("pdf-secret", "secret.pdf", pdf_content)
        h.client.add_sister(
            "sis-secret",
            "secret.docling.json",
            {"name": "Secret", "pages": {"1": {}}},
        )

        alice_doc, _, _ = await h.service.open_sister_analysis(ALICE, pdf_file_id="pdf-secret")

        # Owner succeeds
        owned_slice, is_partial = await h.service.stream_linked_document_pdf(
            ALICE, alice_doc, "bytes=0-7"
        )
        assert is_partial is True
        assert owned_slice.data == b"%PDF-1.7"

        # Different user in the SAME organization gets 404 without hitting Drive
        calls_before = len(h.client.byte_range_calls)
        with pytest.raises(DriveFileNotFoundError) as bob_exc:
            await h.service.stream_linked_document_pdf(BOB_SAME_ORG, alice_doc, "bytes=0-7")
        assert bob_exc.value.http_status == 404
        assert len(h.client.byte_range_calls) == calls_before

        # Same user_id in a DIFFERENT organization gets 404 without hitting Drive
        with pytest.raises(DriveFileNotFoundError) as other_org_exc:
            await h.service.stream_linked_document_pdf(ALICE_OTHER_ORG, alice_doc, "bytes=0-7")
        assert other_org_exc.value.http_status == 404
        assert len(h.client.byte_range_calls) == calls_before

        # Non-gdrive storage_path raises 404
        local_doc = Document(filename="local.pdf", storage_path="/app/uploads/local.pdf")
        with pytest.raises(DriveFileNotFoundError) as local_exc:
            await h.service.stream_linked_document_pdf(ALICE, local_doc)
        assert local_exc.value.http_status == 404


class TestAdditionalEdgeCases:
    @pytest.mark.asyncio
    async def test_paginated_sister_lookup_prefers_stem_candidate_and_callable_importer(
        self,
    ) -> None:
        h = _Harness()
        h.client.page_size = 1  # Force multi-page traversal when scanning parent folder

        async def _callable_importer(doc_id: str, doc_dict: dict[str, Any]) -> AnalysisJob:
            job = AnalysisJob(document_id=doc_id)
            job.mark_running()
            from domain.models import AnalysisOutput

            job.mark_completed(
                AnalysisOutput(
                    markdown="# Callable",
                    html="<h1>Callable</h1>",
                    pages_json=json.dumps([{"page_number": 1}, {"page_number": 2}]),
                    document_json=json.dumps(doc_dict),
                )
            )
            await h.analysis_repo.complete_and_select(job)
            return job

        service = GoogleDriveService(
            drive_client=h.client,
            connection_repo=h.conn_repo,
            link_repo=h.link_repo,
            document_repo=h.doc_repo,
            analysis_repo=h.analysis_repo,
            analysis_importer=_callable_importer,
            secret_box=h.secret_box,
            clock=h.clock,
        )
        await service.connect_fake_default(ALICE)

        h.client.add_pdf("pdf-both", "annual.pdf")
        # Add secondary candidate first, primary stem candidate second (on a later page)
        h.client.add_sister(
            "sis-secondary",
            "annual.pdf.docling.json",
            {"name": "secondary", "pages": {"1": {}}},
        )
        h.client.add_sister(
            "sis-primary",
            "annual.docling.json",
            {"name": "primary", "pages": {"1": {}, "2": {}}},
        )

        doc, job, reused = await service.open_sister_analysis(ALICE, pdf_file_id="pdf-both")
        assert reused is False
        assert doc.lifecycle_state == DocumentLifecycleState.PARSED
        assert doc.page_count == 2
        assert "primary" in (job.document_json or "")

    @pytest.mark.asyncio
    async def test_corrupt_stored_token_raises_drive_not_connected(self) -> None:
        h = _Harness()
        await h.conn_repo.upsert(
            DriveConnection(
                org_id=ALICE.org_id,
                user_id=ALICE.user_id,
                account_email="alice@drive.example",
                account_name="Alice",
                scopes=(),
                sealed_access_token="not-a-valid-fernet-ciphertext",
            )
        )
        with pytest.raises(DriveNotConnectedError) as exc_info:
            await h.service.list_folder(ALICE)
        assert exc_info.value.http_status == 401
