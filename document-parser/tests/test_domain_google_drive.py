"""Unit tests for Google Drive domain models, Range parsing, OpenFeature entry, ports, and schema."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import TYPE_CHECKING, Any, get_args

import pytest

from domain.feature_flags import FLAG_CATALOG, FlagPrecondition, validate_flag_catalog
from domain.google_drive import (
    GDRIVE_URI_PREFIX,
    ByteRange,
    DriveByteSlice,
    DriveConnection,
    DriveDocumentLink,
    DriveError,
    DriveFileNotFoundError,
    DriveFolderItem,
    DriveFolderListing,
    DriveMode,
    DriveNotConnectedError,
    DriveOAuthError,
    DriveOAuthTokens,
    DrivePdfItem,
    DriveRawEntry,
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
from domain.ports import (
    DriveConnectionRepository,
    DriveDocumentLinkRepository,
    GoogleDriveClient,
    SecretBox,
)
from persistence import database

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


class TestGdriveUriHelpers:
    def test_drive_mode_literals(self) -> None:
        assert get_args(DriveMode) == ("disabled", "fake", "google")
        assert GDRIVE_URI_PREFIX == "gdrive://"

    def test_build_and_parse_gdrive_uri_roundtrip(self) -> None:
        uri = build_gdrive_uri("org-acme", "user-42", "1AbCdEfGhIjKlMnOp")
        assert uri == "gdrive://org-acme/user-42/1AbCdEfGhIjKlMnOp"
        assert is_gdrive_uri(uri) is True
        assert parse_gdrive_uri(uri) == ("org-acme", "user-42", "1AbCdEfGhIjKlMnOp")

    def test_parse_gdrive_uri_preserves_slashed_fake_file_id(self) -> None:
        uri = build_gdrive_uri("default", "system", "folder-a/report-1")
        assert parse_gdrive_uri(uri) == ("default", "system", "folder-a/report-1")

    @pytest.mark.parametrize(
        "uri",
        [
            "",
            "/app/uploads/report.pdf",
            "file:///tmp/report.pdf",
            "https://drive.google.com/file/d/123",
            "gdrive://",
            "gdrive://only-org",
            "gdrive://org-acme/user-42",
            "gdrive://org-acme/user-42/",
            "gdrive://org-acme//file-1",
            "gdrive:///user-42/file-1",
        ],
    )
    def test_parse_gdrive_uri_returns_none_on_non_gdrive_or_malformed_uris(self, uri: str) -> None:
        assert parse_gdrive_uri(uri) is None

    def test_is_gdrive_uri_distinguishes_scheme(self) -> None:
        assert is_gdrive_uri("gdrive://org/user/file") is True
        assert is_gdrive_uri("/var/data/uploads/doc.pdf") is False
        assert is_gdrive_uri("s3://bucket/doc.pdf") is False


class TestSisterDoclingNaming:
    @pytest.mark.parametrize(
        ("pdf_name", "expected"),
        [
            ("report.pdf", ("report.docling.json", "report.pdf.docling.json")),
            ("Report.PDF", ("Report.docling.json", "Report.PDF.docling.json")),
            ("q4.financials.Pdf", ("q4.financials.docling.json", "q4.financials.Pdf.docling.json")),
            ("README", ("README.docling.json",)),
            (".pdf", (".pdf.docling.json",)),
        ],
    )
    def test_sister_docling_candidates(self, pdf_name: str, expected: tuple[str, ...]) -> None:
        assert sister_docling_candidates(pdf_name) == expected

    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            ("report.docling.json", True),
            ("report.pdf.docling.json", True),
            ("ANNUAL_REPORT.DOCLING.JSON", True),
            ("report.json", False),
            ("report.pdf", False),
            ("docling.json", False),
        ],
    )
    def test_is_docling_sister_filename(self, filename: str, expected: bool) -> None:
        assert is_docling_sister_filename(filename) is expected


class TestByteRangeAndHttpRangeHeader:
    def test_byte_range_valid_and_frozen(self) -> None:
        open_ended = ByteRange(start=1024)
        assert open_ended.start == 1024
        assert open_ended.end is None

        bounded = ByteRange(start=0, end=511)
        assert bounded == ByteRange(0, 511)

        with pytest.raises(FrozenInstanceError):
            bounded.start = 10  # type: ignore[misc]

    @pytest.mark.parametrize(
        ("start", "end"),
        [
            (-1, None),
            (-5, 10),
            (100, 99),
        ],
    )
    def test_byte_range_rejects_negative_or_inverted_bounds(
        self, start: int, end: int | None
    ) -> None:
        with pytest.raises(InvalidByteRangeError) as exc_info:
            ByteRange(start=start, end=end)
        assert exc_info.value.http_status == 416

    @pytest.mark.parametrize("header", [None, "", "   "])
    def test_parse_http_range_header_returns_none_when_absent(self, header: str | None) -> None:
        assert parse_http_range_header(header, 2048) is None
        assert parse_http_range_header(header, 0) is None

    def test_parse_http_range_header_valid_explicit_open_suffix_and_clamped(self) -> None:
        # Standard explicit ranges
        assert parse_http_range_header("bytes=0-499", 2048) == (0, 499)
        assert parse_http_range_header("bytes=0-0", 2048) == (0, 0)
        assert parse_http_range_header("bytes=500-2047", 2048) == (500, 2047)
        assert parse_http_range_header("Bytes=10-20", 2048) == (10, 20)

        # Clamping end beyond total_size - 1
        assert parse_http_range_header("bytes=1500-99999", 2048) == (1500, 2047)

        # Open-ended range bytes=start-
        assert parse_http_range_header("bytes=1024-", 2048) == (1024, 2047)
        assert parse_http_range_header("bytes=2047-", 2048) == (2047, 2047)

        # Suffix range bytes=-suffix_len
        assert parse_http_range_header("bytes=-512", 2048) == (1536, 2047)
        assert parse_http_range_header("bytes=-1", 2048) == (2047, 2047)
        # Suffix larger than file clamps to entire representation per RFC 9110
        assert parse_http_range_header("bytes=-5000", 2048) == (0, 2047)

    @pytest.mark.parametrize(
        ("header", "total_size"),
        [
            ("bytes=0-10", 0),
            ("bytes=0-10", -100),
            ("bytes=2048-2050", 2048),
            ("bytes=2048-", 2048),
            ("bytes=5000-", 2048),
            ("bytes=500-100", 2048),
            ("bytes=-0", 2048),
            ("bytes=0-10, 20-30", 2048),
            ("items=0-10", 2048),
            ("bytes=", 2048),
            ("bytes=-", 2048),
            ("bytes=100", 2048),
            ("bytes=1-2-3", 2048),
            ("bytes=--50", 2048),
            ("bytes=abc-def", 2048),
            ("bytes=0-²", 2048),
            ("bytes=0 - 10", 2048),
        ],
    )
    def test_parse_http_range_header_raises_416_on_invalid_or_unsatisfiable(
        self, header: str, total_size: int
    ) -> None:
        with pytest.raises(InvalidByteRangeError) as exc_info:
            parse_http_range_header(header, total_size)
        assert exc_info.value.http_status == 416


class TestDomainEntitiesExceptionsAndFlag:
    def test_drive_exceptions_hierarchy_and_http_statuses(self) -> None:
        expected = [
            (DriveError("bad request"), 400),
            (DriveNotConnectedError("not connected"), 401),
            (DriveFileNotFoundError("missing"), 404),
            (DriveSisterNotFoundError("no sister"), 409),
            (InvalidByteRangeError("bad range"), 416),
            (DriveOAuthError("bad state"), 400),
        ]
        for err, status in expected:
            assert isinstance(err, DriveError)
            assert err.http_status == status

    def test_domain_value_objects_are_immutable(self) -> None:
        tokens = DriveOAuthTokens(
            access_token="at-1",
            refresh_token="rt-1",
            expires_at="2026-12-02T05:00:00Z",
            scopes=("https://www.googleapis.com/auth/drive.readonly",),
            account_email="alice@acme.example",
            account_name="Alice",
        )
        conn = DriveConnection(
            org_id="org-acme",
            user_id="alice",
            account_email=tokens.account_email,
            account_name=tokens.account_name,
            scopes=tokens.scopes,
            sealed_access_token="sealed:at-1",
            sealed_refresh_token="sealed:rt-1",
            token_expires_at=tokens.expires_at,
            created_at="2026-12-02T04:00:00Z",
            updated_at="2026-12-02T04:00:00Z",
        )
        raw = DriveRawEntry(
            id="f-1",
            name="report.pdf",
            mime_type="application/pdf",
            parent_id="root",
            size_bytes=4096,
            modified_time="2026-12-01T10:00:00Z",
            md5_checksum="abc123",
        )
        sister = DriveSisterFile(
            id="s-1",
            name="report.docling.json",
            size_bytes=1024,
            md5_checksum="def456",
        )
        folder = DriveFolderItem(id="dir-1", name="Contracts", parent_id="root")
        pdf = DrivePdfItem(
            id=raw.id,
            name=raw.name,
            parent_id=raw.parent_id,
            size_bytes=raw.size_bytes,
            modified_time=raw.modified_time,
            md5_checksum=raw.md5_checksum,
            has_docling_sister=True,
            sister_file=sister,
            opened_document_id="doc-1",
            opened_analysis_id="job-1",
        )
        listing = DriveFolderListing(
            folder_id="root",
            folders=(folder,),
            pdfs=(pdf,),
            next_page_token=None,
        )
        byte_slice = DriveByteSlice(data=b"%PDF-1.7", start=0, end=7, total_size=4096)
        link = DriveDocumentLink(
            org_id="org-acme",
            user_id="alice",
            drive_file_id="f-1",
            pdf_name="report.pdf",
            pdf_size_bytes=4096,
            sister_file_id="s-1",
            sister_md5="def456",
            document_id="doc-1",
            analysis_id="job-1",
        )

        assert conn.org_id == "org-acme"
        assert listing.pdfs[0].sister_file == sister
        assert byte_slice.mime_type == "application/pdf"
        assert byte_slice.filename == "document.pdf"
        assert link.created_at == ""

        with pytest.raises(FrozenInstanceError):
            pdf.has_docling_sister = False  # type: ignore[misc]

    def test_openfeature_google_drive_flag_spec(self) -> None:
        spec = FLAG_CATALOG["integrations.google_drive"]
        assert spec.key == "integrations.google_drive"
        assert spec.default is False
        assert (
            spec.description
            == "Google Drive folder tree browsing, sister .docling.json pairing, and zero-copy analysis view"
        )
        assert spec.preconditions == (FlagPrecondition("rag.pipeline", True),)
        assert spec.required_capability == "google_drive"
        assert spec.legacy_env_var == "GOOGLE_DRIVE_ENABLED"

        order = validate_flag_catalog(FLAG_CATALOG)
        assert order.index("rag.pipeline") < order.index("integrations.google_drive")

    def test_drive_ports_are_runtime_checkable(self) -> None:
        class _StubBox:
            def seal(self, plaintext: str) -> str:
                return f"enc:{plaintext}"

            def open(self, sealed: str) -> str:
                return sealed.removeprefix("enc:")

        class _StubClient:
            def build_authorization_url(
                self, *, state: str, redirect_uri: str, code_challenge: str | None = None
            ) -> str:
                return f"{redirect_uri}?state={state}"

            async def exchange_code(
                self, *, code: str, redirect_uri: str, code_verifier: str | None = None
            ) -> DriveOAuthTokens:
                return DriveOAuthTokens(access_token=code)

            async def refresh_access_token(self, refresh_token: str) -> DriveOAuthTokens:
                return DriveOAuthTokens(access_token=refresh_token)

            async def list_folder_entries(
                self, access_token: str, *, folder_id: str = "root", page_token: str | None = None
            ) -> tuple[list[DriveRawEntry], str | None]:
                return [], None

            async def get_entry_metadata(self, access_token: str, file_id: str) -> DriveRawEntry:
                return DriveRawEntry(
                    id=file_id, name="a.pdf", mime_type="application/pdf", parent_id="root"
                )

            async def read_json_object(self, access_token: str, file_id: str) -> dict[str, Any]:
                return {}

            async def read_byte_range(
                self, access_token: str, file_id: str, *, start: int, end: int | None = None
            ) -> DriveByteSlice:
                return DriveByteSlice(data=b"", start=start, end=end or start, total_size=1)

        class _StubConnRepo:
            async def get(self, org_id: str, user_id: str) -> DriveConnection | None:
                return None

            async def upsert(self, connection: DriveConnection) -> None:
                return None

            async def delete(self, org_id: str, user_id: str) -> bool:
                return False

        class _StubLinkRepo:
            async def get(
                self, org_id: str, user_id: str, drive_file_id: str
            ) -> DriveDocumentLink | None:
                return None

            async def list_for_files(
                self, org_id: str, user_id: str, drive_file_ids: Sequence[str]
            ) -> dict[str, DriveDocumentLink]:
                return {}

            async def find_by_document_id(self, document_id: str) -> DriveDocumentLink | None:
                return None

            async def upsert(self, link: DriveDocumentLink) -> None:
                return None

            async def delete_by_document_id(self, document_id: str) -> bool:
                return False

        assert isinstance(_StubBox(), SecretBox)
        assert isinstance(_StubClient(), GoogleDriveClient)
        assert isinstance(_StubConnRepo(), DriveConnectionRepository)
        assert isinstance(_StubLinkRepo(), DriveDocumentLinkRepository)


class TestGoogleDriveDatabaseSchema:
    @pytest.mark.asyncio
    async def test_init_db_creates_drive_tables_indexes_and_cascades(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_file = tmp_path / "drive_schema_test.db"
        monkeypatch.setattr(database, "DB_PATH", str(db_file))

        # Idempotent across repeated boots
        await database.init_db()
        await database.init_db()

        async with database.get_connection() as db:
            cursor = await db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN "
                "('drive_connections', 'drive_document_links')"
            )
            tables = {row["name"] for row in await cursor.fetchall()}
            assert tables == {"drive_connections", "drive_document_links"}

            cursor = await db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' "
                "AND tbl_name = 'drive_document_links'"
            )
            indexes = {row["name"] for row in await cursor.fetchall()}
            assert "idx_drive_document_links_document_id" in indexes

            # Verify drive_connections insert and primary key (org_id, user_id)
            await db.execute(
                """INSERT INTO drive_connections
                   (org_id, user_id, account_email, account_name, scopes_json,
                    sealed_access_token, sealed_refresh_token, token_expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "org-1",
                    "user-1",
                    "alice@acme.example",
                    "Alice",
                    '["drive.readonly"]',
                    "sealed-at",
                    "sealed-rt",
                    "2026-12-02T06:00:00Z",
                ),
            )

            # Verify drive_document_links foreign keys + ON DELETE CASCADE
            await db.execute(
                """INSERT INTO documents (id, filename, storage_path, lifecycle_state)
                   VALUES ('doc-drive-1', 'report.pdf', 'gdrive://org-1/user-1/f-1', 'Parsed')"""
            )
            await db.execute(
                """INSERT INTO analysis_jobs (id, document_id, status)
                   VALUES ('job-drive-1', 'doc-drive-1', 'COMPLETED')"""
            )
            await db.execute(
                """INSERT INTO drive_document_links
                   (org_id, user_id, drive_file_id, pdf_name, pdf_size_bytes,
                    sister_file_id, sister_md5, document_id, analysis_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "org-1",
                    "user-1",
                    "f-1",
                    "report.pdf",
                    4096,
                    "s-1",
                    "md5-abc",
                    "doc-drive-1",
                    "job-drive-1",
                ),
            )
            await db.commit()

            # Deleting parent document cascades to drive_document_links
            await db.execute("DELETE FROM documents WHERE id = 'doc-drive-1'")
            await db.commit()

            cursor = await db.execute("SELECT COUNT(*) AS cnt FROM drive_document_links")
            row = await cursor.fetchone()
            assert row is not None
            assert row["cnt"] == 0
