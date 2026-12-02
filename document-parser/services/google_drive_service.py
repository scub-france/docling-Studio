"""Google Drive application service — OAuth, sister pairing, zero-copy open, and Range streaming.

Orchestrates per-(org, user) Google Drive OAuth connections with sealed tokens,
folder listing with `.docling.json` sister sidecar pairing, zero-copy direct
analysis import (`gdrive://` virtual storage URIs without downloading PDFs), and
RFC 9110 byte-range streaming strictly behind `domain.ports`.
"""

from __future__ import annotations

import json
import logging
import secrets
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from domain.exceptions import InvalidLifecycleTransitionError
from domain.google_drive import (
    DRIVE_FOLDER_MIME_TYPE,
    PDF_MIME_TYPE,
    DriveConnection,
    DriveDocumentLink,
    DriveError,
    DriveFileNotFoundError,
    DriveFolderItem,
    DriveFolderListing,
    DriveNotConnectedError,
    DriveOAuthError,
    DrivePdfItem,
    DriveSisterFile,
    DriveSisterNotFoundError,
    InvalidByteRangeError,
    build_gdrive_uri,
    is_docling_sister_filename,
    is_gdrive_uri,
    parse_gdrive_uri,
    parse_http_range_header,
    sister_docling_candidates,
)
from domain.models import Document, get_utc_now
from domain.value_objects import DocumentLifecycleState

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from domain.google_drive import DriveByteSlice, DriveRawEntry
    from domain.identity import Principal
    from domain.models import AnalysisJob
    from domain.ports import (
        AnalysisRepository,
        DocumentRepository,
        DriveConnectionRepository,
        DriveDocumentLinkRepository,
        GoogleDriveClient,
        SecretBox,
    )
    from services.analysis_service import AnalysisService

logger = logging.getLogger(__name__)

_DEFAULT_STATE_TTL_SECONDS = 900
_MAX_FUTURE_SKEW_SECONDS = 60
_MAX_FOLDER_PAGES = 50
_DEFAULT_CHUNK_BYTES = 262_144


