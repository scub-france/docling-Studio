"""End-to-end cross-tenant API isolation and AUTH_MODE=disabled regression suite (Issue 449).

Verifies against the full wired FastAPI application (`main.create_app`):
1. Under `AUTH_MODE=fake-oidc`, Org B (`charlie` in `org-beta`, holding org-admin
   permissions) receives `404` for every Org A (`alice` in `org-alpha`) resource ID
   across documents, analyses, previews, page sizes, exports, analysis edits,
   page reviews, ask turns/threads, and versions, plus empty lists on collection
   endpoints and store document lists — while same-org teammate `bob` (`org-alpha`
   viewer) can read them.
2. Org-namespaced disk storage (`<upload_dir>/<org_id>/...` and
   `<artifact_root>/<org_id>/...`), background analysis worker execution,
   per-org sample documents, and org-scoped `PreviewCache` stay isolated.
3. `AUTH_MODE=disabled` stays 100% functional out of the box with zero auth headers.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import pypdfium2 as pdfium
import pytest
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size
from fastapi.testclient import TestClient

import bootstrap.factories as factories_module
import persistence.database as db_module
from domain.access_context import system_access_scope
from domain.ask import Ranking
from domain.models import DocumentStoreLink
from domain.value_objects import ConversionResult, DocumentStoreLinkState, PageDetail
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from services.ask_service import AskService

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "tenant-e2e.db"))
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
    title: str = "Quarterly Report", body: str = "Confidential acme text"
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


class _DeterministicRanker:
    """In-memory SectionRanker double so Ask turns run end-to-end without model downloads."""

    def rank(self, question: str, passages: list[str]) -> Ranking:
        del question
        return Ranking(scores=tuple(1.0 - idx * 0.1 for idx in range(len(passages))))


def _build_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, auth_mode: str) -> FastAPI:
    cfg = Settings(
        conversion_engine="remote",
        mcp_enabled=False,
        api_allowed_hosts=["localhost"],
        auth_mode=auth_mode,
        rate_limit_rpm=0,
        db_path=str(tmp_path / "tenant-e2e.db"),
        upload_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(factories_module, "settings", cfg)
    return create_app(cfg)


def _wire_fast_test_doubles(app: FastAPI) -> None:
    """Wire fast deterministic converter, rasterizer, and ranker doubles into AppState."""
    state = app.state.container

    # Deterministic preview rasterizer (no poppler subprocess needed in CI).
    preview_service = state.preview_service
    assert preview_service is not None
    rasterizer = MagicMock()
    rasterizer.render_page.return_value = b"\x89PNG\r\n\x1a\nfake-png"
    preview_service._rasterizer = rasterizer

    # Deterministic converter for background POST /api/analyses runs.
    analysis_service = state.analysis_service
    assert analysis_service is not None
    converter = AsyncMock()
    converter.convert.return_value = ConversionResult(
        page_count=1,
        content_markdown="# Converted\n\nBackground worker content.",
        content_html="<h1>Converted</h1><p>Background worker content.</p>",
        pages=[PageDetail(page_number=1, width=612.0, height=792.0)],
        document_json=DoclingDocument(name="bg").model_dump_json(),
    )
    analysis_service._converter = converter

    # Deterministic ranker for Ask SSE turns (find level, stores real threads in SQLite).
    ask_service = state.ask_service
    assert ask_service is not None
    app.state.container = dataclasses.replace(
        state,
        ask_service=AskService(
            documents=ask_service._documents,
            threads=ask_service._threads,
            ranker=_DeterministicRanker(),
            chat=None,
            config=ask_service.config,
        ),
    )


def _token_headers(client: TestClient, persona: str) -> dict[str, str]:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _wait_for_analysis_complete(
    client: TestClient, analysis_id: str, headers: dict[str, str] | None = None
) -> dict:
    """Poll GET /api/analyses/{id} until the fast background stub finishes."""
    for _ in range(50):
        resp = client.get(f"/api/analyses/{analysis_id}", headers=headers or {})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        if data["status"] in ("COMPLETED", "FAILED"):
            return data
        client.get("/api/health")
    raise AssertionError(f"Analysis {analysis_id} did not complete in time")


class TestCrossTenantApiIsolation:
    """Org B (`charlie`) must see empty lists and 404 for every Org A (`alice`) resource."""

    def test_org_b_receives_404_and_empty_collections_for_all_org_a_resources(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)
            alice = _token_headers(client, "alice")  # org-alpha (admin, editor)
            bob = _token_headers(client, "bob")  # org-alpha (viewer)
            charlie = _token_headers(client, "charlie")  # org-beta (admin)

            # 1. Alice uploads a PDF -> stored under <upload_dir>/org-alpha/
            upload_resp = client.post(
                "/api/documents/upload",
                headers=alice,
                files={"file": ("acme-secret.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_resp.status_code == 200, upload_resp.text
            doc_a = upload_resp.json()["id"]
            assert len(list((tmp_path / "uploads" / "org-alpha").iterdir())) == 1
            assert not (tmp_path / "uploads" / "org-beta").exists()

            # 2. Alice triggers a background analysis -> worker executes in org-alpha
            bg_create = client.post("/api/analyses", headers=alice, json={"documentId": doc_a})
            assert bg_create.status_code == 200, bg_create.text
            bg_analysis_id = bg_create.json()["id"]
            bg_done = _wait_for_analysis_complete(client, bg_analysis_id, headers=alice)
            assert bg_done["status"] == "COMPLETED"
            assert (tmp_path / "artifacts" / "org-alpha" / bg_analysis_id).is_dir()

            # 3. Alice imports a Docling analysis with readable sections/pages
            import_resp = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_a, "document": _sample_docling_payload()},
            )
            assert import_resp.status_code == 200, import_resp.text
            analysis_a = import_resp.json()["id"]
            assert (tmp_path / "artifacts" / "org-alpha" / analysis_a).is_dir()

            # 4. Alice loads editor and saves an edit
            editor_resp = client.get(f"/api/documents/{doc_a}/analysis-editor", headers=alice)
            assert editor_resp.status_code == 200, editor_resp.text
            text_el = next(
                el for el in editor_resp.json()["model"]["elements"] if el["type"] == "text"
            )
            save_edit_resp = client.post(
                f"/api/documents/{doc_a}/analysis-edits",
                headers=alice,
                json={
                    "expectedAppliedThroughSequence": 0,
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": text_el["id"],
                            "text": "Updated confidential acme text",
                        }
                    ],
                },
            )
            assert save_edit_resp.status_code == 200, save_edit_resp.text

            # 5. Alice verifies page 1
            review_resp = client.put(f"/api/analyses/{analysis_a}/page-reviews/1", headers=alice)
            assert review_resp.status_code == 200, review_resp.text
            assert review_resp.json()["verifiedCount"] == 1

            # 6. Alice asks a question (SSE stream) and persists an Ask thread
            ask_resp = client.post(
                f"/api/analyses/{analysis_a}/ask",
                headers=alice,
                json={"question": "What is in the quarterly report?"},
            )
            assert ask_resp.status_code == 200, ask_resp.text
            assert "event: done" in ask_resp.text
            thread_resp = client.get(f"/api/analyses/{analysis_a}/ask/thread", headers=alice)
            assert thread_resp.status_code == 200, thread_resp.text
            assert len(thread_resp.json()["messages"]) == 2

            # 7. Alice fetches versions (recorded automatically on analysis completion/import)
            versions_resp = client.get(f"/api/documents/{doc_a}/versions", headers=alice)
            assert versions_resp.status_code == 200, versions_resp.text
            versions_a = versions_resp.json()
            assert len(versions_a) >= 1
            version_a = versions_a[0]["id"]

            # 8. Alice fetches preview (populates PreviewCache under org-alpha) & page sizes
            preview_resp = client.get(
                f"/api/documents/{doc_a}/preview?page=1&dpi=150&format=png", headers=alice
            )
            assert preview_resp.status_code == 200
            assert preview_resp.content.startswith(b"\x89PNG")
            pages_resp = client.get(f"/api/documents/{doc_a}/pages", headers=alice)
            assert pages_resp.status_code == 200
            assert len(pages_resp.json()) == 1

            # 9. Alice opens org-alpha's sample document
            sample_a = client.post("/api/sample-document", headers=alice)
            assert sample_a.status_code == 201, sample_a.text
            sample_doc_a = sample_a.json()["documentId"]

            # 10. Link Alice's document to the seeded default store and verify store isolation
            async def _link_doc_a() -> None:
                with system_access_scope(org_id="org-alpha", user_id="alice"):
                    await SqliteDocumentStoreLinkRepository().upsert(
                        DocumentStoreLink(
                            id="link-alpha",
                            document_id=doc_a,
                            store_id="default",
                            state=DocumentStoreLinkState.INGESTED,
                            chunkset_hash="hash-alpha",
                            last_push_at=datetime.now(UTC),
                        )
                    )

            asyncio.run(_link_doc_a())

            # Alice sees 1 linked document on `default` store; Charlie sees 0 and empty list.
            alice_stores = client.get("/api/stores", headers=alice)
            assert alice_stores.status_code == 200, alice_stores.text
            default_for_alice = next(s for s in alice_stores.json() if s["slug"] == "default")
            assert default_for_alice["documentCount"] == 1
            alice_store_docs = client.get("/api/stores/default/documents", headers=alice)
            assert alice_store_docs.status_code == 200, alice_store_docs.text
            assert [d["docId"] for d in alice_store_docs.json()] == [doc_a]

            charlie_stores = client.get("/api/stores", headers=charlie)
            assert charlie_stores.status_code == 200, charlie_stores.text
            default_for_charlie = next(s for s in charlie_stores.json() if s["slug"] == "default")
            assert default_for_charlie["documentCount"] == 0
            charlie_store_docs = client.get("/api/stores/default/documents", headers=charlie)
            assert charlie_store_docs.status_code == 200, charlie_store_docs.text
            assert charlie_store_docs.json() == []

            # Sanity: same-org viewer Bob (org-alpha) CAN read Alice's resources.
            assert client.get(f"/api/documents/{doc_a}", headers=bob).status_code == 200
            assert client.get(f"/api/analyses/{analysis_a}", headers=bob).status_code == 200
            assert (
                client.get(f"/api/documents/{doc_a}/preview?page=1", headers=bob).status_code == 200
            )
            assert (
                client.get(f"/api/documents/{doc_a}/export?format=md", headers=bob).status_code
                == 200
            )
            assert (
                client.get(f"/api/documents/{doc_a}/analysis-editor", headers=bob).status_code
                == 200
            )
            assert (
                client.get(f"/api/analyses/{analysis_a}/page-reviews", headers=bob).status_code
                == 200
            )
            assert (
                client.get(f"/api/analyses/{analysis_a}/ask/thread", headers=bob).status_code == 200
            )
            assert client.get(f"/api/documents/{doc_a}/versions", headers=bob).status_code == 200
            assert (
                client.get("/api/sample-document", headers=bob).json()["documentId"] == sample_doc_a
            )

            # --- Org B (Charlie) sees empty lists on ALL collection endpoints ---
            assert client.get("/api/documents", headers=charlie).json() == []
            assert client.get("/api/documents/analysis-overview", headers=charlie).json() == []
            assert client.get("/api/analyses", headers=charlie).json() == []
            assert client.get("/api/analyses/summaries", headers=charlie).json() == []
            assert client.get(f"/api/analyses?documentId={doc_a}", headers=charlie).json() == []
            assert (
                client.get(f"/api/analyses/summaries?documentId={doc_a}", headers=charlie).json()
                == []
            )
            sample_desc_b = client.get("/api/sample-document", headers=charlie)
            assert sample_desc_b.status_code == 200
            assert sample_desc_b.json()["documentId"] is None

            # --- Org B (Charlie) receives 404 for EVERY Org A resource ID ---
            cross_tenant_probes: list[tuple[str, str, dict | None]] = [
                # Documents & library
                ("GET", f"/api/documents/{doc_a}", None),
                ("DELETE", f"/api/documents/{doc_a}", None),
                ("PUT", f"/api/documents/{doc_a}/current-analysis", {"analysisId": analysis_a}),
                # Analyses
                ("GET", f"/api/analyses/{analysis_a}", None),
                ("POST", "/api/analyses", {"documentId": doc_a}),
                (
                    "POST",
                    "/api/analyses/import",
                    {"documentId": doc_a, "document": _sample_docling_payload()},
                ),
                ("POST", f"/api/analyses/{bg_analysis_id}/reproduce", None),
                ("DELETE", f"/api/analyses/{analysis_a}", None),
                # Previews & page sizes (even with warm PreviewCache)
                ("GET", f"/api/documents/{doc_a}/preview?page=1&dpi=150&format=png", None),
                ("GET", f"/api/documents/{doc_a}/pages", None),
                # Exports
                ("GET", f"/api/documents/{doc_a}/export?format=pdf", None),
                ("GET", f"/api/documents/{doc_a}/export?format=md", None),
                ("GET", f"/api/documents/{doc_a}/export?format=md&analysisId={analysis_a}", None),
                ("GET", f"/api/documents/{doc_a}/export?format=json", None),
                (
                    "GET",
                    f"/api/documents/{doc_a}/export?format=md&analysisId={analysis_a}&edited=true",
                    None,
                ),
                # Analysis edits
                ("GET", f"/api/documents/{doc_a}/analysis-editor", None),
                ("GET", f"/api/documents/{doc_a}/analysis-edits/history", None),
                (
                    "POST",
                    f"/api/documents/{doc_a}/analysis-edits/preview",
                    {
                        "expectedAppliedThroughSequence": 1,
                        "commands": [
                            {"type": "replaceText", "elementId": text_el["id"], "text": "tamper"}
                        ],
                    },
                ),
                (
                    "POST",
                    f"/api/documents/{doc_a}/analysis-edits",
                    {
                        "expectedAppliedThroughSequence": 1,
                        "commands": [
                            {"type": "replaceText", "elementId": text_el["id"], "text": "tamper"}
                        ],
                    },
                ),
                (
                    "PATCH",
                    f"/api/documents/{doc_a}/analysis-edits/history/1",
                    {"active": False, "expectedAppliedThroughSequence": 1},
                ),
                # Page reviews
                ("GET", f"/api/analyses/{analysis_a}/page-reviews", None),
                ("PUT", f"/api/analyses/{analysis_a}/page-reviews/1", None),
                ("DELETE", f"/api/analyses/{analysis_a}/page-reviews/1", None),
                # Ask turns & threads
                ("POST", f"/api/analyses/{analysis_a}/ask", {"question": "Steal secrets?"}),
                ("GET", f"/api/analyses/{analysis_a}/ask/thread", None),
                ("DELETE", f"/api/analyses/{analysis_a}/ask/thread", None),
                # Versions
                ("GET", f"/api/documents/{doc_a}/versions", None),
                ("POST", f"/api/documents/{doc_a}/versions/{version_a}/restore", None),
            ]
            for method, path, body in cross_tenant_probes:
                kwargs = {"json": body} if body is not None else {}
                resp = client.request(method, path, headers=charlie, **kwargs)
                assert resp.status_code == 404, (
                    f"Org B (charlie) expected 404 on {method} {path}, "
                    f"got {resp.status_code}: {resp.text}"
                )

            # --- Org B creates its own resources and cannot mix Org A IDs into them ---
            upload_b = client.post(
                "/api/documents/upload",
                headers=charlie,
                files={"file": ("beta.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_b.status_code == 200, upload_b.text
            doc_b = upload_b.json()["id"]
            assert len(list((tmp_path / "uploads" / "org-beta").iterdir())) == 1

            assert (
                client.put(
                    f"/api/documents/{doc_b}/current-analysis",
                    headers=charlie,
                    json={"analysisId": analysis_a},
                ).status_code
                == 404
            )
            assert (
                client.get(
                    f"/api/documents/{doc_b}/export?format=md&analysisId={analysis_a}",
                    headers=charlie,
                ).status_code
                == 404
            )
            assert (
                client.get(
                    f"/api/documents/{doc_b}/analysis-editor?analysisId={analysis_a}",
                    headers=charlie,
                ).status_code
                == 404
            )
            assert (
                client.post(
                    f"/api/documents/{doc_b}/versions/{version_a}/restore",
                    headers=charlie,
                ).status_code
                == 404
            )

            # Per-org sample document: Charlie gets an independent sample in org-beta
            sample_b = client.post("/api/sample-document", headers=charlie)
            assert sample_b.status_code == 201, sample_b.text
            assert sample_b.json()["documentId"] != sample_doc_a
            assert len(client.get("/api/documents", headers=charlie).json()) == 2
            assert len(client.get("/api/documents", headers=alice).json()) == 2

            # --- Verify Alice's resources and state are completely untouched ---
            assert client.get(f"/api/documents/{doc_a}", headers=alice).status_code == 200
            assert client.get(f"/api/analyses/{analysis_a}", headers=alice).status_code == 200
            assert (
                client.get(f"/api/analyses/{analysis_a}/page-reviews", headers=alice).json()[
                    "verifiedCount"
                ]
                == 1
            )
            assert (
                len(
                    client.get(f"/api/analyses/{analysis_a}/ask/thread", headers=alice).json()[
                        "messages"
                    ]
                )
                == 2
            )
            assert (
                "Updated confidential acme text"
                in client.get(f"/api/documents/{doc_a}/export?format=md", headers=alice).text
            )


class TestAuthModeDisabledEndToEnd:
    """`AUTH_MODE=disabled` must stay 100% functional out of the box with no auth headers."""

    def test_full_single_tenant_workflow_without_auth_headers(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app = _build_app(tmp_path, monkeypatch, auth_mode="disabled")
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)

            # Upload -> stored under <upload_dir>/default/
            uploaded = client.post(
                "/api/documents/upload",
                files={"file": ("local.pdf", pdf_bytes, "application/pdf")},
            )
            assert uploaded.status_code == 200, uploaded.text
            doc_id = uploaded.json()["id"]
            assert len(list((tmp_path / "uploads" / "default").iterdir())) == 1

            # Import analysis -> artifacts under artifacts/default/
            imported = client.post(
                "/api/analyses/import",
                json={"documentId": doc_id, "document": _sample_docling_payload("Local", "Hello")},
            )
            assert imported.status_code == 200, imported.text
            analysis_id = imported.json()["id"]
            assert (tmp_path / "artifacts" / "default" / analysis_id).is_dir()

            # Read documents, overview, analyses, summaries, preview, pages, exports
            assert [d["id"] for d in client.get("/api/documents").json()] == [doc_id]
            assert client.get("/api/documents/analysis-overview").status_code == 200
            assert client.get(f"/api/documents/{doc_id}").json()["currentAnalysisId"] == analysis_id
            assert client.get(f"/api/analyses/{analysis_id}").status_code == 200
            assert len(client.get("/api/analyses/summaries").json()) == 1
            assert client.get(f"/api/documents/{doc_id}/preview?page=1").status_code == 200
            assert client.get(f"/api/documents/{doc_id}/pages").status_code == 200
            assert client.get(f"/api/documents/{doc_id}/export?format=pdf").status_code == 200
            assert "Hello" in client.get(f"/api/documents/{doc_id}/export?format=md").text

            # Edit, page review, ask thread, versions, sample document, delete
            editor = client.get(f"/api/documents/{doc_id}/analysis-editor")
            assert editor.status_code == 200
            text_el = next(el for el in editor.json()["model"]["elements"] if el["type"] == "text")
            saved = client.post(
                f"/api/documents/{doc_id}/analysis-edits",
                json={
                    "expectedAppliedThroughSequence": 0,
                    "commands": [
                        {"type": "replaceText", "elementId": text_el["id"], "text": "Edited"}
                    ],
                },
            )
            assert saved.status_code == 200

            assert client.put(f"/api/analyses/{analysis_id}/page-reviews/1").status_code == 200
            ask_resp = client.post(
                f"/api/analyses/{analysis_id}/ask", json={"question": "What does it say?"}
            )
            assert ask_resp.status_code == 200
            assert "event: done" in ask_resp.text
            assert (
                len(client.get(f"/api/analyses/{analysis_id}/ask/thread").json()["messages"]) == 2
            )
            assert client.delete(f"/api/analyses/{analysis_id}/ask/thread").status_code == 204
            assert client.get(f"/api/analyses/{analysis_id}/ask/thread").json()["messages"] == []

            versions = client.get(f"/api/documents/{doc_id}/versions").json()
            assert len(versions) >= 1
            assert (
                client.post(
                    f"/api/documents/{doc_id}/versions/{versions[0]['id']}/restore"
                ).status_code
                == 200
            )

            sample = client.post("/api/sample-document")
            assert sample.status_code == 201
            assert (
                client.get("/api/sample-document").json()["documentId"]
                == sample.json()["documentId"]
            )

            assert client.delete(f"/api/documents/{doc_id}").status_code == 204
            assert client.get(f"/api/documents/{doc_id}").status_code == 404
