"""End-to-end multitenant Google Drive OAuth2, sister `.docling.json` pairing, and zero-copy HTTP Range suite.

Exercises the complete FastAPI lifespan wiring (`create_app` -> `AppStateBuilder` ->
`FakeOidcProvider` + `OidcJwksTokenVerifier` + `EnvAndRuleProvider` + `OpenFeatureAdapter` +
`FeatureFlagService` + `FakeGoogleDriveClient` + `FernetBox` + SQLite `drive_connections` /
`drive_document_links` + `/api/drive/*` + `/api/documents/{id}/export?format=pdf` +
`/api/documents/{id}/pages` + `DELETE /api/documents/{id}`) with zero mocked domain services.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

import openfeature.api
import pytest
from fastapi.testclient import TestClient

import persistence.database as db_module
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.google_drive import (
    SEED_FOLDER_CONTRACTS_ID,
    SEED_FOLDER_RESEARCH_ID,
    SEED_OVERVIEW_DOCLING_ID,
    SEED_OVERVIEW_PDF_ID,
    SEED_PAPER_PDF_ID,
    SEED_RAW_SCAN_PDF_ID,
    FakeGoogleDriveClient,
    GoogleDriveHttpClient,
)
from infra.secrets import FernetBox, StoreSecretKeyMissingError, reset_fernet_box
from infra.settings import Settings
from main import create_app

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_OIDC_REDIRECT_URI = "http://localhost/auth/callback"
_DRIVE_REDIRECT_URI = "http://localhost/drive/oauth/callback"
_CLIENT_ID = "docling-studio"


@pytest.fixture(autouse=True)
def _isolated_db_and_openfeature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "gdrive_e2e.db"))
    monkeypatch.delenv("STORE_SECRET_KEY", raising=False)
    reset_fernet_box()
    openfeature.api.shutdown()
    yield
    reset_fernet_box()
    openfeature.api.shutdown()


def _pkce_pair(seed: str) -> tuple[str, str]:
    verifier = f"pkce-verifier-{seed}-0123456789abcdefghijklmnopqrstuvwxyzABCDEF"
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def _drive_e2e_settings(upload_dir: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "auth_mode": "fake-oidc",
        "oidc_client_id": _CLIENT_ID,
        "api_allowed_hosts": ["localhost"],
        "rag_pipeline_enabled": True,
        "inspect_mode_enabled": True,
        "linked_mode_enabled": True,
        "analysis_editor_enabled": True,
        "google_drive_mode": "fake",
        "google_drive_enabled": True,
        "upload_dir": str(upload_dir),
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _exchange_oidc_pkce_token(client: TestClient, persona_id: str) -> str:
    verifier, challenge = _pkce_pair(persona_id)
    state_nonce = f"oidc-state-{persona_id}"
    auth_resp = client.get(
        "/api/fake-oidc/authorize",
        params={
            "response_type": "code",
            "client_id": _CLIENT_ID,
            "redirect_uri": _OIDC_REDIRECT_URI,
            "scope": "openid profile email",
            "state": state_nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "persona": persona_id,
        },
        follow_redirects=False,
    )
    assert auth_resp.status_code == 302
    query = parse_qs(urlsplit(auth_resp.headers["location"]).query)
    assert query["state"] == [state_nonce]
    code = query["code"][0]

    token_resp = client.post(
        "/api/fake-oidc/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": _OIDC_REDIRECT_URI,
            "client_id": _CLIENT_ID,
            "code_verifier": verifier,
        },
    )
    assert token_resp.status_code == 200
    return str(token_resp.json()["access_token"])


def _exchange_dev_persona_token(client: TestClient, persona_id: str) -> str:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona_id},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


def _evaluate_bulk_flags(
    client: TestClient,
    token: str,
) -> dict[str, dict[str, Any]]:
    resp = client.post(
        "/api/ofrep/v1/evaluate/flags",
        json={},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    return {entry["key"]: entry for entry in resp.json()["flags"]}


class TestGoogleDriveOpenFeatureAndCapabilityGating:
    def test_capability_unavailable_when_drive_mode_disabled(self, tmp_path: Path) -> None:
        upload_dir = tmp_path / "uploads_disabled"
        app = create_app(
            _drive_e2e_settings(
                upload_dir,
                google_drive_mode="disabled",
                google_drive_enabled=True,
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            alice_token = _exchange_dev_persona_token(client, "alice")
            flags = _evaluate_bulk_flags(client, alice_token)

            drive_flag = flags["integrations.google_drive"]
            assert drive_flag["value"] is False
            assert drive_flag["reason"] == "CAPABILITY_UNAVAILABLE"
            assert drive_flag["metadata"] == {"blockedBy": "google_drive"}

            conn_resp = client.get(
                "/api/drive/connection",
                headers={"Authorization": f"Bearer {alice_token}"},
            )
            assert conn_resp.status_code == 404
            assert conn_resp.json() == {"detail": "Google Drive integration is disabled"}

    def test_google_mode_requires_store_secret_key_and_wires_http_client(
        self,
        tmp_path: Path,
    ) -> None:
        upload_dir = tmp_path / "uploads_google_mode"
        missing_key_app = create_app(
            _drive_e2e_settings(
                upload_dir,
                google_drive_mode="google",
                google_drive_client_id="client-id.apps.googleusercontent.com",
                google_drive_client_secret="client-secret",
                store_secret_key="",
            )
        )
        with (
            pytest.raises(StoreSecretKeyMissingError),
            TestClient(missing_key_app, base_url="http://localhost"),
        ):
            pass

        openfeature.api.shutdown()
        valid_app = create_app(
            _drive_e2e_settings(
                upload_dir,
                google_drive_mode="google",
                google_drive_client_id="client-id.apps.googleusercontent.com",
                google_drive_client_secret="client-secret",
                store_secret_key=FernetBox.generate_key(),
            )
        )
        with TestClient(valid_app, base_url="http://localhost") as client:
            assert valid_app.state.container.google_drive_service is not None
            assert isinstance(
                valid_app.state.container.google_drive_service.drive_client,
                GoogleDriveHttpClient,
            )
            alice_token = _exchange_dev_persona_token(client, "alice")
            # connect-fake must be disabled outside fake mode
            fake_attempt = client.post(
                "/api/drive/connect-fake",
                headers={"Authorization": f"Bearer {alice_token}"},
            )
            assert fake_attempt.status_code == 404

    def test_tenant_targeting_and_rag_pipeline_precondition_gating(
        self,
        tmp_path: Path,
    ) -> None:
        # Scenario A: `rag.pipeline` disabled for `org-beta` -> `PRECONDITION_FAILED`
        rules_precond = tmp_path / "rules_precondition.json"
        rules_precond.write_text(
            json.dumps(
                {
                    "flags": {
                        "rag.pipeline": {
                            "rules": [
                                {"when": {"org_id": "org-beta"}, "value": False},
                            ],
                        },
                        "integrations.google_drive": {
                            "default": True,
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

        app_precond = create_app(
            _drive_e2e_settings(
                tmp_path / "uploads_precond",
                feature_flags_rules_path=str(rules_precond),
            )
        )
        with TestClient(app_precond, base_url="http://localhost") as client:
            alice_token = _exchange_oidc_pkce_token(client, "alice")
            charlie_token = _exchange_dev_persona_token(client, "charlie")

            alice_flags = _evaluate_bulk_flags(client, alice_token)
            assert alice_flags["rag.pipeline"]["value"] is True
            assert alice_flags["integrations.google_drive"]["value"] is True

            charlie_flags = _evaluate_bulk_flags(client, charlie_token)
            assert charlie_flags["rag.pipeline"]["value"] is False
            assert charlie_flags["integrations.google_drive"]["value"] is False
            assert charlie_flags["integrations.google_drive"]["reason"] == "PRECONDITION_FAILED"
            assert charlie_flags["integrations.google_drive"]["metadata"] == {
                "blockedBy": "rag.pipeline"
            }

            charlie_headers = {"Authorization": f"Bearer {charlie_token}"}
            assert client.get("/api/drive/connection", headers=charlie_headers).status_code == 404
            assert client.get("/api/drive/nodes", headers=charlie_headers).status_code == 404
            assert (
                client.post(
                    "/api/drive/oauth/authorize-url",
                    json={"redirectUri": _DRIVE_REDIRECT_URI},
                    headers=charlie_headers,
                ).status_code
                == 404
            )
            assert (
                client.post(
                    f"/api/drive/files/{SEED_OVERVIEW_PDF_ID}/open-analysis",
                    headers=charlie_headers,
                ).status_code
                == 404
            )
            assert (
                client.get(
                    f"/api/drive/files/{SEED_OVERVIEW_PDF_ID}/content",
                    headers=charlie_headers,
                ).status_code
                == 404
            )

        # Scenario B: `rag.pipeline=True` everywhere, `integrations.google_drive=False` for `org-beta`
        openfeature.api.shutdown()
        rules_direct = tmp_path / "rules_direct.json"
        rules_direct.write_text(
            json.dumps(
                {
                    "flags": {
                        "integrations.google_drive": {
                            "default": True,
                            "rules": [
                                {"when": {"org_id": "org-beta"}, "value": False},
                            ],
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        app_direct = create_app(
            _drive_e2e_settings(
                tmp_path / "uploads_direct",
                feature_flags_rules_path=str(rules_direct),
            )
        )
        with TestClient(app_direct, base_url="http://localhost") as client:
            alice_token = _exchange_dev_persona_token(client, "alice")
            charlie_token = _exchange_dev_persona_token(client, "charlie")

            assert (
                _evaluate_bulk_flags(client, alice_token)["integrations.google_drive"]["value"]
                is True
            )
            charlie_flag = _evaluate_bulk_flags(client, charlie_token)["integrations.google_drive"]
            assert charlie_flag["value"] is False
            assert charlie_flag["reason"] == "TARGETING_MATCH"
            assert (
                client.get(
                    "/api/drive/connection",
                    headers={"Authorization": f"Bearer {charlie_token}"},
                ).status_code
                == 404
            )


class TestGoogleDriveMultitenantZeroCopyLifecycle:
    @pytest.mark.parametrize("claim_preset", ["standard", "zitadel"])
    def test_full_per_user_oauth_sister_pairing_zero_copy_open_and_range_streaming(
        self,
        tmp_path: Path,
        claim_preset: str,
    ) -> None:
        db_file = tmp_path / f"drive_lifecycle_{claim_preset}.db"
        db_module.DB_PATH = str(db_file)
        openfeature.api.shutdown()

        upload_dir = tmp_path / f"uploads_{claim_preset}"
        upload_dir.mkdir(parents=True, exist_ok=True)

        rules_file = tmp_path / f"rules_{claim_preset}.json"
        rules_file.write_text(
            json.dumps(
                {
                    "flags": {
                        "integrations.google_drive": {
                            "default": True,
                            "rules": [
                                {"when": {"org_id": "org-beta"}, "value": False},
                            ],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        app = create_app(
            _drive_e2e_settings(
                upload_dir,
                oidc_claim_preset=claim_preset,
                feature_flags_rules_path=str(rules_file),
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            state_container = app.state.container
            assert state_container.google_drive_service is not None
            fake_drive = state_container.google_drive_service.drive_client
            assert isinstance(fake_drive, FakeGoogleDriveClient)

            alice_token = _exchange_oidc_pkce_token(client, "alice")
            bob_token = _exchange_oidc_pkce_token(client, "bob")
            charlie_token = _exchange_dev_persona_token(client, "charlie")

            alice_headers = {"Authorization": f"Bearer {alice_token}"}
            bob_headers = {"Authorization": f"Bearer {bob_token}"}
            charlie_headers = {"Authorization": f"Bearer {charlie_token}"}

            # Unauthenticated calls fail with 401
            assert client.get("/api/drive/connection").status_code == 401

            # --- 1. Per-User OAuth2 Isolation & Sealed Tokens ---
            init_status = client.get("/api/drive/connection", headers=alice_headers)
            assert init_status.status_code == 200
            assert init_status.json() == {
                "connected": False,
                "mode": "fake",
                "accountEmail": None,
                "accountName": None,
                "scopes": [],
                "updatedAt": None,
            }

            verifier, challenge = _pkce_pair("alice-drive")
            auth_url_resp = client.post(
                "/api/drive/oauth/authorize-url",
                json={"redirectUri": _DRIVE_REDIRECT_URI, "codeChallenge": challenge},
                headers=alice_headers,
            )
            assert auth_url_resp.status_code == 200
            auth_url_data = auth_url_resp.json()
            assert "accounts.google.com" in auth_url_data["authorizationUrl"]
            oauth_state = auth_url_data["state"]
            assert oauth_state

            # Bob (`org-alpha`, `usr_bob`) cannot hijack Alice's sealed OAuth `state`
            hijack_resp = client.post(
                "/api/drive/oauth/exchange",
                json={
                    "code": "fake-code:bob.hijack@alpha.example",
                    "redirectUri": _DRIVE_REDIRECT_URI,
                    "state": oauth_state,
                },
                headers=bob_headers,
            )
            assert hijack_resp.status_code == 400

            # Alice exchanges code + sealed state
            exchange_resp = client.post(
                "/api/drive/oauth/exchange",
                json={
                    "code": "fake-code:alice.drive@alpha.example:Alice Drive",
                    "redirectUri": _DRIVE_REDIRECT_URI,
                    "state": oauth_state,
                    "codeVerifier": verifier,
                },
                headers=alice_headers,
            )
            assert exchange_resp.status_code == 200
            alice_conn = exchange_resp.json()
            assert alice_conn["connected"] is True
            assert alice_conn["mode"] == "fake"
            assert alice_conn["accountEmail"] == "alice.drive@alpha.example"
            assert alice_conn["accountName"] == "Alice Drive"
            assert "https://www.googleapis.com/auth/drive.readonly" in alice_conn["scopes"]
            assert alice_conn["updatedAt"] is not None

            # Bob (same `org-alpha`, different `user_id`!) is still NOT connected
            bob_status = client.get("/api/drive/connection", headers=bob_headers)
            assert bob_status.status_code == 200
            assert bob_status.json()["connected"] is False

            bob_nodes_unconnected = client.get("/api/drive/nodes", headers=bob_headers)
            assert bob_nodes_unconnected.status_code == 401

            # Inspect SQLite `drive_connections` directly: tokens MUST be Fernet ciphertext
            with sqlite3.connect(db_file) as raw_db:
                row = raw_db.execute(
                    "SELECT sealed_access_token, sealed_refresh_token "
                    "FROM drive_connections WHERE org_id = ? AND user_id = ?",
                    ("org-alpha", "usr_alice"),
                ).fetchone()
            assert row is not None
            sealed_access, sealed_refresh = row
            assert sealed_access.startswith("gAAAAA")
            assert sealed_refresh is not None and sealed_refresh.startswith("gAAAAA")
            assert "fake-access" not in sealed_access
            assert "alice.drive@alpha.example" not in sealed_access
            assert "fake-refresh" not in sealed_refresh

            # Bob connects his own Drive account via 1-call `/api/drive/connect-fake`
            bob_connect = client.post("/api/drive/connect-fake", headers=bob_headers)
            assert bob_connect.status_code == 200
            assert bob_connect.json()["connected"] is True
            assert bob_connect.json()["accountEmail"] == "bob@alpha.example"

            # --- 2. Tree Browsing & Sister `.docling.json` Pairing ---
            root_resp = client.get(
                "/api/drive/nodes",
                params={"folderId": "root"},
                headers=alice_headers,
            )
            assert root_resp.status_code == 200
            root_listing = root_resp.json()
            assert root_listing["folderId"] == "root"
            assert root_listing["nextPageToken"] is None

            folder_ids = {f["id"]: f["name"] for f in root_listing["folders"]}
            assert folder_ids == {
                SEED_FOLDER_CONTRACTS_ID: "Contracts",
                SEED_FOLDER_RESEARCH_ID: "Research Papers",
            }

            # Raw `.docling.json` sidecar files must never leak into `pdfs` or `folders`
            assert all(
                not item["name"].lower().endswith(".docling.json")
                for item in [*root_listing["folders"], *root_listing["pdfs"]]
            )

            pdfs_by_id = {p["id"]: p for p in root_listing["pdfs"]}
            assert set(pdfs_by_id) == {SEED_OVERVIEW_PDF_ID, SEED_RAW_SCAN_PDF_ID}

            overview_item = pdfs_by_id[SEED_OVERVIEW_PDF_ID]
            assert overview_item["name"] == "studio-overview.pdf"
            assert overview_item["hasDoclingSister"] is True
            assert overview_item["sisterFile"]["id"] == SEED_OVERVIEW_DOCLING_ID
            assert overview_item["sisterFile"]["name"] == "studio-overview.docling.json"
            assert overview_item["openedDocumentId"] is None
            assert overview_item["openedAnalysisId"] is None
            total_pdf_size = overview_item["sizeBytes"]
            assert isinstance(total_pdf_size, int) and total_pdf_size > 1024

            raw_scan_item = pdfs_by_id[SEED_RAW_SCAN_PDF_ID]
            assert raw_scan_item["name"] == "unprocessed-scan.pdf"
            assert raw_scan_item["hasDoclingSister"] is False
            assert raw_scan_item["sisterFile"] is None

            # Subfolder browsing (`Research Papers`) also pairs `.docling.json`
            research_resp = client.get(
                "/api/drive/nodes",
                params={"folderId": SEED_FOLDER_RESEARCH_ID},
                headers=alice_headers,
            )
            assert research_resp.status_code == 200
            research_pdfs = research_resp.json()["pdfs"]
            assert len(research_pdfs) == 1
            assert research_pdfs[0]["id"] == SEED_PAPER_PDF_ID
            assert research_pdfs[0]["hasDoclingSister"] is True
            assert research_pdfs[0]["sisterFile"]["name"] == "attention-paper.docling.json"

            # --- 3. Direct-to-Analysis Open & Zero Full PDF Copy Proof ---
            no_sister_resp = client.post(
                f"/api/drive/files/{SEED_RAW_SCAN_PDF_ID}/open-analysis",
                headers=alice_headers,
            )
            assert no_sister_resp.status_code == 409

            open_resp = client.post(
                f"/api/drive/files/{SEED_OVERVIEW_PDF_ID}/open-analysis",
                headers=alice_headers,
            )
            assert open_resp.status_code == 200
            opened = open_resp.json()
            doc_id = opened["documentId"]
            analysis_id = opened["analysisId"]
            assert opened["filename"] == "studio-overview.pdf"
            assert opened["pageCount"] == 2
            assert opened["reused"] is False

            # Analysis is immediately COMPLETED with Markdown, HTML, and pagesJson
            analysis_resp = client.get(f"/api/analyses/{analysis_id}", headers=alice_headers)
            assert analysis_resp.status_code == 200
            analysis_body = analysis_resp.json()
            assert analysis_body["status"] == "COMPLETED"
            assert "Docling Studio Overview" in analysis_body["contentMarkdown"]
            assert analysis_body["contentHtml"]
            parsed_pages_json = json.loads(analysis_body["pagesJson"])
            assert len(parsed_pages_json) == 2

            # Document metadata & zero-disk `/pages` hook work out of the box
            doc_resp = client.get(f"/api/documents/{doc_id}", headers=alice_headers)
            assert doc_resp.status_code == 200
            doc_body = doc_resp.json()
            assert doc_body["lifecycleState"] == "Parsed"
            assert doc_body["currentAnalysisId"] == analysis_id
            assert doc_body["pageCount"] == 2

            pages_resp = client.get(f"/api/documents/{doc_id}/pages", headers=alice_headers)
            assert pages_resp.status_code == 200
            assert pages_resp.json() == [
                {"pageNumber": 1, "width": 612.0, "height": 792.0},
                {"pageNumber": 2, "width": 612.0, "height": 792.0},
            ]

            # Second open-analysis call reuses existing Document + AnalysisJob without re-importing
            reopen_resp = client.post(
                f"/api/drive/files/{SEED_OVERVIEW_PDF_ID}/open-analysis",
                headers=alice_headers,
            )
            assert reopen_resp.status_code == 200
            assert reopen_resp.json() == {
                "documentId": doc_id,
                "analysisId": analysis_id,
                "filename": "studio-overview.pdf",
                "pageCount": 2,
                "reused": True,
            }

            # Folder listing reflects `openedDocumentId` for Alice, but NOT for Bob!
            alice_nodes_after = client.get("/api/drive/nodes", headers=alice_headers).json()
            alice_overview_after = next(
                p for p in alice_nodes_after["pdfs"] if p["id"] == SEED_OVERVIEW_PDF_ID
            )
            assert alice_overview_after["openedDocumentId"] == doc_id
            assert alice_overview_after["openedAnalysisId"] == analysis_id

            bob_nodes_after = client.get("/api/drive/nodes", headers=bob_headers).json()
            bob_overview_after = next(
                p for p in bob_nodes_after["pdfs"] if p["id"] == SEED_OVERVIEW_PDF_ID
            )
            assert bob_overview_after["openedDocumentId"] is None
            assert bob_overview_after["openedAnalysisId"] is None

            # Zero PDF downloads and zero local `.pdf` files in UPLOAD_DIR!
            assert fake_drive.full_downloads_count == 0
            assert fake_drive.range_reads_count == 0
            assert list(upload_dir.glob("*.pdf")) == []

            # --- 4. PDF.js HTTP `Range` Streaming (`206 Partial Content`) & Cross-User Isolation ---
            range_resp = client.get(
                f"/api/documents/{doc_id}/export?format=pdf",
                headers={**alice_headers, "Range": "bytes=0-255"},
            )
            assert range_resp.status_code == 206
            assert range_resp.headers["accept-ranges"] == "bytes"
            assert range_resp.headers["content-range"] == f"bytes 0-255/{total_pdf_size}"
            assert int(range_resp.headers["content-length"]) == 256
            assert len(range_resp.content) == 256
            assert range_resp.content.startswith(b"%PDF")

            # Direct `/api/drive/files/{id}/content` suffix range and 416 handling
            suffix_resp = client.get(
                f"/api/drive/files/{SEED_OVERVIEW_PDF_ID}/content",
                headers={**alice_headers, "Range": "bytes=-64"},
            )
            assert suffix_resp.status_code == 206
            assert (
                suffix_resp.headers["content-range"]
                == f"bytes {total_pdf_size - 64}-{total_pdf_size - 1}/{total_pdf_size}"
            )
            assert suffix_resp.content.endswith(b"%%EOF\n")

            invalid_range_resp = client.get(
                f"/api/documents/{doc_id}/export?format=pdf",
                headers={
                    **alice_headers,
                    "Range": f"bytes={total_pdf_size}-{total_pdf_size + 255}",
                },
            )
            assert invalid_range_resp.status_code == 416
            assert invalid_range_resp.headers["content-range"] == f"bytes */{total_pdf_size}"

            # Cross-user isolation: Bob (`org-alpha`, `usr_bob`) cannot stream Alice's `gdrive://` PDF
            bob_export_attempt = client.get(
                f"/api/documents/{doc_id}/export?format=pdf",
                headers={**bob_headers, "Range": "bytes=0-255"},
            )
            assert bob_export_attempt.status_code in {403, 404}

            # Cross-org + flag-disabled isolation: Charlie (`org-beta`) receives 404
            charlie_export_attempt = client.get(
                f"/api/documents/{doc_id}/export?format=pdf",
                headers={**charlie_headers, "Range": "bytes=0-255"},
            )
            assert charlie_export_attempt.status_code == 404

            # Still zero full PDF downloads and zero `.pdf` files written to UPLOAD_DIR!
            assert fake_drive.full_downloads_count == 0
            assert fake_drive.range_reads_count == 2
            assert list(upload_dir.glob("*.pdf")) == []

            # --- 5. Clean Virtual Document Deletion & Per-User Disconnect ---
            del_doc_resp = client.delete(f"/api/documents/{doc_id}", headers=alice_headers)
            assert del_doc_resp.status_code == 204
            assert list(upload_dir.glob("*.pdf")) == []

            bob_disconnect = client.delete("/api/drive/connection", headers=bob_headers)
            assert bob_disconnect.status_code == 204
            assert (
                client.get("/api/drive/connection", headers=bob_headers).json()["connected"]
                is False
            )
            assert (
                client.get("/api/drive/connection", headers=alice_headers).json()["connected"]
                is True
            )