class GoogleDriveService:
    """Per-user Google Drive browsing, sister `.docling.json` import, and Range streaming."""

    def __init__(
        self,
        drive_client: GoogleDriveClient,
        connection_repo: DriveConnectionRepository,
        link_repo: DriveDocumentLinkRepository,
        document_repo: DocumentRepository,
        analysis_repo: AnalysisRepository,
        analysis_importer: AnalysisService
        | Callable[[str, dict[str, Any]], Awaitable[AnalysisJob]],
        secret_box: SecretBox,
        *,
        state_ttl_seconds: int = _DEFAULT_STATE_TTL_SECONDS,
        clock: Callable[[], datetime] = get_utc_now,
    ) -> None:
        self._drive_client = drive_client
        self._connection_repo = connection_repo
        self._link_repo = link_repo
        self._document_repo = document_repo
        self._analysis_repo = analysis_repo
        self._analysis_importer = analysis_importer
        self._secret_box = secret_box
        self._state_ttl_seconds = state_ttl_seconds
        self._clock = clock

    @property
    def drive_client(self) -> GoogleDriveClient:
        """Expose the underlying `GoogleDriveClient` port handle."""
        return self._drive_client

    async def find_gdrive_document(self, doc_id: str) -> Document | None:
        """Return `doc_id` when it exists and uses a `gdrive://` virtual storage URI."""
        doc = await self._document_repo.find_by_id(doc_id)
        if doc is None or not is_gdrive_uri(doc.storage_path):
            return None
        return doc

    # ------------------------------------------------------------------
    # 1. Per-User OAuth2 Lifecycle
    # ------------------------------------------------------------------

    def create_authorization_url(
        self,
        principal: Principal,
        *,
        redirect_uri: str,
        code_challenge: str | None = None,
    ) -> tuple[str, str]:
        """Mint a sealed anti-CSRF state bound to `(org_id, user_id)` and build the auth URL."""
        if not redirect_uri or not redirect_uri.strip():
            raise DriveOAuthError("redirect_uri is required")

        payload = {
            "org_id": principal.org_id,
            "user_id": principal.user_id,
            "nonce": secrets.token_urlsafe(16),
            "iat": int(self._clock().timestamp()),
        }
        state = self._secret_box.seal(json.dumps(payload, separators=(",", ":"), sort_keys=True))
        auth_url = self._drive_client.build_authorization_url(
            state=state,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
        )
        return auth_url, state

    async def connect_with_code(
        self,
        principal: Principal,
        *,
        code: str,
        redirect_uri: str,
        state: str | None = None,
        code_verifier: str | None = None,
    ) -> DriveConnection:
        """Verify optional OAuth `state`, exchange `code`, seal tokens, and persist connection."""
        if not code or not code.strip():
            raise DriveOAuthError("Authorization code is required")
        if not redirect_uri or not redirect_uri.strip():
            raise DriveOAuthError("redirect_uri is required")

        if state is not None:
            self._verify_oauth_state(principal, state)

        tokens = await self._drive_client.exchange_code(
            code=code,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
        )
        if not tokens.access_token:
            raise DriveOAuthError("OAuth token exchange returned an empty access token")

        existing = await self._connection_repo.get(principal.org_id, principal.user_id)
        sealed_access = self._secret_box.seal(tokens.access_token)
        if tokens.refresh_token:
            sealed_refresh: str | None = self._secret_box.seal(tokens.refresh_token)
        elif existing is not None and existing.sealed_refresh_token:
            sealed_refresh = existing.sealed_refresh_token
        else:
            sealed_refresh = None

        now_iso = self._now_iso()
        connection = DriveConnection(
            org_id=principal.org_id,
            user_id=principal.user_id,
            account_email=tokens.account_email,
            account_name=tokens.account_name,
            scopes=tuple(tokens.scopes),
            sealed_access_token=sealed_access,
            sealed_refresh_token=sealed_refresh,
            token_expires_at=tokens.expires_at,
            created_at=existing.created_at if existing and existing.created_at else now_iso,
            updated_at=now_iso,
        )
        await self._connection_repo.upsert(connection)
        return connection

    async def connect_fake_default(
        self,
        principal: Principal,
        *,
        code: str = "fake-oauth-code",
        redirect_uri: str = "http://localhost/api/integrations/google-drive/oauth/callback",
    ) -> DriveConnection:
        """Connect `principal` using the configured fake Drive adapter's default exchange."""
        return await self.connect_with_code(
            principal,
            code=code,
            redirect_uri=redirect_uri,
        )

    async def get_connection_status(self, principal: Principal) -> DriveConnection | None:
        """Return the caller's persisted `DriveConnection`, or `None` when not connected."""
        return await self._connection_repo.get(principal.org_id, principal.user_id)

    async def disconnect(self, principal: Principal) -> bool:
        """Delete the caller's `(org_id, user_id)` Drive connection."""
        return await self._connection_repo.delete(principal.org_id, principal.user_id)

    async def _get_valid_access_token(self, principal: Principal) -> str:
        """Load caller's connection, unsealing or refreshing the access token as needed."""
        conn = await self._connection_repo.get(principal.org_id, principal.user_id)
        if conn is None:
            raise DriveNotConnectedError("Google Drive is not connected for this user")

        if self._is_token_expired(conn.token_expires_at):
            if not conn.sealed_refresh_token:
                raise DriveNotConnectedError(
                    "Google Drive access token has expired and no refresh token is available"
                )
            refresh_token = self._unseal_connection_secret(conn.sealed_refresh_token)
            refreshed = await self._drive_client.refresh_access_token(refresh_token)
            if not refreshed.access_token:
                raise DriveOAuthError("OAuth token refresh returned an empty access token")

            new_sealed_access = self._secret_box.seal(refreshed.access_token)
            new_sealed_refresh = (
                self._secret_box.seal(refreshed.refresh_token)
                if refreshed.refresh_token
                else conn.sealed_refresh_token
            )
            updated = DriveConnection(
                org_id=conn.org_id,
                user_id=conn.user_id,
                account_email=refreshed.account_email or conn.account_email,
                account_name=refreshed.account_name or conn.account_name,
                scopes=tuple(refreshed.scopes) if refreshed.scopes else conn.scopes,
                sealed_access_token=new_sealed_access,
                sealed_refresh_token=new_sealed_refresh,
                token_expires_at=refreshed.expires_at,
                created_at=conn.created_at,
                updated_at=self._now_iso(),
            )
            await self._connection_repo.upsert(updated)
            return refreshed.access_token

        return self._unseal_connection_secret(conn.sealed_access_token)

    # ------------------------------------------------------------------
    # 2. Folder Tree Listing + Sister `.docling.json` Pairing
    # ------------------------------------------------------------------

    async def list_folder(
        self,
        principal: Principal,
        *,
        folder_id: str = "root",
        page_token: str | None = None,
    ) -> DriveFolderListing:
        """List folders and PDFs in `folder_id`, pairing `.docling.json` sisters onto PDFs."""
        normalized_folder_id = (folder_id or "").strip() or "root"
        access_token = await self._get_valid_access_token(principal)
        entries, next_page_token = await self._drive_client.list_folder_entries(
            access_token,
            folder_id=normalized_folder_id,
            page_token=page_token,
        )

        folders: list[DriveFolderItem] = []
        sisters_by_lower_name: dict[str, DriveRawEntry] = {}
        raw_pdfs: list[DriveRawEntry] = []

        for entry in entries:
            if entry.mime_type == DRIVE_FOLDER_MIME_TYPE:
                folders.append(
                    DriveFolderItem(
                        id=entry.id,
                        name=entry.name,
                        parent_id=entry.parent_id,
                        modified_time=entry.modified_time,
                    )
                )
            elif is_docling_sister_filename(entry.name):
                _record_sister_candidate(sisters_by_lower_name, entry)
            elif _is_pdf_entry(entry):
                raw_pdfs.append(entry)

        links_by_file_id = (
            await self._link_repo.list_for_files(
                principal.org_id,
                principal.user_id,
                [pdf.id for pdf in raw_pdfs],
            )
            if raw_pdfs
            else {}
        )

        pdf_items: list[DrivePdfItem] = []
        for pdf in raw_pdfs:
            sister_entry = _match_sister_entry(pdf.name, sisters_by_lower_name)
            sister_file = (
                DriveSisterFile(
                    id=sister_entry.id,
                    name=sister_entry.name,
                    size_bytes=sister_entry.size_bytes,
                    modified_time=sister_entry.modified_time,
                    md5_checksum=sister_entry.md5_checksum,
                )
                if sister_entry is not None
                else None
            )

            opened_document_id, opened_analysis_id = await self._resolve_opened_ids(
                links_by_file_id.get(pdf.id)
            )

            pdf_items.append(
                DrivePdfItem(
                    id=pdf.id,
                    name=pdf.name,
                    parent_id=pdf.parent_id,
                    size_bytes=pdf.size_bytes,
                    modified_time=pdf.modified_time,
                    md5_checksum=pdf.md5_checksum,
                    has_docling_sister=sister_file is not None,
                    sister_file=sister_file,
                    opened_document_id=opened_document_id,
                    opened_analysis_id=opened_analysis_id,
                )
            )

        sorted_folders = tuple(
            sorted(folders, key=lambda item: (item.name.lower(), item.name, item.id))
        )
        sorted_pdfs = tuple(
            sorted(pdf_items, key=lambda item: (item.name.lower(), item.name, item.id))
        )
        return DriveFolderListing(
            folder_id=normalized_folder_id,
            folders=sorted_folders,
            pdfs=sorted_pdfs,
            next_page_token=next_page_token,
        )

    # ------------------------------------------------------------------
    # 3. Zero-Copy Direct-to-Analysis Open
    # ------------------------------------------------------------------

    async def open_sister_analysis(
        self,
        principal: Principal,
        *,
        pdf_file_id: str,
        sister_file_id: str | None = None,
    ) -> tuple[Document, AnalysisJob, bool]:
        """Open a Drive PDF via its paired `.docling.json` sister without downloading the PDF.

        Returns `(document, analysis_job, reused)`.
        """
        access_token = await self._get_valid_access_token(principal)
        pdf_meta = await self._drive_client.get_entry_metadata(access_token, pdf_file_id)
        if pdf_meta.mime_type == DRIVE_FOLDER_MIME_TYPE or is_docling_sister_filename(
            pdf_meta.name
        ):
            raise DriveError(f"Drive entry {pdf_file_id!r} is not a PDF document")

        sister_entry = await self._resolve_sister_entry(
            access_token,
            pdf_meta=pdf_meta,
            sister_file_id=sister_file_id,
        )

        existing_link = await self._link_repo.get(
            principal.org_id,
            principal.user_id,
            pdf_file_id,
        )
        existing_doc: Document | None = None
        if existing_link is not None:
            existing_doc = await self._document_repo.find_by_id(existing_link.document_id)
            if (
                existing_doc is not None
                and existing_link.sister_file_id == sister_entry.id
                and existing_link.sister_md5 == sister_entry.md5_checksum
            ):
                existing_job = await self._analysis_repo.find_by_id(existing_link.analysis_id)
                if existing_job is not None:
                    return existing_doc, existing_job, True

        docling_dict = await self._drive_client.read_json_object(access_token, sister_entry.id)
        if not isinstance(docling_dict, dict):
            raise DriveError("Sister .docling.json payload must be a JSON object")

        initial_page_count = _extract_docling_page_count(docling_dict)
        storage_uri = build_gdrive_uri(principal.org_id, principal.user_id, pdf_file_id)

        created_new_doc = existing_doc is None
        if existing_doc is not None:
            doc = existing_doc
        else:
            doc = Document(
                filename=pdf_meta.name,
                content_type=PDF_MIME_TYPE,
                file_size=pdf_meta.size_bytes or 0,
                page_count=initial_page_count,
                storage_path=storage_uri,
            )
            await self._document_repo.insert(doc)

        try:
            completed_job = await self._import_analysis(doc.id, docling_dict)
        except Exception:
            if created_new_doc:
                await self._document_repo.delete(doc.id)
            raise

        doc = await self._sync_document_after_import(
            doc,
            completed_job=completed_job,
            fallback_page_count=initial_page_count,
        )

        now_iso = self._now_iso()
        link = DriveDocumentLink(
            org_id=principal.org_id,
            user_id=principal.user_id,
            drive_file_id=pdf_file_id,
            pdf_name=pdf_meta.name,
            pdf_size_bytes=pdf_meta.size_bytes,
            sister_file_id=sister_entry.id,
            sister_md5=sister_entry.md5_checksum,
            document_id=doc.id,
            analysis_id=completed_job.id,
            created_at=(
                existing_link.created_at if existing_link and existing_link.created_at else now_iso
            ),
            updated_at=now_iso,
        )
        await self._link_repo.upsert(link)
        return doc, completed_job, False

    # ------------------------------------------------------------------
    # 4. Zero-Copy PDF Byte-Range Streaming
    # ------------------------------------------------------------------

    async def stream_pdf_slice(
        self,
        principal: Principal,
        *,
        pdf_file_id: str,
        range_header: str | None = None,
        default_chunk_bytes: int = _DEFAULT_CHUNK_BYTES,
    ) -> tuple[DriveByteSlice, bool]:
        """Stream an RFC 9110 byte slice (or full stream) of `pdf_file_id` from Google Drive.

        Returns `(slice, is_partial_206)` without writing bytes to disk.
        """
        if default_chunk_bytes <= 0:
            raise ValueError(f"default_chunk_bytes must be > 0, got {default_chunk_bytes}")

        access_token = await self._get_valid_access_token(principal)
        pdf_meta = await self._drive_client.get_entry_metadata(access_token, pdf_file_id)
        if pdf_meta.mime_type == DRIVE_FOLDER_MIME_TYPE:
            raise DriveError(f"Drive entry {pdf_file_id!r} is a folder, not a PDF file")

        total_size = pdf_meta.size_bytes if pdf_meta.size_bytes is not None else 0
        try:
            parsed_range = parse_http_range_header(range_header, total_size)
        except InvalidByteRangeError as exc:
            exc.total_size = total_size  # type: ignore[attr-defined]
            raise

        if parsed_range is not None:
            start, end = parsed_range
            byte_slice = await self._drive_client.read_byte_range(
                access_token,
                pdf_file_id,
                start=start,
                end=end,
            )
            return _with_resolved_filename(byte_slice, pdf_meta.name), True

        byte_slice = await self._drive_client.read_byte_range(
            access_token,
            pdf_file_id,
            start=0,
            end=None,
        )
        return _with_resolved_filename(byte_slice, pdf_meta.name), False

    async def stream_linked_document_pdf(
        self,
        principal: Principal,
        doc: Document,
        range_header: str | None = None,
        *,
        default_chunk_bytes: int = _DEFAULT_CHUNK_BYTES,
    ) -> tuple[DriveByteSlice, bool]:
        """Verify `(org_id, user_id)` ownership on `doc.storage_path` and stream its PDF bytes."""
        parsed_uri = parse_gdrive_uri(doc.storage_path)
        if parsed_uri is None:
            raise DriveFileNotFoundError(f"Document {doc.id!r} is not backed by Google Drive")

        uri_org_id, uri_user_id, drive_file_id = parsed_uri
        if uri_org_id != principal.org_id or uri_user_id != principal.user_id:
            raise DriveFileNotFoundError(f"Document {doc.id!r} not found")

        return await self.stream_pdf_slice(
            principal,
            pdf_file_id=drive_file_id,
            range_header=range_header,
            default_chunk_bytes=default_chunk_bytes,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _now_iso(self) -> str:
        return self._clock().astimezone(UTC).isoformat().replace("+00:00", "Z")

    def _verify_oauth_state(self, principal: Principal, state: str) -> None:
        if not isinstance(state, str) or not state.strip():
            raise DriveOAuthError("Invalid OAuth state token")

        try:
            plaintext = self._secret_box.open(state)
        except Exception as exc:
            raise DriveOAuthError("Invalid or tampered OAuth state token") from exc

        try:
            payload = json.loads(plaintext)
        except (ValueError, TypeError) as exc:
            raise DriveOAuthError("Malformed OAuth state payload") from exc

        if not isinstance(payload, dict):
            raise DriveOAuthError("Malformed OAuth state payload")

        nonce = payload.get("nonce")
        iat = payload.get("iat")
        if not isinstance(nonce, str) or not nonce.strip():
            raise DriveOAuthError("OAuth state token is missing nonce")
        if not isinstance(iat, int | float) or isinstance(iat, bool):
            raise DriveOAuthError("OAuth state token is missing issued-at timestamp")

        now_ts = self._clock().timestamp()
        if self._state_ttl_seconds > 0 and (now_ts - float(iat)) > self._state_ttl_seconds:
            raise DriveOAuthError("OAuth state token has expired")
        if (float(iat) - now_ts) > _MAX_FUTURE_SKEW_SECONDS:
            raise DriveOAuthError("OAuth state token timestamp is invalid")

        if payload.get("org_id") != principal.org_id or payload.get("user_id") != principal.user_id:
            raise DriveOAuthError("OAuth state does not match authenticated user")

    def _unseal_connection_secret(self, sealed: str) -> str:
        try:
            return self._secret_box.open(sealed)
        except Exception as exc:
            raise DriveNotConnectedError(
                "Stored Google Drive credentials could not be decrypted; please reconnect"
            ) from exc

    def _is_token_expired(self, token_expires_at: str | None) -> bool:
        if token_expires_at is None or not token_expires_at.strip():
            return False
        raw = token_expires_at.strip()
        try:
            expires_at = datetime.fromisoformat(raw)
        except ValueError:
            return True
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        return expires_at <= self._clock()

    async def _resolve_opened_ids(
        self, link: DriveDocumentLink | None
    ) -> tuple[str | None, str | None]:
        if link is None:
            return None, None
        doc = await self._document_repo.find_by_id(link.document_id)
        if doc is None:
            return None, None
        job = await self._analysis_repo.find_by_id(link.analysis_id)
        if job is None:
            return None, None
        return link.document_id, link.analysis_id

    async def _resolve_sister_entry(
        self,
        access_token: str,
        *,
        pdf_meta: DriveRawEntry,
        sister_file_id: str | None,
    ) -> DriveRawEntry:
        if sister_file_id is not None and sister_file_id.strip():
            try:
                entry = await self._drive_client.get_entry_metadata(
                    access_token, sister_file_id.strip()
                )
            except DriveFileNotFoundError as exc:
                raise DriveSisterNotFoundError(
                    f"Sister .docling.json file {sister_file_id!r} not found for {pdf_meta.name!r}"
                ) from exc
            if entry.mime_type == DRIVE_FOLDER_MIME_TYPE or not is_docling_sister_filename(
                entry.name
            ):
                raise DriveSisterNotFoundError(
                    f"Drive entry {sister_file_id!r} is not a .docling.json sister file"
                )
            return entry

        parent_folder_id = (pdf_meta.parent_id or "").strip() or "root"
        sisters_by_lower_name: dict[str, DriveRawEntry] = {}
        page_token: str | None = None
        for _ in range(_MAX_FOLDER_PAGES):
            entries, page_token = await self._drive_client.list_folder_entries(
                access_token,
                folder_id=parent_folder_id,
                page_token=page_token,
            )
            for entry in entries:
                if entry.mime_type != DRIVE_FOLDER_MIME_TYPE and is_docling_sister_filename(
                    entry.name
                ):
                    _record_sister_candidate(sisters_by_lower_name, entry)
            if not page_token:
                break

        matched = _match_sister_entry(pdf_meta.name, sisters_by_lower_name)
        if matched is None:
            raise DriveSisterNotFoundError(
                f"No paired .docling.json sister file found for {pdf_meta.name!r}"
            )
        return matched

    async def _import_analysis(self, document_id: str, docling_dict: dict[str, Any]) -> AnalysisJob:
        if callable(self._analysis_importer) and not hasattr(
            self._analysis_importer, "import_docling_document"
        ):
            return await self._analysis_importer(document_id, docling_dict)
        return await self._analysis_importer.import_docling_document(document_id, docling_dict)

    async def _sync_document_after_import(
        self,
        doc: Document,
        *,
        completed_job: AnalysisJob,
        fallback_page_count: int | None,
    ) -> Document:
        current_doc = await self._document_repo.find_by_id(doc.id) or doc
        resolved_pages = _extract_job_page_count(completed_job) or fallback_page_count
        if resolved_pages and current_doc.page_count != resolved_pages:
            await self._document_repo.update_page_count(current_doc.id, resolved_pages)
            current_doc.page_count = resolved_pages

        if current_doc.lifecycle_state == DocumentLifecycleState.UPLOADED:
            try:
                event = current_doc.transition_to(
                    DocumentLifecycleState.PARSED,
                    now=self._clock(),
                )
                await self._document_repo.update_lifecycle(
                    current_doc.id,
                    event.current,
                    event.at,
                )
            except InvalidLifecycleTransitionError:
                logger.debug(
                    "Skipped lifecycle transition to PARSED for Drive document %s",
                    current_doc.id,
                )
        return current_doc


def _is_pdf_entry(entry: DriveRawEntry) -> bool:
    if entry.mime_type == DRIVE_FOLDER_MIME_TYPE or is_docling_sister_filename(entry.name):
        return False
    return entry.mime_type == PDF_MIME_TYPE or entry.name.lower().endswith(".pdf")


def _record_sister_candidate(
    sisters_by_lower_name: dict[str, DriveRawEntry],
    entry: DriveRawEntry,
) -> None:
    key = entry.name.lower()
    existing = sisters_by_lower_name.get(key)
    if existing is None or (entry.modified_time or "") > (existing.modified_time or ""):
        sisters_by_lower_name[key] = entry


def _match_sister_entry(
    pdf_name: str,
    sisters_by_lower_name: dict[str, DriveRawEntry],
) -> DriveRawEntry | None:
    for candidate_name in sister_docling_candidates(pdf_name):
        matched = sisters_by_lower_name.get(candidate_name.lower())
        if matched is not None:
            return matched
    return None


def _extract_docling_page_count(docling_dict: dict[str, Any]) -> int | None:
    pages = docling_dict.get("pages")
    if isinstance(pages, dict | list) and len(pages) > 0:
        return len(pages)
    return None


def _extract_job_page_count(job: AnalysisJob) -> int | None:
    if not job.pages_json:
        return None
    try:
        parsed = json.loads(job.pages_json)
    except (ValueError, TypeError):
        return None
    if isinstance(parsed, list) and len(parsed) > 0:
        return len(parsed)
    return None


def _with_resolved_filename(byte_slice: DriveByteSlice, pdf_name: str) -> DriveByteSlice:
    if pdf_name and byte_slice.filename == "document.pdf" and pdf_name != "document.pdf":
        return replace(byte_slice, filename=pdf_name)
    return byte_slice
