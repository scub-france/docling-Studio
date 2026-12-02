"""Unit and integration tests for Google Drive v3 HTTP client and FakeGoogleDriveClient."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
import pypdfium2 as pdfium
import pytest

from domain.google_drive import (
    DRIVE_FOLDER_MIME_TYPE,
    PDF_MIME_TYPE,
    DriveError,
    DriveFileNotFoundError,
    DriveNotConnectedError,
    DriveOAuthError,
    InvalidByteRangeError,
    sister_docling_candidates,
)
from domain.ports import GoogleDriveClient
from infra.docling_importer import DoclingDocumentImporter
from infra.google_drive import (
    SEED_FOLDER_CONTRACTS_ID,
    SEED_FOLDER_RESEARCH_ID,
    SEED_OVERVIEW_DOCLING_ID,
    SEED_OVERVIEW_PDF_ID,
    SEED_PAPER_DOCLING_ID,
    SEED_PAPER_PDF_ID,
    SEED_RAW_SCAN_PDF_ID,
    FakeGoogleDriveClient,
    GoogleDriveHttpClient,
    RecordedRangeRead,
    build_sample_docling_dict,
    build_sample_pdf_bytes,
)
from infra.pdfium_lock import pdfium_lock


class TestPortConformance:
    def test_both_adapters_satisfy_google_drive_client_protocol(self) -> None:
        http_adapter = GoogleDriveHttpClient(client_id="cid", client_secret="csecret")
        fake_adapter = FakeGoogleDriveClient()

        assert isinstance(http_adapter, GoogleDriveClient)
        assert isinstance(fake_adapter, GoogleDriveClient)


class TestGoogleDriveHttpClientOAuth:
    def test_build_authorization_url_standard_and_pkce(self) -> None:
        client = GoogleDriveHttpClient(
            client_id="google-client-123",
            client_secret="google-secret-xyz",
        )
        url_no_pkce = client.build_authorization_url(
            state="opaque-state-1",
            redirect_uri="http://localhost:8000/api/google-drive/oauth/callback",
        )
        parsed = urlsplit(url_no_pkce)
        params = parse_qs(parsed.query)

        assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == (
            "https://accounts.google.com/o/oauth2/v2/auth"
        )
        assert params["client_id"] == ["google-client-123"]
        assert params["redirect_uri"] == ["http://localhost:8000/api/google-drive/oauth/callback"]
        assert params["response_type"] == ["code"]
        assert params["scope"] == ["https://www.googleapis.com/auth/drive.readonly"]
        assert params["state"] == ["opaque-state-1"]
        assert params["access_type"] == ["offline"]
        assert params["prompt"] == ["consent"]
        assert params["include_granted_scopes"] == ["true"]
        assert "code_challenge" not in params
        assert "code_challenge_method" not in params

        url_pkce = client.build_authorization_url(
            state="opaque-state-2",
            redirect_uri="http://localhost:8000/api/google-drive/oauth/callback",
            code_challenge="challenge_abc123",
        )
        pkce_params = parse_qs(urlsplit(url_pkce).query)
        assert pkce_params["code_challenge"] == ["challenge_abc123"]
        assert pkce_params["code_challenge_method"] == ["S256"]

    @pytest.mark.parametrize(
        ("client_id", "state", "redirect_uri"),
        [
            ("", "st", "http://localhost/cb"),
            ("cid", "", "http://localhost/cb"),
            ("cid", "   ", "http://localhost/cb"),
            ("cid", "st", ""),
        ],
    )
    def test_build_authorization_url_rejects_blank_inputs(
        self, client_id: str, state: str, redirect_uri: str
    ) -> None:
        client = GoogleDriveHttpClient(client_id=client_id, client_secret="sec")
        with pytest.raises(DriveOAuthError):
            client.build_authorization_url(state=state, redirect_uri=redirect_uri)

    @pytest.mark.asyncio
    async def test_exchange_code_with_pkce_and_userinfo(self) -> None:
        seen_requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_requests.append(request)
            if str(request.url) == "https://oauth2.googleapis.com/token":
                form = parse_qs(request.content.decode("utf-8"))
                assert form["client_id"] == ["cid-1"]
                assert form["client_secret"] == ["sec-1"]
                assert form["code"] == ["auth-code-789"]
                assert form["grant_type"] == ["authorization_code"]
                assert form["redirect_uri"] == ["http://localhost:3000/callback"]
                assert form["code_verifier"] == ["verifier-xyz"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "ya29.access-1",
                        "refresh_token": "1//refresh-1",
                        "expires_in": 3600,
                        "scope": "https://www.googleapis.com/auth/drive.readonly openid email",
                        "token_type": "Bearer",
                    },
                )
            if str(request.url) == "https://openidconnect.googleapis.com/v1/userinfo":
                assert request.headers["Authorization"] == "Bearer ya29.access-1"
                return httpx.Response(
                    200,
                    json={
                        "sub": "10987654321",
                        "email": "marie.curie@sorbonne.example",
                        "name": "Marie Curie",
                    },
                )
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient(
                client_id="cid-1",
                client_secret="sec-1",
                http_client=http_client,
            )
            tokens = await drive.exchange_code(
                code="auth-code-789",
                redirect_uri="http://localhost:3000/callback",
                code_verifier="verifier-xyz",
            )

        assert len(seen_requests) == 2
        assert tokens.access_token == "ya29.access-1"
        assert tokens.refresh_token == "1//refresh-1"
        assert tokens.expires_at is not None and tokens.expires_at.endswith("Z")
        assert tokens.scopes == (
            "https://www.googleapis.com/auth/drive.readonly",
            "openid",
            "email",
        )
        assert tokens.account_email == "marie.curie@sorbonne.example"
        assert tokens.account_name == "Marie Curie"

    @pytest.mark.asyncio
    async def test_refresh_access_token_preserves_refresh_token_when_userinfo_unavailable(
        self,
    ) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if str(request.url) == "https://oauth2.googleapis.com/token":
                form = parse_qs(request.content.decode("utf-8"))
                assert form["grant_type"] == ["refresh_token"]
                assert form["refresh_token"] == ["1//existing-refresh"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "ya29.refreshed-token",
                        "expires_in": 3599,
                    },
                )
            # Simulate drive.readonly-only token without OpenID userinfo access
            return httpx.Response(403, json={"error": "insufficient_scope"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient(
                client_id="cid-1",
                client_secret="sec-1",
                http_client=http_client,
            )
            tokens = await drive.refresh_access_token("1//existing-refresh")

        assert tokens.access_token == "ya29.refreshed-token"
        assert tokens.refresh_token == "1//existing-refresh"
        assert tokens.account_email is None
        assert tokens.account_name is None
        assert tokens.scopes == ("https://www.googleapis.com/auth/drive.readonly",)

    @pytest.mark.asyncio
    async def test_oauth_token_http_failure_maps_to_drive_oauth_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            del request
            return httpx.Response(
                400,
                json={
                    "error": "invalid_grant",
                    "error_description": "Bad Request: Code was already redeemed.",
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient(
                client_id="cid-1",
                client_secret="sec-1",
                http_client=http_client,
            )
            with pytest.raises(DriveOAuthError, match="invalid_grant") as exc_info:
                await drive.exchange_code(
                    code="used-code",
                    redirect_uri="http://localhost:3000/callback",
                )
            assert exc_info.value.http_status == 400

            with pytest.raises(DriveOAuthError, match="invalid_grant"):
                await drive.refresh_access_token("revoked-refresh-token")


class TestGoogleDriveHttpClientFilesAndRangeStreaming:
    @pytest.mark.asyncio
    async def test_list_folder_entries_builds_exact_query_escapes_id_and_never_downloads_media(
        self,
    ) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            assert request.url.path == "/drive/v3/files"
            assert request.url.params.get("alt") != "media"
            assert request.headers["Authorization"] == "Bearer ya29.valid"
            assert request.url.params["q"] == (
                "'team\\'s\\\\folder' in parents and trashed = false and "
                "(mimeType = 'application/vnd.google-apps.folder' or "
                "mimeType = 'application/pdf' or "
                "name contains '.docling.json')"
            )
            assert request.url.params["fields"] == (
                "nextPageToken,files(id,name,mimeType,parents,size,modifiedTime,md5Checksum)"
            )
            assert request.url.params["pageSize"] == "200"
            assert request.url.params["supportsAllDrives"] == "true"
            assert request.url.params["includeItemsFromAllDrives"] == "true"
            assert request.url.params["pageToken"] == "tok-page-1"
            return httpx.Response(
                200,
                json={
                    "nextPageToken": "tok-page-2",
                    "files": [
                        {
                            "id": "sub-1",
                            "name": "Q4 Reports",
                            "mimeType": DRIVE_FOLDER_MIME_TYPE,
                            "parents": ["team's\\folder"],
                            "modifiedTime": "2026-12-01T08:00:00Z",
                        },
                        {
                            "id": "pdf-1",
                            "name": "summary.pdf",
                            "mimeType": PDF_MIME_TYPE,
                            "parents": ["team's\\folder"],
                            "size": "8192",
                            "modifiedTime": "2026-12-01T09:00:00Z",
                            "md5Checksum": "md5pdf1",
                        },
                        {
                            "id": "sis-1",
                            "name": "summary.docling.json",
                            "mimeType": "application/json",
                            "parents": ["team's\\folder"],
                            "size": "1536",
                            "modifiedTime": "2026-12-01T09:01:00Z",
                            "md5Checksum": "md5sis1",
                        },
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient(
                client_id="cid",
                client_secret="sec",
                http_client=http_client,
            )
            entries, next_token = await drive.list_folder_entries(
                "ya29.valid",
                folder_id="team's\\folder",
                page_token="tok-page-1",
            )

        assert len(captured) == 1
        assert next_token == "tok-page-2"
        assert len(entries) == 3
        assert entries[0].id == "sub-1"
        assert entries[0].size_bytes is None
        assert entries[1].id == "pdf-1"
        assert entries[1].size_bytes == 8192
        assert entries[1].md5_checksum == "md5pdf1"
        assert entries[2].name == "summary.docling.json"

    @pytest.mark.asyncio
    async def test_get_entry_metadata_and_read_json_object(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["Authorization"] == "Bearer ya29.valid"
            assert request.url.params["supportsAllDrives"] == "true"
            if request.url.params.get("alt") == "media":
                assert request.url.path == "/drive/v3/files/sis-42"
                return httpx.Response(
                    200,
                    json={"schema_name": "DoclingDocument", "name": "demo"},
                )
            assert request.url.path == "/drive/v3/files/pdf-42"
            assert (
                request.url.params["fields"]
                == "id,name,mimeType,parents,size,modifiedTime,md5Checksum"
            )
            return httpx.Response(
                200,
                json={
                    "id": "pdf-42",
                    "name": "demo.pdf",
                    "mimeType": PDF_MIME_TYPE,
                    "parents": ["root"],
                    "size": "4096",
                    "modifiedTime": "2026-12-01T12:00:00Z",
                    "md5Checksum": "deadbeef",
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient("cid", "sec", http_client=http_client)
            meta = await drive.get_entry_metadata("ya29.valid", "pdf-42")
            sidecar = await drive.read_json_object("ya29.valid", "sis-42")

        assert meta.id == "pdf-42"
        assert meta.name == "demo.pdf"
        assert meta.size_bytes == 4096
        assert meta.md5_checksum == "deadbeef"
        assert sidecar == {"schema_name": "DoclingDocument", "name": "demo"}

    @pytest.mark.asyncio
    async def test_read_byte_range_206_content_range_and_open_ended_range(self) -> None:
        fake_pdf = bytes(range(256)) * 16  # 4096 bytes
        seen_ranges: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/drive/v3/files/file-pdf-99"
            assert request.url.params["alt"] == "media"
            assert request.url.params["supportsAllDrives"] == "true"
            assert request.headers["Authorization"] == "Bearer ya29.stream"
            range_hdr = request.headers["Range"]
            seen_ranges.append(range_hdr)
            if range_hdr == "bytes=0-255":
                return httpx.Response(
                    206,
                    content=fake_pdf[0:256],
                    headers={
                        "Content-Type": "application/pdf",
                        "Content-Range": "bytes 0-255/4096",
                        "Content-Disposition": 'attachment; filename="quarterly-report.pdf"',
                    },
                )
            if range_hdr == "bytes=4000-":
                return httpx.Response(
                    206,
                    content=fake_pdf[4000:4096],
                    headers={
                        "Content-Type": "application/pdf",
                        "Content-Range": "bytes 4000-4095/4096",
                    },
                )
            return httpx.Response(416, headers={"Content-Range": "bytes */4096"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient("cid", "sec", http_client=http_client)
            first_slice = await drive.read_byte_range(
                "ya29.stream",
                "file-pdf-99",
                start=0,
                end=255,
            )
            tail_slice = await drive.read_byte_range(
                "ya29.stream",
                "file-pdf-99",
                start=4000,
                end=None,
            )

        assert seen_ranges == ["bytes=0-255", "bytes=4000-"]
        assert first_slice.data == fake_pdf[0:256]
        assert len(first_slice.data) == 256
        assert first_slice.start == 0
        assert first_slice.end == 255
        assert first_slice.total_size == 4096
        assert first_slice.mime_type == PDF_MIME_TYPE
        assert first_slice.filename == "quarterly-report.pdf"

        assert tail_slice.data == fake_pdf[4000:4096]
        assert tail_slice.start == 4000
        assert tail_slice.end == 4095
        assert tail_slice.total_size == 4096
        assert tail_slice.filename == "document.pdf"

    @pytest.mark.asyncio
    async def test_read_byte_range_resolves_unknown_total_via_metadata(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.params.get("alt") == "media":
                return httpx.Response(
                    206,
                    content=b"%PDF-1.4",
                    headers={
                        "Content-Type": "application/pdf",
                        "Content-Range": "bytes 0-7/*",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "id": "f-star",
                    "name": "unknown-total.pdf",
                    "mimeType": PDF_MIME_TYPE,
                    "parents": ["root"],
                    "size": "2048",
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient("cid", "sec", http_client=http_client)
            chunk = await drive.read_byte_range("ya29.ok", "f-star", start=0, end=7)

        assert chunk.data == b"%PDF-1.4"
        assert chunk.start == 0
        assert chunk.end == 7
        assert chunk.total_size == 2048
        assert chunk.filename == "unknown-total.pdf"

    @pytest.mark.asyncio
    async def test_error_translation_401_404_416_and_invalid_bounds(self) -> None:
        call_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            path = request.url.path
            if path.endswith("/unauth"):
                return httpx.Response(
                    401,
                    json={"error": {"code": 401, "message": "Invalid Credentials"}},
                )
            if path.endswith("/missing"):
                return httpx.Response(
                    404,
                    json={"error": {"code": 404, "message": "File not found: missing"}},
                )
            if path.endswith("/bad-range"):
                return httpx.Response(
                    416,
                    headers={"Content-Range": "bytes */1024"},
                    text="Requested Range Not Satisfiable",
                )
            return httpx.Response(500, json={"error": {"message": "Backend Error"}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            drive = GoogleDriveHttpClient("cid", "sec", http_client=http_client)

            # Empty token fails before hitting transport
            with pytest.raises(DriveNotConnectedError):
                await drive.get_entry_metadata("   ", "any-id")
            assert call_count == 0

            # Negative/inverted ByteRange fails before hitting transport
            with pytest.raises(InvalidByteRangeError):
                await drive.read_byte_range("ya29.tok", "any-id", start=50, end=10)
            assert call_count == 0

            # 401 -> DriveNotConnectedError
            with pytest.raises(DriveNotConnectedError, match="Invalid Credentials") as exc_401:
                await drive.get_entry_metadata("ya29.expired", "unauth")
            assert exc_401.value.http_status == 401

            # 404 -> DriveFileNotFoundError
            with pytest.raises(DriveFileNotFoundError, match="File not found") as exc_404:
                await drive.get_entry_metadata("ya29.valid", "missing")
            assert exc_404.value.http_status == 404

            with pytest.raises(DriveFileNotFoundError):
                await drive.read_byte_range("ya29.valid", "missing", start=0, end=63)

            # 416 -> InvalidByteRangeError
            with pytest.raises(InvalidByteRangeError) as exc_416:
                await drive.read_byte_range("ya29.valid", "bad-range", start=2048, end=4095)
            assert exc_416.value.http_status == 416

            # 500 -> base DriveError
            with pytest.raises(DriveError, match="Backend Error"):
                await drive.read_json_object("ya29.valid", "boom")


class TestFakeGoogleDriveClientEndToEnd:
    @pytest.mark.asyncio
    async def test_preseeded_hierarchy_sister_pairing_and_empty_folder(self) -> None:
        fake = FakeGoogleDriveClient()
        tokens = await fake.exchange_code(
            code="fake-code:ada.lovelace@analytical.example",
            redirect_uri="http://localhost:8000/api/google-drive/oauth/callback",
        )
        assert tokens.account_email == "ada.lovelace@analytical.example"
        assert tokens.account_name == "Ada Lovelace"
        assert tokens.refresh_token is not None

        root_entries, root_next = await fake.list_folder_entries(
            tokens.access_token, folder_id="root"
        )
        assert root_next is None
        by_id = {entry.id: entry for entry in root_entries}
        assert set(by_id) == {
            SEED_FOLDER_RESEARCH_ID,
            SEED_FOLDER_CONTRACTS_ID,
            SEED_OVERVIEW_PDF_ID,
            SEED_OVERVIEW_DOCLING_ID,
            SEED_RAW_SCAN_PDF_ID,
        }
        assert by_id[SEED_FOLDER_RESEARCH_ID].name == "Research Papers"
        assert by_id[SEED_FOLDER_RESEARCH_ID].mime_type == DRIVE_FOLDER_MIME_TYPE
        assert by_id[SEED_FOLDER_CONTRACTS_ID].name == "Contracts"
        assert by_id[SEED_OVERVIEW_PDF_ID].name == "studio-overview.pdf"
        assert by_id[SEED_OVERVIEW_DOCLING_ID].name == "studio-overview.docling.json"
        assert by_id[SEED_RAW_SCAN_PDF_ID].name == "unprocessed-scan.pdf"

        # Verify unprocessed-scan.pdf has NO sister .docling.json in root
        root_names = {entry.name for entry in root_entries}
        for candidate in sister_docling_candidates(by_id[SEED_RAW_SCAN_PDF_ID].name):
            assert candidate not in root_names
        assert any(
            candidate in root_names
            for candidate in sister_docling_candidates(by_id[SEED_OVERVIEW_PDF_ID].name)
        )

        # Research Papers folder contains attention-paper.pdf + sister
        research_entries, research_next = await fake.list_folder_entries(
            tokens.access_token, folder_id=SEED_FOLDER_RESEARCH_ID
        )
        assert research_next is None
        assert {entry.id for entry in research_entries} == {
            SEED_PAPER_PDF_ID,
            SEED_PAPER_DOCLING_ID,
        }

        # Contracts folder exists and is empty
        contracts_entries, contracts_next = await fake.list_folder_entries(
            tokens.access_token, folder_id=SEED_FOLDER_CONTRACTS_ID
        )
        assert contracts_entries == []
        assert contracts_next is None

    @pytest.mark.asyncio
    async def test_seeded_docling_sidecars_deserialize_cleanly_via_importer(self) -> None:
        fake = FakeGoogleDriveClient()
        importer = DoclingDocumentImporter()

        for sidecar_id, expected_heading in [
            (SEED_OVERVIEW_DOCLING_ID, "Workspace Overview"),
            (SEED_PAPER_DOCLING_ID, "Abstract"),
        ]:
            raw_dict = await fake.read_json_object("valid-token", sidecar_id)
            conversion = importer.deserialize(raw_dict)

            assert conversion.page_count == 2
            assert len(conversion.pages) == 2
            assert conversion.skipped_items == 0
            assert expected_heading in conversion.content_markdown
            assert conversion.content_html
            assert conversion.document_json
            assert len(conversion.pages[0].elements) >= 2
            assert len(conversion.pages[1].elements) >= 2

    @pytest.mark.asyncio
    async def test_seeded_pdfs_are_real_multipage_pdfs_readable_by_pdfium(self) -> None:
        fake = FakeGoogleDriveClient()
        meta = await fake.get_entry_metadata("valid-token", SEED_OVERVIEW_PDF_ID)
        assert meta.size_bytes is not None
        assert 2048 <= meta.size_bytes <= 8192

        full_slice = await fake.read_byte_range(
            "valid-token",
            SEED_OVERVIEW_PDF_ID,
            start=0,
            end=meta.size_bytes - 1,
        )
        assert full_slice.data.startswith(b"%PDF-1.4\n")
        assert full_slice.data.endswith(b"%%EOF\n")

        with pdfium_lock:
            pdf = pdfium.PdfDocument(full_slice.data)
            try:
                assert len(pdf) == 2
                w0, h0 = pdf.get_page_size(0)
                w1, h1 = pdf.get_page_size(1)
                assert (w0, h0) == (612.0, 792.0)
                assert (w1, h1) == (612.0, 792.0)
            finally:
                pdf.close()

    @pytest.mark.asyncio
    async def test_zero_copy_byte_range_slicing_and_telemetry(self) -> None:
        fake = FakeGoogleDriveClient()
        expected_pdf = build_sample_pdf_bytes(title="Docling Studio Overview")
        total = len(expected_pdf)

        # Reading sister JSON + multiple PDF slices must NEVER trigger a full PDF download
        _ = await fake.read_json_object("valid-token", SEED_OVERVIEW_DOCLING_ID)
        header_slice = await fake.read_byte_range(
            "valid-token", SEED_OVERVIEW_PDF_ID, start=0, end=127
        )
        middle_slice = await fake.read_byte_range(
            "valid-token", SEED_OVERVIEW_PDF_ID, start=256, end=767
        )
        clamped_tail_slice = await fake.read_byte_range(
            "valid-token", SEED_OVERVIEW_PDF_ID, start=total - 64, end=total + 5000
        )
        open_tail_slice = await fake.read_byte_range(
            "valid-token", SEED_OVERVIEW_PDF_ID, start=total - 32
        )

        assert header_slice.data == expected_pdf[0:128]
        assert (header_slice.start, header_slice.end, header_slice.total_size) == (0, 127, total)
        assert header_slice.filename == "studio-overview.pdf"
        assert header_slice.mime_type == PDF_MIME_TYPE

        assert middle_slice.data == expected_pdf[256:768]
        assert (middle_slice.start, middle_slice.end) == (256, 767)

        assert clamped_tail_slice.data == expected_pdf[total - 64 : total]
        assert (clamped_tail_slice.start, clamped_tail_slice.end) == (total - 64, total - 1)

        assert open_tail_slice.data == expected_pdf[total - 32 : total]
        assert (open_tail_slice.start, open_tail_slice.end) == (total - 32, total - 1)

        assert fake.full_downloads_count == 0
        assert fake.range_reads_count == 4
        assert fake.range_reads == [
            RecordedRangeRead(SEED_OVERVIEW_PDF_ID, 0, 127),
            RecordedRangeRead(SEED_OVERVIEW_PDF_ID, 256, 767),
            RecordedRangeRead(SEED_OVERVIEW_PDF_ID, total - 64, total - 1),
            RecordedRangeRead(SEED_OVERVIEW_PDF_ID, total - 32, total - 1),
        ]
        # Tuple equality works seamlessly for downstream tests too
        assert fake.range_reads[0] == (SEED_OVERVIEW_PDF_ID, 0, 127)

        # Out-of-bounds, negative, or missing ranges raise expected domain errors
        with pytest.raises(InvalidByteRangeError):
            await fake.read_byte_range(
                "valid-token", SEED_OVERVIEW_PDF_ID, start=total, end=total + 10
            )
        with pytest.raises(InvalidByteRangeError):
            await fake.read_byte_range("valid-token", SEED_OVERVIEW_PDF_ID, start=-1, end=10)
        with pytest.raises(InvalidByteRangeError):
            await fake.read_byte_range("valid-token", SEED_OVERVIEW_PDF_ID, start=20, end=10)
        with pytest.raises(DriveFileNotFoundError):
            await fake.read_byte_range("valid-token", "nonexistent-file", start=0, end=15)
        with pytest.raises(DriveFileNotFoundError):
            await fake.read_byte_range("valid-token", SEED_FOLDER_RESEARCH_ID, start=0, end=15)

    @pytest.mark.asyncio
    async def test_custom_folder_pdf_docling_registration_pagination_and_oauth_refresh(
        self,
    ) -> None:
        fake = FakeGoogleDriveClient(seed_defaults=False, page_size=2)

        url = fake.build_authorization_url(
            state="st-custom",
            redirect_uri="http://localhost:8000/cb",
            code_challenge="pkce-123",
        )
        qs = parse_qs(urlsplit(url).query)
        assert qs["state"] == ["st-custom"]
        assert qs["code_challenge"] == ["pkce-123"]
        assert qs["code_challenge_method"] == ["S256"]

        initial_tokens = await fake.exchange_code(
            code="default-dev-code",
            redirect_uri="http://localhost:8000/cb",
        )
        assert initial_tokens.account_email == "dev.user@docling.local"
        assert initial_tokens.refresh_token is not None

        refreshed = await fake.refresh_access_token(initial_tokens.refresh_token)
        assert refreshed.access_token != initial_tokens.access_token
        assert refreshed.account_email == "dev.user@docling.local"

        fake.add_folder("fld_legal", "Legal Archive", parent_id="root")
        fake.add_pdf("pdf_nda", "mutual-nda.pdf", parent_id="fld_legal")
        fake.add_docling_json(
            "sis_nda",
            "mutual-nda.docling.json",
            document=build_sample_docling_dict(name="mutual-nda", title="Mutual NDA"),
            parent_id="fld_legal",
        )
        fake.add_pdf("pdf_msa", "master-agreement.pdf", parent_id="fld_legal")

        page1, next_tok = await fake.list_folder_entries(
            refreshed.access_token, folder_id="fld_legal"
        )
        assert len(page1) == 2
        assert next_tok == "offset:2"

        page2, final_tok = await fake.list_folder_entries(
            refreshed.access_token, folder_id="fld_legal", page_token=next_tok
        )
        assert len(page2) == 1
        assert final_tok is None

        nda_doc = await fake.read_json_object(refreshed.access_token, "sis_nda")
        deserialized = DoclingDocumentImporter().deserialize(nda_doc)
        assert "Mutual NDA" in deserialized.content_markdown

        fake.revoke_token(refreshed.access_token)
        with pytest.raises(DriveNotConnectedError):
            await fake.list_folder_entries(refreshed.access_token, folder_id="fld_legal")

        fake.revoke_token(initial_tokens.refresh_token)
        with pytest.raises(DriveOAuthError):
            await fake.refresh_access_token(initial_tokens.refresh_token)
