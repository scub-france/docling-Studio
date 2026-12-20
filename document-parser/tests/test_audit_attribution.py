"""User attribution tests for analysis edits, page reviews, and document versions."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

import pypdfium2 as pdfium
import pytest
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size
from fastapi.testclient import TestClient

import bootstrap.factories as factories_module
import main as main_module
import persistence.database as db_module
from domain.analysis_editing import EditCommand, hash_command
from domain.authorization import AccessScope, LocalAuthorizer, RbacAuthorizer
from domain.identity import Principal
from infra.auth import DEV_PERSONA_GRANT_TYPE, DevPersona, FakeOidcProvider
from infra.settings import Settings

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "attribution-e2e.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


def _minimal_pdf_bytes() -> bytes:
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(612, 792).close()
    buf = io.BytesIO()
    pdf.save(buf)
    pdf.close()
    return buf.getvalue()


def _sample_docling_payload(
    title: str = "Attribution Report", body: str = "Initial paragraph"
) -> dict:
    doc = DoclingDocument(name="report")
    doc.add_page(page_no=1, size=Size(width=612, height=792))
    prov_head = ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=50, t=50, r=550, b=80),
        charspan=(0, len(title)),
    )
    prov_body = ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=50, t=100, r=550, b=140),
        charspan=(0, len(body)),
    )
    doc.add_heading(text=title, level=1, prov=prov_head)
    doc.add_text(label=DocItemLabel.TEXT, text=body, prov=prov_body)
    return doc.export_to_dict()


def _build_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, auth_mode: str
) -> tuple[FastAPI, FakeOidcProvider | None]:
    cfg = Settings(
        conversion_engine="remote",
        mcp_enabled=False,
        api_allowed_hosts=["localhost"],
        auth_mode=auth_mode,
        rate_limit_rpm=0,
        db_path=str(tmp_path / "attribution-e2e.db"),
        upload_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(factories_module, "settings", cfg)

    captured: list[FakeOidcProvider | None] = []
    real_builder = main_module.build_fake_oidc_provider

    def _capturing_builder(active_settings: Settings | None = None) -> FakeOidcProvider | None:
        provider = real_builder(active_settings)
        captured.append(provider)
        return provider

    monkeypatch.setattr(main_module, "build_fake_oidc_provider", _capturing_builder)
    app = main_module.create_app(cfg)
    provider = captured[0] if captured else None
    return app, provider


def _token_headers(client: TestClient, persona: str) -> dict[str, str]:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


class TestAccessScopeActorName:
    def test_actor_name_fallback_chain(self) -> None:
        with_display = AccessScope(
            org_id="org-a",
            user_id="usr_alice",
            subject_key="usr_alice",
            email="alice@example.com",
            display_name="Alice Admin",
            auth_mode="oidc",
        )
        assert with_display.actor_name == "Alice Admin"

        with_email_only = AccessScope(
            org_id="org-a",
            user_id="usr_alice",
            subject_key="usr_alice",
            email="alice@example.com",
            display_name=None,
            auth_mode="oidc",
        )
        assert with_email_only.actor_name == "alice@example.com"

        with_empty_display = AccessScope(
            org_id="org-a",
            user_id="usr_alice",
            subject_key="usr_alice",
            email="alice@example.com",
            display_name="",
            auth_mode="oidc",
        )
        assert with_empty_display.actor_name == "alice@example.com"

        with_user_id_only = AccessScope(
            org_id="org-a",
            user_id="usr_alice",
            subject_key="usr_alice",
            email=None,
            display_name=None,
            auth_mode="oidc",
        )
        assert with_user_id_only.actor_name == "usr_alice"

        system_scope = AccessScope.system_default()
        assert system_scope.actor_name is None

        empty_user_scope = AccessScope(
            org_id="default",
            user_id="",
            subject_key="",
            email=None,
            display_name=None,
            auth_mode="disabled",
        )
        assert empty_user_scope.actor_name is None

    def test_authorizers_copy_email_and_display_name(self) -> None:
        principal = Principal(
            user_id="usr_alice",
            org_id="org-alpha",
            roles=frozenset({"editor"}),
            email="alice@alpha.example",
            display_name="Alice Admin",
        )
        local_scope = LocalAuthorizer().resolve_scope(principal)
        assert local_scope.email == "alice@alpha.example"
        assert local_scope.display_name == "Alice Admin"
        assert local_scope.actor_name == "Alice Admin"

        rbac_scope = RbacAuthorizer(auth_mode="fake-oidc").resolve_scope(principal)
        assert rbac_scope.email == "alice@alpha.example"
        assert rbac_scope.display_name == "Alice Admin"
        assert rbac_scope.actor_name == "Alice Admin"


class TestAuditAttributionEndToEnd:
    def test_fake_oidc_records_and_updates_attribution(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        assert provider is not None
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            alice = _token_headers(client, "alice")

            upload_resp = client.post(
                "/api/documents/upload",
                headers=alice,
                files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_resp.status_code == 200, upload_resp.text
            doc_id = upload_resp.json()["id"]

            # Importing a Docling analysis records an analysis DocumentVersion.
            import_resp = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert import_resp.status_code == 200, import_resp.text
            analysis_id = import_resp.json()["id"]

            versions_resp = client.get(f"/api/documents/{doc_id}/versions", headers=alice)
            assert versions_resp.status_code == 200, versions_resp.text
            versions = versions_resp.json()
            assert len(versions) >= 1
            assert versions[0]["createdByUserId"] == "usr_alice"
            assert versions[0]["createdByName"] == "Alice Admin"

            # Alice loads the editor and saves an edit.
            editor_resp = client.get(f"/api/documents/{doc_id}/analysis-editor", headers=alice)
            assert editor_resp.status_code == 200, editor_resp.text
            text_el = next(
                el for el in editor_resp.json()["model"]["elements"] if el["type"] == "text"
            )
            save_resp = client.post(
                f"/api/documents/{doc_id}/analysis-edits",
                headers=alice,
                json={
                    "expectedAppliedThroughSequence": 0,
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": text_el["id"],
                            "text": "Edited by Alice",
                        }
                    ],
                },
            )
            assert save_resp.status_code == 200, save_resp.text
            saved_history = save_resp.json()["history"]
            assert saved_history is not None
            assert len(saved_history) == 1
            assert saved_history[0]["createdByUserId"] == "usr_alice"
            assert saved_history[0]["createdByName"] == "Alice Admin"

            expected_hash = hash_command(
                "",
                1,
                EditCommand(
                    "replaceText",
                    {"elementId": text_el["id"], "text": "Edited by Alice"},
                ),
            )
            assert saved_history[0]["commandHash"] == expected_hash

            history_resp = client.get(
                f"/api/documents/{doc_id}/analysis-edits/history", headers=alice
            )
            assert history_resp.status_code == 200, history_resp.text
            assert history_resp.json()[0]["createdByUserId"] == "usr_alice"
            assert history_resp.json()[0]["createdByName"] == "Alice Admin"

            # Alice verifies page 1.
            verify_alice = client.put(f"/api/analyses/{analysis_id}/page-reviews/1", headers=alice)
            assert verify_alice.status_code == 200, verify_alice.text
            alice_page = verify_alice.json()["pages"][0]
            assert alice_page["verifiedByUserId"] == "usr_alice"
            assert alice_page["verifiedByName"] == "Alice Admin"

            # Mint a JWT for a second same-org editor via the app's FakeOidcProvider
            # without modifying DEFAULT_DEV_PERSONAS.
            eve_persona = DevPersona(
                id="eve",
                user_id="usr_eve",
                email="eve@alpha.example",
                display_name="Eve Editor",
                org_id="org-alpha",
                org_name="Alpha Corp",
                roles=("editor",),
            )
            eve_token = provider.mint_tokens(eve_persona)["access_token"]
            eve = {"Authorization": f"Bearer {eve_token}"}

            # Eve re-verifies page 1 -> attribution updates to Eve.
            verify_eve = client.put(f"/api/analyses/{analysis_id}/page-reviews/1", headers=eve)
            assert verify_eve.status_code == 200, verify_eve.text
            eve_page = verify_eve.json()["pages"][0]
            assert eve_page["verifiedByUserId"] == "usr_eve"
            assert eve_page["verifiedByName"] == "Eve Editor"

            read_reviews = client.get(f"/api/analyses/{analysis_id}/page-reviews", headers=alice)
            assert read_reviews.status_code == 200, read_reviews.text
            assert read_reviews.json()["pages"][0]["verifiedByUserId"] == "usr_eve"
            assert read_reviews.json()["pages"][0]["verifiedByName"] == "Eve Editor"

            # Eve saves a second edit -> each history row preserves its own author.
            eve_save = client.post(
                f"/api/documents/{doc_id}/analysis-edits",
                headers=eve,
                json={
                    "expectedAppliedThroughSequence": 1,
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": text_el["id"],
                            "text": "Edited by Eve",
                        }
                    ],
                },
            )
            assert eve_save.status_code == 200, eve_save.text
            history_after = client.get(
                f"/api/documents/{doc_id}/analysis-edits/history", headers=alice
            ).json()
            assert [(e["createdByUserId"], e["createdByName"]) for e in history_after] == [
                ("usr_alice", "Alice Admin"),
                ("usr_eve", "Eve Editor"),
            ]

    def test_auth_mode_disabled_leaves_attribution_none_and_preserves_command_hash(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch, auth_mode="disabled")
        assert provider is None
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            doc_id = client.post(
                "/api/documents/upload",
                files={"file": ("local.pdf", pdf_bytes, "application/pdf")},
            ).json()["id"]
            analysis_id = client.post(
                "/api/analyses/import",
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            ).json()["id"]

            versions = client.get(f"/api/documents/{doc_id}/versions").json()
            assert len(versions) >= 1
            assert versions[0]["createdByUserId"] is None
            assert versions[0]["createdByName"] is None

            editor = client.get(f"/api/documents/{doc_id}/analysis-editor").json()
            text_el = next(el for el in editor["model"]["elements"] if el["type"] == "text")
            save_resp = client.post(
                f"/api/documents/{doc_id}/analysis-edits",
                json={
                    "expectedAppliedThroughSequence": 0,
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": text_el["id"],
                            "text": "Edited locally",
                        }
                    ],
                },
            )
            assert save_resp.status_code == 200, save_resp.text
            history = client.get(f"/api/documents/{doc_id}/analysis-edits/history").json()
            assert len(history) == 1
            assert history[0]["createdByUserId"] is None
            assert history[0]["createdByName"] is None
            assert history[0]["commandHash"] == hash_command(
                "",
                1,
                EditCommand(
                    "replaceText",
                    {"elementId": text_el["id"], "text": "Edited locally"},
                ),
            )

            review = client.put(f"/api/analyses/{analysis_id}/page-reviews/1").json()
            assert review["pages"][0]["verifiedByUserId"] is None
            assert review["pages"][0]["verifiedByName"] is None
