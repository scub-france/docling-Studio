"""Domain models, URI helpers, RFC 9110 byte-range parsing, and errors for Google Drive.

Pure Python standard-library module defining multi-tenant `gdrive://` storage
URIs, sister `.docling.json` naming rules, HTTP `Range` parsing, OAuth/folder
value objects, and domain exceptions with HTTP status semantics. External HTTP,
OAuth, and encryption libraries stay behind ports in `domain.ports`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

DriveMode = Literal["disabled", "fake", "google"]

GDRIVE_URI_PREFIX = "gdrive://"
DRIVE_FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
PDF_MIME_TYPE = "application/pdf"
DOCLING_SISTER_SUFFIX = ".docling.json"


class DriveError(Exception):
    """Base domain error for Google Drive integration failures."""

    http_status: int = 400


class DriveNotConnectedError(DriveError):
    """Raised when the caller has no active or refreshable Google Drive connection."""

    http_status: int = 401


class DriveFileNotFoundError(DriveError):
    """Raised when a requested Google Drive file or folder does not exist or is inaccessible."""

    http_status: int = 404


class DriveSisterNotFoundError(DriveError):
    """Raised when attempting to open a Drive PDF that has no paired `.docling.json` sister."""

    http_status: int = 409


class InvalidByteRangeError(DriveError):
    """Raised when an HTTP `Range` header or `ByteRange` is malformed or unsatisfiable."""

    http_status: int = 416


class DriveOAuthError(DriveError):
    """Raised when OAuth state validation, code exchange, or token refresh fails."""

    http_status: int = 400


def build_gdrive_uri(org_id: str, user_id: str, file_id: str) -> str:
    """Construct a canonical tenant- and user-scoped Google Drive storage URI."""
    return f"{GDRIVE_URI_PREFIX}{org_id}/{user_id}/{file_id}"


def parse_gdrive_uri(uri: str) -> tuple[str, str, str] | None:
    """Parse `gdrive://<org_id>/<user_id>/<file_id>` into `(org_id, user_id, file_id)`.

    Returns `None` when `uri` does not start with `gdrive://` or is missing any
    of the three non-empty path segments.
    """
    if not uri.startswith(GDRIVE_URI_PREFIX):
        return None
    parts = uri[len(GDRIVE_URI_PREFIX) :].split("/", 2)
    if len(parts) != 3 or not all(parts):
        return None
    return parts[0], parts[1], parts[2]


def is_gdrive_uri(uri: str) -> bool:
    """Return `True` when `uri` uses the `gdrive://` storage scheme."""
    return uri.startswith(GDRIVE_URI_PREFIX)


def sister_docling_candidates(pdf_name: str) -> tuple[str, ...]:
    """Return ordered candidate sister `.docling.json` filenames for `pdf_name`.

    For `"report.pdf"` (case-insensitive `.pdf`), returns
    `("report.docling.json", "report.pdf.docling.json")`.
    """
    if len(pdf_name) > 4 and pdf_name.lower().endswith(".pdf"):
        stem = pdf_name[:-4]
        return (f"{stem}{DOCLING_SISTER_SUFFIX}", f"{pdf_name}{DOCLING_SISTER_SUFFIX}")
    return (f"{pdf_name}{DOCLING_SISTER_SUFFIX}",)


def is_docling_sister_filename(name: str) -> bool:
    """Return `True` if `name` ends with `.docling.json` (case-insensitive)."""
    return name.lower().endswith(DOCLING_SISTER_SUFFIX)


@dataclass(frozen=True)
class ByteRange:
    """Inclusive byte range `[start, end]` (`end=None` means open-ended to EOF)."""

    start: int
    end: int | None = None

    def __post_init__(self) -> None:
        if self.start < 0:
            raise InvalidByteRangeError(f"ByteRange start must be >= 0, got {self.start}")
        if self.end is not None and self.end < self.start:
            raise InvalidByteRangeError(
                f"ByteRange end ({self.end}) must be >= start ({self.start})"
            )


def _is_ascii_digits(value: str) -> bool:
    return bool(value) and value.isascii() and value.isdigit()


def parse_http_range_header(range_header: str | None, total_size: int) -> tuple[int, int] | None:
    """Parse an RFC 9110 single `bytes=` HTTP `Range` header against `total_size`.

    Returns:
        - `None` when `range_header` is `None` or blank.
        - Inclusive `(start, end)` clamped to `total_size - 1` for valid single ranges
          (`bytes=start-end`, `bytes=start-`, or `bytes=-suffix_len`).

    Raises:
        InvalidByteRangeError: (HTTP 416) when `total_size <= 0`, unit is not `bytes`,
            multiple ranges are requested, syntax is malformed, `end < start`,
            suffix length is `0`, or `start >= total_size`.
    """
    if range_header is None or not range_header.strip():
        return None

    if total_size <= 0:
        raise InvalidByteRangeError(
            f"Cannot satisfy byte range against empty resource (size={total_size})"
        )

    raw = range_header.strip()
    if not raw.lower().startswith("bytes="):
        raise InvalidByteRangeError(f"Unsupported or malformed Range header: {range_header!r}")

    spec = raw[6:].strip()
    if not spec or "," in spec or spec.count("-") != 1:
        raise InvalidByteRangeError(
            f"Only a single RFC 9110 byte range is supported, got: {range_header!r}"
        )

    start_str, end_str = spec.split("-", 1)
    if not start_str and not end_str:
        raise InvalidByteRangeError(f"Empty byte range bounds in header: {range_header!r}")

    # Suffix range: bytes=-suffix_len
    if not start_str:
        if not _is_ascii_digits(end_str):
            raise InvalidByteRangeError(f"Invalid suffix byte range: {range_header!r}")
        suffix_len = int(end_str)
        if suffix_len <= 0:
            raise InvalidByteRangeError(f"Suffix byte range length must be > 0: {range_header!r}")
        if suffix_len >= total_size:
            return 0, total_size - 1
        return total_size - suffix_len, total_size - 1

    if not _is_ascii_digits(start_str):
        raise InvalidByteRangeError(f"Invalid start byte position: {range_header!r}")
    start = int(start_str)
    if start >= total_size:
        raise InvalidByteRangeError(f"Range start {start} is out of bounds for size {total_size}")

    # Open-ended range: bytes=start-
    if not end_str:
        return start, total_size - 1

    # Explicit range: bytes=start-end
    if not _is_ascii_digits(end_str):
        raise InvalidByteRangeError(f"Invalid end byte position: {range_header!r}")
    end = int(end_str)
    if end < start:
        raise InvalidByteRangeError(f"Range end {end} is smaller than range start {start}")
    return start, min(end, total_size - 1)


@dataclass(frozen=True)
class DriveOAuthTokens:
    """Plaintext OAuth token bundle returned during code exchange or refresh."""

    access_token: str
    refresh_token: str | None = None
    expires_at: str | None = None
    scopes: tuple[str, ...] = ()
    account_email: str | None = None
    account_name: str | None = None


@dataclass(frozen=True)
class DriveConnection:
    """Persisted per-(org, user) Google Drive connection with sealed tokens."""

    org_id: str
    user_id: str
    account_email: str | None
    account_name: str | None
    scopes: tuple[str, ...]
    sealed_access_token: str
    sealed_refresh_token: str | None = None
    token_expires_at: str | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class DriveRawEntry:
    """Raw Google Drive file or folder metadata entry returned by the Drive client."""

    id: str
    name: str
    mime_type: str
    parent_id: str
    size_bytes: int | None = None
    modified_time: str | None = None
    md5_checksum: str | None = None


@dataclass(frozen=True)
class DriveSisterFile:
    """Metadata of a paired `.docling.json` sister file sitting beside a Drive PDF."""

    id: str
    name: str
    size_bytes: int | None = None
    modified_time: str | None = None
    md5_checksum: str | None = None


@dataclass(frozen=True)
class DriveFolderItem:
    """Child folder item within a Google Drive folder listing."""

    id: str
    name: str
    parent_id: str
    modified_time: str | None = None


@dataclass(frozen=True)
class DrivePdfItem:
    """PDF item in a Drive folder listing with sister `.docling.json` pairing status."""

    id: str
    name: str
    parent_id: str
    size_bytes: int | None
    modified_time: str | None
    md5_checksum: str | None
    has_docling_sister: bool
    sister_file: DriveSisterFile | None = None
    opened_document_id: str | None = None
    opened_analysis_id: str | None = None


@dataclass(frozen=True)
class DriveFolderListing:
    """Paginated folder contents partitioned into child folders and paired PDFs."""

    folder_id: str
    folders: tuple[DriveFolderItem, ...]
    pdfs: tuple[DrivePdfItem, ...]
    next_page_token: str | None = None


@dataclass(frozen=True)
class DriveByteSlice:
    """Zero-copy byte slice streamed from Google Drive for HTTP 200/206 responses."""

    data: bytes
    start: int
    end: int
    total_size: int
    mime_type: str = PDF_MIME_TYPE
    filename: str = "document.pdf"


@dataclass(frozen=True)
class DriveDocumentLink:
    """Persistent link between a user's Google Drive PDF + sister file and local workspace rows."""

    org_id: str
    user_id: str
    drive_file_id: str
    pdf_name: str
    pdf_size_bytes: int | None
    sister_file_id: str
    sister_md5: str | None
    document_id: str
    analysis_id: str
    created_at: str = ""
    updated_at: str = ""
