"""Deterministic in-memory `FakeGoogleDriveClient` for `GOOGLE_DRIVE_MODE=fake` and E2E tests.

Generates syntactically valid multi-page `%PDF-1.4` binaries (~3.5 KB, readable
by `pypdfium2`, `poppler`, and PDF.js) paired with valid serialized
`DoclingDocument` `.docling.json` sidecars that deserialize cleanly through
`DoclingDocumentImporter`. Tracks `full_downloads_count` vs `range_reads` so
tests can prove PDFs are streamed via byte-range slices and never downloaded
whole.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    PageItem,
    ProvenanceItem,
    Size,
)

from domain.google_drive import (
    DRIVE_FOLDER_MIME_TYPE,
    PDF_MIME_TYPE,
    ByteRange,
    DriveByteSlice,
    DriveError,
    DriveFileNotFoundError,
    DriveNotConnectedError,
    DriveOAuthError,
    DriveOAuthTokens,
    DriveRawEntry,
    InvalidByteRangeError,
    is_docling_sister_filename,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

SEED_FOLDER_RESEARCH_ID = "fld_research"
SEED_FOLDER_CONTRACTS_ID = "fld_contracts"
SEED_OVERVIEW_PDF_ID = "file_overview_pdf"
SEED_OVERVIEW_DOCLING_ID = "file_overview_docling"
SEED_RAW_SCAN_PDF_ID = "file_raw_scan_pdf"
SEED_PAPER_PDF_ID = "file_paper_pdf"
SEED_PAPER_DOCLING_ID = "file_paper_docling"

_DEFAULT_MODIFIED_TIME = "2026-12-01T10:00:00Z"
_DEFAULT_EXPIRES_AT = "2099-01-01T00:00:00Z"
_DEFAULT_SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/drive.readonly",)
_DEFAULT_FAKE_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
_JSON_MIME_TYPE = "application/json"


class RecordedRangeRead(NamedTuple):
    """Record of a single byte-range slice read against `FakeGoogleDriveClient`."""

    file_id: str
    start: int
    end: int


def _escape_pdf_text(text: str) -> str:
    """Escape ASCII text for a PDF literal string `(...)`."""
    ascii_safe = text.encode("ascii", errors="replace").decode("ascii")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_sample_pdf_bytes(
    *,
    title: str = "Docling Studio Sample Document",
    page1_lines: Sequence[str] | None = None,
    page2_lines: Sequence[str] | None = None,
) -> bytes:
    """Build a deterministic, syntactically valid 2-page `%PDF-1.4` byte buffer (~3-5 KB).

    Every cross-reference entry is strictly 20 bytes per ISO 32000-1 / PDF 1.4
    §7.5.4 so PDF.js, `pypdfium2`, and `pdfinfo` parse page geometry and text
    streams cleanly without full-file rewrites.
    """
    p1_lines = list(
        page1_lines
        if page1_lines is not None
        else [
            f"Document Title: {title}",
            "Section 1: Executive Summary",
            "Docling Studio links Google Drive PDFs directly with their sister .docling.json",
            "sidecars so parsed structure, bounding boxes, markdown, and chunks open",
            "instantly without re-running OCR or layout conversion.",
            *[
                f"Page 1 reference line {idx:02d}: deterministic HTTP 206 byte-range streaming payload."
                for idx in range(1, 19)
            ],
        ]
    )
    p2_lines = list(
        page2_lines
        if page2_lines is not None
        else [
            f"{title} — Page 2",
            "Section 2: Zero-Copy Byte-Range Architecture",
            "When a user previews pages in Studio, only requested RFC 9110 byte ranges",
            "are fetched from Google Drive v3 alt=media endpoints (206 Partial Content).",
            *[
                f"Page 2 reference line {idx:02d}: multi-page cross-reference verification record."
                for idx in range(1, 19)
            ],
        ]
    )

    def _render_stream(header: str, lines: list[str]) -> bytes:
        ops = [
            "BT",
            "/F1 16 Tf",
            "72 720 Td",
            f"({_escape_pdf_text(header)}) Tj",
            "/F1 11 Tf",
            "0 -28 Td",
        ]
        for idx, line in enumerate(lines):
            if idx > 0:
                ops.append("0 -18 Td")
            ops.append(f"({_escape_pdf_text(line)}) Tj")
        ops.append("ET\n")
        return "\n".join(ops).encode("ascii")

    stream1 = _render_stream(title, p1_lines)
    stream2 = _render_stream(f"{title} (Continued)", p2_lines)

    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>"
        ),
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream1)} >>\nstream\n".encode("ascii") + stream1 + b"endstream",
        f"<< /Length {len(stream2)} >>\nstream\n".encode("ascii") + stream2 + b"endstream",
    ]

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_offset = len(buf)
    total_entries = len(objects) + 1
    buf.extend(f"xref\n0 {total_entries}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        buf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        (
            f"trailer\n<< /Size {total_entries} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(buf)


def build_sample_docling_dict(
    *,
    name: str = "sample-document",
    title: str = "Docling Studio Sample Document",
    page1_heading: str = "Executive Summary",
    page1_text: str = (
        "This document is linked from Google Drive alongside its pre-computed "
        ".docling.json analysis sidecar."
    ),
    page2_heading: str = "Zero-Copy Range Streaming",
    page2_text: str = (
        "Page previews and PDF inspection stream byte slices on demand via HTTP 206 "
        "Partial Content without copying the full PDF to local disk."
    ),
) -> dict[str, Any]:
    """Construct a valid 2-page serialized `DoclingDocument` dictionary."""
    doc = DoclingDocument(name=name)
    doc.pages[1] = PageItem(page_no=1, size=Size(width=612.0, height=792.0))
    doc.pages[2] = PageItem(page_no=2, size=Size(width=612.0, height=792.0))

    doc.add_title(
        text=title,
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=72.0, t=64.0, r=540.0, b=96.0, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, len(title)),
        ),
    )
    sec1 = doc.add_heading(
        text=page1_heading,
        level=1,
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=72.0, t=116.0, r=420.0, b=142.0, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, len(page1_heading)),
        ),
    )
    doc.add_text(
        label=DocItemLabel.TEXT,
        text=page1_text,
        parent=sec1,
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=72.0, t=156.0, r=540.0, b=220.0, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, len(page1_text)),
        ),
    )
    sec2 = doc.add_heading(
        text=page2_heading,
        level=1,
        prov=ProvenanceItem(
            page_no=2,
            bbox=BoundingBox(l=72.0, t=72.0, r=440.0, b=98.0, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, len(page2_heading)),
        ),
    )
    doc.add_text(
        label=DocItemLabel.TEXT,
        text=page2_text,
        parent=sec2,
        prov=ProvenanceItem(
            page_no=2,
            bbox=BoundingBox(l=72.0, t=114.0, r=540.0, b=180.0, coord_origin=CoordOrigin.TOPLEFT),
            charspan=(0, len(page2_text)),
        ),
    )
    return doc.export_to_dict()


def _derive_display_name_from_email(email: str) -> str:
    local = email.split("@", 1)[0].strip()
    if not local:
        return "Fake Drive User"
    parts = [
        segment.capitalize()
        for segment in local.replace("_", ".").replace("-", ".").split(".")
        if segment
    ]
    return " ".join(parts) if parts else email


class FakeGoogleDriveClient:
    """In-memory deterministic `GoogleDriveClient` implementation."""

    def __init__(
        self,
        *,
        seed_defaults: bool = True,
        default_account_email: str = "dev.user@docling.local",
        default_account_name: str = "Docling Dev User",
        scopes: Sequence[str] = _DEFAULT_SCOPES,
        auth_uri: str = _DEFAULT_FAKE_AUTH_URI,
        client_id: str = "fake-google-drive-client",
        page_size: int = 200,
    ) -> None:
        if page_size < 1:
            raise ValueError("page_size must be >= 1")
        self._default_account_email = default_account_email
        self._default_account_name = default_account_name
        normalized_scopes = tuple(s.strip() for s in scopes if s and s.strip())
        self._scopes: tuple[str, ...] = normalized_scopes or _DEFAULT_SCOPES
        self._auth_uri = auth_uri.strip()
        self._client_id = client_id.strip() or "fake-google-drive-client"
        self._page_size = page_size

        self._entries: dict[str, DriveRawEntry] = {
            "root": DriveRawEntry(
                id="root",
                name="My Drive",
                mime_type=DRIVE_FOLDER_MIME_TYPE,
                parent_id="",
                modified_time=_DEFAULT_MODIFIED_TIME,
            )
        }
        self._blobs: dict[str, bytes] = {}
        self._refresh_accounts: dict[str, tuple[str, str]] = {}
        self._revoked_tokens: set[str] = set()
        self._token_counter = 0

        # Zero-full-copy telemetry inspected by unit and E2E tests.
        self.full_downloads_count: int = 0
        self.range_reads: list[RecordedRangeRead] = []

        if seed_defaults:
            self._seed_default_hierarchy()

    @property
    def range_reads_count(self) -> int:
        """Total number of byte-range slice reads executed so far."""
        return len(self.range_reads)

    def _seed_default_hierarchy(self) -> None:
        self.add_folder(SEED_FOLDER_RESEARCH_ID, "Research Papers", parent_id="root")
        self.add_folder(SEED_FOLDER_CONTRACTS_ID, "Contracts", parent_id="root")

        overview_pdf = build_sample_pdf_bytes(title="Docling Studio Overview")
        overview_docling = build_sample_docling_dict(
            name="studio-overview",
            title="Docling Studio Overview",
            page1_heading="Workspace Overview",
            page1_text=(
                "Docling Studio unifies document inspection, editing, chunking, and "
                "multi-store RAG ingestion over Google Drive folders."
            ),
            page2_heading="Sister Sidecar Pairing",
            page2_text=(
                "Each Drive PDF paired with a .docling.json file opens directly into "
                "the Parsed lifecycle state without re-running layout conversion."
            ),
        )
        self.add_pdf(
            SEED_OVERVIEW_PDF_ID,
            "studio-overview.pdf",
            content=overview_pdf,
            parent_id="root",
        )
        self.add_docling_json(
            SEED_OVERVIEW_DOCLING_ID,
            "studio-overview.docling.json",
            document=overview_docling,
            parent_id="root",
        )

        raw_scan_pdf = build_sample_pdf_bytes(title="Unprocessed Archival Scan")
        self.add_pdf(
            SEED_RAW_SCAN_PDF_ID,
            "unprocessed-scan.pdf",
            content=raw_scan_pdf,
            parent_id="root",
        )

        paper_pdf = build_sample_pdf_bytes(title="Attention Is All You Need")
        paper_docling = build_sample_docling_dict(
            name="attention-paper",
            title="Attention Is All You Need",
            page1_heading="Abstract",
            page1_text=(
                "The dominant sequence transduction models are based on complex recurrent "
                "or convolutional neural networks; we propose the Transformer architecture."
            ),
            page2_heading="Model Architecture",
            page2_text=(
                "Multi-head self-attention allows the model to jointly attend to "
                "information from different representation subspaces at different positions."
            ),
        )
        self.add_pdf(
            SEED_PAPER_PDF_ID,
            "attention-paper.pdf",
            content=paper_pdf,
            parent_id=SEED_FOLDER_RESEARCH_ID,
        )
        self.add_docling_json(
            SEED_PAPER_DOCLING_ID,
            "attention-paper.docling.json",
            document=paper_docling,
            parent_id=SEED_FOLDER_RESEARCH_ID,
        )

    def add_folder(
        self,
        folder_id: str,
        name: str,
        parent_id: str = "root",
        *,
        modified_time: str = _DEFAULT_MODIFIED_TIME,
    ) -> DriveRawEntry:
        """Register a custom in-memory folder entry."""
        entry = DriveRawEntry(
            id=folder_id,
            name=name,
            mime_type=DRIVE_FOLDER_MIME_TYPE,
            parent_id=parent_id,
            size_bytes=None,
            modified_time=modified_time,
            md5_checksum=None,
        )
        self._entries[folder_id] = entry
        self._blobs.pop(folder_id, None)
        return entry

    def add_pdf(
        self,
        file_id: str,
        name: str,
        content: bytes | None = None,
        parent_id: str = "root",
        *,
        modified_time: str = _DEFAULT_MODIFIED_TIME,
        md5_checksum: str | None = None,
    ) -> DriveRawEntry:
        """Register a custom PDF entry and its raw byte buffer."""
        pdf_bytes = content if content is not None else build_sample_pdf_bytes(title=name)
        checksum = md5_checksum or hashlib.md5(pdf_bytes).hexdigest()
        entry = DriveRawEntry(
            id=file_id,
            name=name,
            mime_type=PDF_MIME_TYPE,
            parent_id=parent_id,
            size_bytes=len(pdf_bytes),
            modified_time=modified_time,
            md5_checksum=checksum,
        )
        self._entries[file_id] = entry
        self._blobs[file_id] = bytes(pdf_bytes)
        return entry

    def add_docling_json(
        self,
        file_id: str,
        name: str,
        document: dict[str, Any] | None = None,
        parent_id: str = "root",
        *,
        modified_time: str = _DEFAULT_MODIFIED_TIME,
        md5_checksum: str | None = None,
    ) -> DriveRawEntry:
        """Register a custom `.docling.json` sidecar entry and its serialized JSON bytes."""
        stem = name[: -len(".docling.json")] if is_docling_sister_filename(name) else name
        doc_dict = (
            document
            if document is not None
            else build_sample_docling_dict(name=stem or "document", title=stem or "Document")
        )
        raw_bytes = json.dumps(doc_dict, separators=(",", ":"), sort_keys=True).encode("utf-8")
        checksum = md5_checksum or hashlib.md5(raw_bytes).hexdigest()
        entry = DriveRawEntry(
            id=file_id,
            name=name,
            mime_type=_JSON_MIME_TYPE,
            parent_id=parent_id,
            size_bytes=len(raw_bytes),
            modified_time=modified_time,
            md5_checksum=checksum,
        )
        self._entries[file_id] = entry
        self._blobs[file_id] = raw_bytes
        return entry

    def revoke_token(self, token: str) -> None:
        """Mark an access or refresh token as revoked for negative auth tests."""
        self._revoked_tokens.add(token.strip())

    def _validate_access_token(self, access_token: str) -> None:
        cleaned = access_token.strip() if access_token else ""
        if (
            not cleaned
            or cleaned in {"invalid", "expired", "revoked"}
            or cleaned.startswith(("expired:", "revoked:"))
            or cleaned in self._revoked_tokens
        ):
            raise DriveNotConnectedError("Fake Google Drive access token is missing or expired")

    def build_authorization_url(
        self,
        *,
        state: str,
        redirect_uri: str,
        code_challenge: str | None = None,
    ) -> str:
        if not state or not state.strip():
            raise DriveOAuthError("OAuth state must not be empty")
        if not redirect_uri or not redirect_uri.strip():
            raise DriveOAuthError("OAuth redirect_uri must not be empty")

        split = urlsplit(self._auth_uri)
        query_params = dict(parse_qsl(split.query, keep_blank_values=True))
        query_params.update(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri.strip(),
                "response_type": "code",
                "scope": " ".join(self._scopes),
                "state": state.strip(),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
            }
        )
        if code_challenge is not None and code_challenge.strip():
            query_params["code_challenge"] = code_challenge.strip()
            query_params["code_challenge_method"] = "S256"

        return urlunsplit(
            (split.scheme, split.netloc, split.path, urlencode(query_params), split.fragment)
        )

    async def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str | None = None,
    ) -> DriveOAuthTokens:
        del code_verifier
        if not code or not code.strip():
            raise DriveOAuthError("Authorization code must not be empty")
        if not redirect_uri or not redirect_uri.strip():
            raise DriveOAuthError("OAuth redirect_uri must not be empty")

        clean_code = code.strip()
        if clean_code == "invalid" or clean_code.startswith("error:"):
            raise DriveOAuthError(f"Fake OAuth code rejected: {clean_code}")

        email = self._default_account_email
        name = self._default_account_name
        if clean_code.startswith("fake-code:"):
            spec = clean_code.removeprefix("fake-code:").strip()
            if not spec:
                raise DriveOAuthError("fake-code:<email> requires a non-empty email")
            if ":" in spec:
                raw_email, raw_name = spec.split(":", 1)
                email = raw_email.strip() or self._default_account_email
                name = raw_name.strip() or _derive_display_name_from_email(email)
            else:
                email = spec
                name = _derive_display_name_from_email(email)

        self._token_counter += 1
        access_token = f"fake-access-{self._token_counter}:{email}"
        refresh_token = f"fake-refresh-{self._token_counter}:{email}"
        self._refresh_accounts[refresh_token] = (email, name)

        return DriveOAuthTokens(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=_DEFAULT_EXPIRES_AT,
            scopes=self._scopes,
            account_email=email,
            account_name=name,
        )

    async def refresh_access_token(self, refresh_token: str) -> DriveOAuthTokens:
        clean_refresh = refresh_token.strip() if refresh_token else ""
        if (
            not clean_refresh
            or clean_refresh in {"invalid", "revoked"}
            or clean_refresh.startswith(("error:", "revoked:"))
            or clean_refresh in self._revoked_tokens
        ):
            raise DriveOAuthError("Fake Google Drive refresh token is invalid or revoked")

        if clean_refresh in self._refresh_accounts:
            email, name = self._refresh_accounts[clean_refresh]
        elif ":" in clean_refresh:
            _, candidate_email = clean_refresh.split(":", 1)
            email = candidate_email.strip() or self._default_account_email
            name = _derive_display_name_from_email(email)
        else:
            email = self._default_account_email
            name = self._default_account_name

        self._token_counter += 1
        access_token = f"fake-access-{self._token_counter}:{email}"
        return DriveOAuthTokens(
            access_token=access_token,
            refresh_token=clean_refresh,
            expires_at=_DEFAULT_EXPIRES_AT,
            scopes=self._scopes,
            account_email=email,
            account_name=name,
        )

    async def list_folder_entries(
        self,
        access_token: str,
        *,
        folder_id: str = "root",
        page_token: str | None = None,
    ) -> tuple[list[DriveRawEntry], str | None]:
        self._validate_access_token(access_token)
        target_folder_id = folder_id.strip() if folder_id and folder_id.strip() else "root"

        folder_entry = self._entries.get(target_folder_id)
        if folder_entry is None or folder_entry.mime_type != DRIVE_FOLDER_MIME_TYPE:
            raise DriveFileNotFoundError(f"Fake Drive folder not found: {target_folder_id!r}")

        offset = 0
        if page_token is not None and page_token.strip():
            raw_token = page_token.strip()
            if not raw_token.startswith("offset:") or not raw_token[7:].isdigit():
                raise DriveError(f"Invalid fake Drive page_token: {page_token!r}")
            offset = int(raw_token[7:])

        matching = [
            entry
            for entry_id, entry in self._entries.items()
            if entry_id != "root"
            and entry.parent_id == target_folder_id
            and (
                entry.mime_type in {DRIVE_FOLDER_MIME_TYPE, PDF_MIME_TYPE}
                or is_docling_sister_filename(entry.name)
            )
        ]

        page = matching[offset : offset + self._page_size]
        next_offset = offset + self._page_size
        next_page_token = f"offset:{next_offset}" if next_offset < len(matching) else None
        return page, next_page_token

    async def get_entry_metadata(self, access_token: str, file_id: str) -> DriveRawEntry:
        self._validate_access_token(access_token)
        clean_id = file_id.strip() if file_id else ""
        entry = self._entries.get(clean_id)
        if entry is None:
            raise DriveFileNotFoundError(f"Fake Drive entry not found: {file_id!r}")
        return entry

    async def read_json_object(self, access_token: str, file_id: str) -> dict[str, Any]:
        self._validate_access_token(access_token)
        clean_id = file_id.strip() if file_id else ""
        entry = self._entries.get(clean_id)
        if entry is None or clean_id not in self._blobs:
            raise DriveFileNotFoundError(f"Fake Drive JSON file not found: {file_id!r}")

        try:
            parsed = json.loads(self._blobs[clean_id].decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise DriveError(f"Fake Drive file {file_id!r} does not contain valid JSON") from exc

        if not isinstance(parsed, dict):
            raise DriveError(f"Fake Drive file {file_id!r} JSON root must be an object")
        return parsed

    async def read_byte_range(
        self,
        access_token: str,
        file_id: str,
        *,
        start: int,
        end: int | None = None,
    ) -> DriveByteSlice:
        self._validate_access_token(access_token)
        byte_range = ByteRange(start=start, end=end)

        clean_id = file_id.strip() if file_id else ""
        entry = self._entries.get(clean_id)
        if entry is None or clean_id not in self._blobs:
            raise DriveFileNotFoundError(f"Fake Drive binary file not found: {file_id!r}")

        blob = self._blobs[clean_id]
        total_size = len(blob)
        if total_size <= 0 or byte_range.start >= total_size:
            raise InvalidByteRangeError(
                f"Range start {byte_range.start} is out of bounds for size {total_size}"
            )

        actual_end = (
            min(byte_range.end, total_size - 1) if byte_range.end is not None else total_size - 1
        )
        data = blob[byte_range.start : actual_end + 1]
        self.range_reads.append(
            RecordedRangeRead(file_id=clean_id, start=byte_range.start, end=actual_end)
        )
        return DriveByteSlice(
            data=data,
            start=byte_range.start,
            end=actual_end,
            total_size=total_size,
            mime_type=entry.mime_type,
            filename=entry.name,
        )
