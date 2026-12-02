"""Google Drive infrastructure adapters (`GoogleDriveHttpClient` and `FakeGoogleDriveClient`)."""

from __future__ import annotations

from infra.google_drive.fake_client import (
    SEED_FOLDER_CONTRACTS_ID,
    SEED_FOLDER_RESEARCH_ID,
    SEED_OVERVIEW_DOCLING_ID,
    SEED_OVERVIEW_PDF_ID,
    SEED_PAPER_DOCLING_ID,
    SEED_PAPER_PDF_ID,
    SEED_RAW_SCAN_PDF_ID,
    FakeGoogleDriveClient,
    RecordedRangeRead,
    build_sample_docling_dict,
    build_sample_pdf_bytes,
)
from infra.google_drive.google_client import (
    DEFAULT_AUTH_URI,
    DEFAULT_DRIVE_API_BASE,
    DEFAULT_DRIVE_SCOPES,
    DEFAULT_TOKEN_URI,
    DEFAULT_USERINFO_URI,
    GoogleDriveHttpClient,
)

__all__ = [
    "DEFAULT_AUTH_URI",
    "DEFAULT_DRIVE_API_BASE",
    "DEFAULT_DRIVE_SCOPES",
    "DEFAULT_TOKEN_URI",
    "DEFAULT_USERINFO_URI",
    "SEED_FOLDER_CONTRACTS_ID",
    "SEED_FOLDER_RESEARCH_ID",
    "SEED_OVERVIEW_DOCLING_ID",
    "SEED_OVERVIEW_PDF_ID",
    "SEED_PAPER_DOCLING_ID",
    "SEED_PAPER_PDF_ID",
    "SEED_RAW_SCAN_PDF_ID",
    "FakeGoogleDriveClient",
    "GoogleDriveHttpClient",
    "RecordedRangeRead",
    "build_sample_docling_dict",
    "build_sample_pdf_bytes",
]
