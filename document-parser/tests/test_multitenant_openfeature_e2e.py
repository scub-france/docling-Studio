"""Full-stack multitenant OIDC + OpenFeature OFREP + precondition DAG E2E integration suite.

Exercises the complete FastAPI lifespan wiring (`create_app` -> `AppStateBuilder` ->
`FakeOidcProvider` + `OidcJwksTokenVerifier` + `ClaimMapper` + `EnvAndRuleProvider` +
`OpenFeatureAdapter` + `FeatureFlagService` + `/api/auth/*` + `/api/ofrep/v1/evaluate/*` +
server-side `analysis.editor` route guards) without mocking auth, flag evaluation, or
domain services.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

import jwt
import openfeature.api
import pytest
from docling_core.types.doc import DocItemLabel, DoclingDocument
from fastapi.testclient import TestClient

import persistence.database as db_module
from domain.models import AnalysisJob, AnalysisStatus, Document
from infra.auth import (
    DEV_PERSONA_GRANT_TYPE,
    ZITADEL_ORG_ID_CLAIM,
    ZITADEL_PROJECT_ROLES_CLAIM,
)
from infra.settings import Settings
from main import create_app
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from tests.analysis_state_helpers import set_selection

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_REDIRECT_URI = "http://localhost/auth/callback"
_CLIENT_ID = "docling-studio"

_EXPECTED_PRINCIPALS: dict[str, dict[str, Any]] = {
    "alice": {
        "userId": "usr_alice",
        "orgId": "org-alpha",
        "roles": ["admin", "editor"],
        "email": "alice@alpha.example",
        "displayName": "Alice Admin",
        "issuer": "http://localhost/api/fake-oidc",
    },
    "bob": {
        "userId": "usr_bob",
        "orgId": "org-alpha",
        "roles": ["viewer"],
        "email": "bob@alpha.example",
        "displayName": "Bob Viewer",
        "issuer": "http://localhost/api/fake-oidc",
    },
    "charlie": {
        "userId": "usr_charlie",
        "orgId": "org-beta",
        "roles": ["admin"],
        "email": "charlie@beta.example",
        "displayName": "Charlie Beta",
        "issuer": "http://localhost/api/fake-oidc",
    },
}


@pytest.fixture(autouse=True)
def _isolated_db_and_openfeature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "multitenant_e2e.db"))
    openfeature.api.shutdown()
    yield
    openfeature.api.shutdown()


def _pkce_pair(seed: str) -> tuple[str, str]:
    verifier = f"pkce-verifier-{seed}-0123456789abcdefghijklmnopqrstuvwxyzABCDEF"
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def _e2e_settings(**overrides: object) -> Settings:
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
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _write_multitenant_rules(tmp_path: Path) -> Path:
    rules_path = tmp_path / "multitenant_flag_rules.json"
    rules_path.write_text(
        json.dumps(
            {
                "flags": {
                    "rag.pipeline": {
                        "rules": [
                            {"when": {"org_id": "org-beta"}, "value": False},
                        ],
                    },
                    "analysis.editor": {
                        "rules": [
                            {"when": {"user_id": "usr_bob"}, "value": False},
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    return rules_path


def _exchange_pkce_token(client: TestClient, persona_id: str) -> str:
    verifier, challenge = _pkce_pair(persona_id)
    state_nonce = f"state-{persona_id}"
    auth_resp = client.get(
        "/api/fake-oidc/authorize",
        params={
            "response_type": "code",
            "client_id": _CLIENT_ID,
            "redirect_uri": _REDIRECT_URI,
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
            "redirect_uri": _REDIRECT_URI,
            "client_id": _CLIENT_ID,
            "code_verifier": verifier,
        },
    )
    assert token_resp.status_code == 200
    body = token_resp.json()
    assert body["token_type"] == "Bearer"
    return str(body["access_token"])


def _exchange_dev_persona_token(client: TestClient, persona_id: str) -> str:
    token_resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona_id},
    )
    assert token_resp.status_code == 200
    body = token_resp.json()
    assert body["token_type"] == "Bearer"
    return str(body["access_token"])


async def _seed_editable_document_and_analysis(
    tmp_path: Path,
    *,
    doc_id: str = "doc-e2e-1",
    analysis_id: str = "analysis-e2e-1",
) -> tuple[str, str]:
    docling_doc = DoclingDocument(name="e2e-fixture")
    docling_doc.add_heading(text="Executive Summary", level=1)
    docling_doc.add_text(label=DocItemLabel.TEXT, text="Original extracted paragraph")

    documents = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    pdf_path = tmp_path / "fixture.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%%EOF\n")

    await documents.insert(Document(id=doc_id, filename="fixture.pdf", storage_path=str(pdf_path)))
    job = AnalysisJob(
        id=analysis_id,
        document_id=doc_id,
        document_filename="fixture.pdf",
        status=AnalysisStatus.COMPLETED,
        content_markdown="# Executive Summary\n\nOriginal extracted paragraph",
        content_html="<h1>Executive Summary</h1><p>Original extracted paragraph</p>",
        pages_json="[]",
        document_json=docling_doc.model_dump_json(),
    )
    await analyses.insert(job)
    await analyses.update_status(job)
    await set_selection(doc_id, analysis_id)
    return doc_id, analysis_id


def _evaluate_bulk_flags(
    client: TestClient,
    token: str,
    body: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    resp = client.post(
        "/api/ofrep/v1/evaluate/flags",
        json=body if body is not None else {},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    return {entry["key"]: entry for entry in payload["flags"]}


class TestClaimPresetsDiscoveryAndNormalization:
    def test_standard_and_zitadel_presets_normalize_to_identical_principals(
        self,
        tmp_path: Path,
    ) -> None:
        normalized_by_preset: dict[str, dict[str, dict[str, Any]]] = {}

        for preset in ("standard", "zitadel"):
            db_file = tmp_path / f"claims_{preset}.db"
            db_module.DB_PATH = str(db_file)
            openfeature.api.shutdown()

            app = create_app(_e2e_settings(oidc_claim_preset=preset))
            with TestClient(app, base_url="http://localhost") as client:
                disc_resp = client.get("/api/fake-oidc/.well-known/openid-configuration")
                assert disc_resp.status_code == 200
                disc = disc_resp.json()
                assert disc["issuer"] == "http://localhost/api/fake-oidc"
                assert disc["jwks_uri"] == "http://localhost/api/fake-oidc/jwks"
                assert "RS256" in disc["id_token_signing_alg_values_supported"]
                assert "S256" in disc["code_challenge_methods_supported"]
                assert "authorization_code" in disc["grant_types_supported"]
                assert DEV_PERSONA_GRANT_TYPE in disc["grant_types_supported"]

                jwks_resp = client.get("/api/fake-oidc/jwks")
                assert jwks_resp.status_code == 200
                keys = jwks_resp.json()["keys"]
                assert len(keys) == 1
                assert keys[0]["kty"] == "RSA"
                assert keys[0]["alg"] == "RS256"
                assert keys[0]["use"] == "sig"

                preset_principals: dict[str, dict[str, Any]] = {}
                for persona_id, expected in _EXPECTED_PRINCIPALS.items():
                    pkce_token = _exchange_pkce_token(client, persona_id)
                    dev_token = _exchange_dev_persona_token(client, persona_id)

                    raw_claims = jwt.decode(
                        pkce_token,
                        options={"verify_signature": False},
                    )
                    if preset == "zitadel":
                        assert raw_claims[ZITADEL_ORG_ID_CLAIM] == expected["orgId"]
                        assert set(raw_claims[ZITADEL_PROJECT_ROLES_CLAIM]) == set(
                            expected["roles"]
                        )
                        assert "org_id" not in raw_claims
                        assert "roles" not in raw_claims
                    else:
                        assert raw_claims["org_id"] == expected["orgId"]
                        assert sorted(raw_claims["roles"]) == expected["roles"]
                        assert ZITADEL_ORG_ID_CLAIM not in raw_claims
                        assert ZITADEL_PROJECT_ROLES_CLAIM not in raw_claims

                    me_pkce = client.get(
                        "/api/auth/me",
                        headers={"Authorization": f"Bearer {pkce_token}"},
                    )
                    me_dev = client.get(
                        "/api/auth/me",
                        headers={"Authorization": f"Bearer {dev_token}"},
                    )
                    assert me_pkce.status_code == 200
                    assert me_dev.status_code == 200
                    assert me_pkce.json() == expected
                    assert me_dev.json() == expected
                    preset_principals[persona_id] = me_pkce.json()

                normalized_by_preset[preset] = preset_principals

        assert normalized_by_preset["standard"] == normalized_by_preset["zitadel"]


class TestMultitenantTargetingPreconditionDagAndGuards:
    @pytest.mark.parametrize("preset", ["standard", "zitadel"])
    def test_ofrep_targeting_precondition_dag_anti_spoofing_and_route_guards(
        self,
        tmp_path: Path,
        preset: str,
    ) -> None:
        rules_file = _write_multitenant_rules(tmp_path)
        app = create_app(
            _e2e_settings(
                oidc_claim_preset=preset,
                feature_flags_rules_path=str(rules_file),
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            # Foreign Host header is rejected by ApiHostGuardMiddleware before routing.
            foreign_host = client.get("/api/health", headers={"Host": "evil.example"})
            assert foreign_host.status_code == 421

            alice_token = _exchange_pkce_token(client, "alice")
            bob_token = _exchange_pkce_token(client, "bob")
            charlie_token = _exchange_dev_persona_token(client, "charlie")

            # --- 2. Multitenant targeting (`org_id` + `user_id`) & Precondition DAG ---
            alice_flags = _evaluate_bulk_flags(client, alice_token)
            assert alice_flags["rag.pipeline"]["value"] is True
            assert alice_flags["rag.inspect"]["value"] is True
            assert alice_flags["rag.linked"]["value"] is True
            assert alice_flags["analysis.editor"]["value"] is True

            bob_flags = _evaluate_bulk_flags(client, bob_token)
            assert bob_flags["rag.pipeline"]["value"] is True
            assert bob_flags["rag.inspect"]["value"] is True
            assert bob_flags["rag.linked"]["value"] is True
            assert bob_flags["analysis.editor"]["value"] is False
            assert bob_flags["analysis.editor"]["reason"] == "TARGETING_MATCH"

            charlie_flags = _evaluate_bulk_flags(client, charlie_token)
            assert charlie_flags["rag.pipeline"]["value"] is False
            assert charlie_flags["rag.pipeline"]["reason"] == "TARGETING_MATCH"

            assert charlie_flags["rag.inspect"]["value"] is False
            assert charlie_flags["rag.inspect"]["reason"] == "PRECONDITION_FAILED"
            assert charlie_flags["rag.inspect"]["metadata"] == {"blockedBy": "rag.pipeline"}

            assert charlie_flags["rag.linked"]["value"] is False
            assert charlie_flags["rag.linked"]["reason"] == "PRECONDITION_FAILED"
            assert charlie_flags["rag.linked"]["metadata"] == {"blockedBy": "rag.pipeline"}

            # Transitive grandchild `analysis.editor` (`rag.pipeline` -> `rag.inspect` -> `analysis.editor`)
            assert charlie_flags["analysis.editor"]["value"] is False
            assert charlie_flags["analysis.editor"]["reason"] == "PRECONDITION_FAILED"
            assert charlie_flags["analysis.editor"]["metadata"] == {"blockedBy": "rag.inspect"}

            # --- 3. Tenant Context Anti-Spoofing ---
            spoofed_payload = {
                "context": {
                    "targetingKey": "org:org-alpha",
                    "org_id": "org-alpha",
                    "user_id": "usr_alice",
                }
            }
            charlie_spoofed = _evaluate_bulk_flags(client, charlie_token, body=spoofed_payload)
            assert charlie_spoofed["rag.pipeline"]["value"] is False
            assert charlie_spoofed["rag.pipeline"]["reason"] == "TARGETING_MATCH"
            assert charlie_spoofed["rag.inspect"]["value"] is False
            assert charlie_spoofed["rag.inspect"]["reason"] == "PRECONDITION_FAILED"
            assert charlie_spoofed["analysis.editor"]["value"] is False
            assert charlie_spoofed["analysis.editor"]["reason"] == "PRECONDITION_FAILED"

            bob_spoofed = _evaluate_bulk_flags(client, bob_token, body=spoofed_payload)
            assert bob_spoofed["analysis.editor"]["value"] is False
            assert bob_spoofed["analysis.editor"]["reason"] == "TARGETING_MATCH"

            # --- 4. Server-Side Endpoint Guard (`analysis.editor`) ---
            doc_id, analysis_id = asyncio.run(_seed_editable_document_and_analysis(tmp_path))
            editor_url = f"/api/documents/{doc_id}/analysis-editor"
            edits_url = f"/api/documents/{doc_id}/analysis-edits"
            history_url = f"/api/documents/{doc_id}/analysis-edits/history"
            edited_export_url = (
                f"/api/documents/{doc_id}/export?format=md&analysisId={analysis_id}&edited=true"
            )

            # Bob (`user_id == "usr_bob"`) and Charlie (`rag.pipeline` precondition failed) -> 404
            for blocked_token in (bob_token, charlie_token):
                auth_headers = {"Authorization": f"Bearer {blocked_token}"}
                load_blocked = client.get(editor_url, headers=auth_headers)
                assert load_blocked.status_code == 404
                assert load_blocked.json() == {"detail": "Analysis editor is disabled"}

                save_blocked = client.post(
                    edits_url,
                    json={
                        "commands": [
                            {
                                "type": "replaceText",
                                "elementId": "base:#/texts/1",
                                "text": "Blocked edit attempt",
                            }
                        ],
                        "expectedAppliedThroughSequence": 0,
                    },
                    headers=auth_headers,
                )
                assert save_blocked.status_code == 404
                assert save_blocked.json() == {"detail": "Analysis editor is disabled"}

                hist_blocked = client.get(history_url, headers=auth_headers)
                assert hist_blocked.status_code == 404
                assert hist_blocked.json() == {"detail": "Analysis editor is disabled"}

                export_blocked = client.get(edited_export_url, headers=auth_headers)
                assert export_blocked.status_code == 404
                assert export_blocked.json() == {"detail": "Analysis editor is disabled"}

            # Alice (`org-alpha`, `usr_alice`) passes the flag guard and edits end-to-end
            alice_headers = {"Authorization": f"Bearer {alice_token}"}
            load_ok = client.get(editor_url, headers=alice_headers)
            assert load_ok.status_code == 200
            editor_body = load_ok.json()
            paragraph_element = next(
                el
                for el in editor_body["model"]["elements"]
                if el["text"] == "Original extracted paragraph"
            )

            save_ok = client.post(
                edits_url,
                json={
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": paragraph_element["id"],
                            "text": "Alice verified multitenant edit",
                        }
                    ],
                    "expectedAppliedThroughSequence": 0,
                },
                headers=alice_headers,
            )
            assert save_ok.status_code == 200
            assert save_ok.json()["appliedThroughSequence"] == 1
            assert "Alice verified multitenant edit" in save_ok.json()["result"]["contentMarkdown"]

            export_ok = client.get(edited_export_url, headers=alice_headers)
            assert export_ok.status_code == 200
            assert "Alice verified multitenant edit" in export_ok.text

            # Even after Alice saves an edit, Bob and Charlie still receive 404 on edited export
            for blocked_token in (bob_token, charlie_token):
                still_blocked = client.get(
                    edited_export_url,
                    headers={"Authorization": f"Bearer {blocked_token}"},
                )
                assert still_blocked.status_code == 404
                assert still_blocked.json() == {"detail": "Analysis editor is disabled"}
