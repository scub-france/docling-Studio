"""End-to-end tests for document visibility (`private` / `org`) and owner/admin guardrails.

Covers:
1. Pure unit invariants on `AccessScope.can_manage_owned` and `document_read_access_sql`.
2. Private upload (`?visibility=private`) and strict intra-org isolation across REST
   collections, store counts, child endpoints (previews, exports, editor, page reviews,
   ask, versions, chunks, pushes), and direct mutation probes (`404`, never `403`).
3. Real `/mcp` tool isolation for private documents (including warm `ParseLoader._cache`),
   verifying owner + org-admin access vs non-owner viewer/editor `Document not found`,
   and immediate visibility after publishing `private -> org`.
4. Publishing `private -> org` via `PATCH /api/documents/{doc_id}` and per-document
   capability flags (`canEdit`, `canDelete`, `canManageAccess`) for owner, admin,
   non-owner editor, and viewer.
5. Non-owner editor guardrails (`403`) on `DELETE /api/documents/{doc_id}`,
   `DELETE /api/analyses/{analysis_id}`, and `PATCH /api/documents/{doc_id}`, while
   owner, analysis creator, and org admin succeed (`200` / `204`).
6. Cross-org admin (`charlie` in `org-beta`) always gets `404` (never `403`).
7. Shared sample document cannot be made private (`400`, `canManageAccess=False`).
8. `AUTH_MODE=disabled` continues allowing reads, private uploads, visibility toggles,
   and deletes cleanly.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pypdfium2 as pdfium
import pytest
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

import bootstrap.factories as factories_module
import main as main_module
import persistence.database as db_module
from bootstrap.factories import build_document_tools, build_parse_loader
from bootstrap.mcp_mount import mount_mcp_server
from domain.access_context import bind_access_scope, system_access_scope, unbind_access_scope
from domain.ask import Ranking
from domain.authorization import (
    ALL_PERMISSIONS,
    EDITOR_PERMISSIONS,
    MCP_PERMISSIONS,
    VIEWER_PERMISSIONS,
    AccessScope,
    Action,
    Permission,
    Resource,
)
from domain.mcp_config import McpRuntimeConfig
from domain.models import (
    AnalysisJob,
    AnalysisOutput,
    Chunk,
    ChunkPush,
    Document,
    DocumentStoreLink,
)
from domain.value_objects import (
    ConversionResult,
    DocumentStoreLinkState,
    DocumentVisibility,
    PageDetail,
)
from infra.auth import DEV_PERSONA_GRANT_TYPE, DevPersona, FakeOidcProvider, OidcJwksTokenVerifier
from infra.auth.mcp_resource import McpClaimMapper
from infra.settings import Settings
from infra.settings import settings as real_settings
from persistence.access_sql import document_read_access_sql
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.chunk_push_repo import SqliteChunkPushRepository
from persistence.chunk_repo import SqliteChunkRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from services.ask_service import AskService
from services.current_analysis import CurrentAnalysisResolver
from services.document_service import DocumentConfig, DocumentService, UploadRefusedError
from tests.app_state import wire_state
from tests.navigation_fixtures import (
    PREAVIS_REF,
    PREAVIS_TEXT,
    SECTIONED,
    FakeRasterizer,
    anchor_uri,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


EVE_PERSONA = DevPersona(
    id="eve",
    user_id="usr_eve",
    email="eve@alpha.example",
    display_name="Eve Editor",
    org_id="org-alpha",
    org_name="Alpha Corp",
    roles=("editor",),
)
FRANK_PERSONA = DevPersona(
    id="frank",
    user_id="usr_frank",
    email="frank@alpha.example",
    display_name="Frank Editor",
    org_id="org-alpha",
    org_name="Alpha Corp",
    roles=("editor",),
)

MCP_ISSUER = "https://idp.visibility.test"
MCP_RESOURCE = "https://studio.visibility.test/mcp"
MCP_AUDIENCE = "docling-mcp"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "visibility.db"))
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
    title: str = "Confidential Memo", body: str = "Private financial forecast"
) -> dict:
    doc = DoclingDocument(name="memo")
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
    def rank(self, question: str, passages: list[str]) -> Ranking:
        del question
        return Ranking(scores=tuple(1.0 - idx * 0.1 for idx in range(len(passages))))


def _build_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, auth_mode: str = "fake-oidc"
) -> tuple[FastAPI, FakeOidcProvider | None]:
    cfg = Settings(
        conversion_engine="remote",
        mcp_enabled=False,
        api_allowed_hosts=["localhost"],
        auth_mode=auth_mode,
        rate_limit_rpm=0,
        db_path=str(tmp_path / "visibility.db"),
        upload_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(factories_module, "settings", cfg)
    provider: FakeOidcProvider | None = None
    if auth_mode == "fake-oidc":
        provider = FakeOidcProvider(
            default_audience=cfg.oidc_audience or cfg.oidc_client_id,
            org_id_claim="org_id",
            roles_claim="roles",
        )
        monkeypatch.setattr(main_module, "build_fake_oidc_provider", lambda _s=None: provider)
    app = main_module.create_app(cfg)
    return app, provider


def _wire_fast_test_doubles(app: FastAPI) -> None:
    state = app.state.container
    preview_service = state.preview_service
    assert preview_service is not None
    rasterizer = MagicMock()
    rasterizer.render_page.return_value = b"\x89PNG\r\n\x1a\nfake-png"
    preview_service._rasterizer = rasterizer

    analysis_service = state.analysis_service
    assert analysis_service is not None
    converter = AsyncMock()
    converter.convert.return_value = ConversionResult(
        page_count=1,
        content_markdown="# Converted\n\nPrivate body.",
        content_html="<h1>Converted</h1><p>Private body.</p>",
        pages=[PageDetail(page_number=1, width=612.0, height=792.0)],
        document_json=DoclingDocument(name="bg").model_dump_json(),
    )
    analysis_service._converter = converter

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


def _persona_headers(client: TestClient, persona: str) -> dict[str, str]:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _mint_headers(provider: FakeOidcProvider, persona: DevPersona) -> dict[str, str]:
    claims = provider.build_persona_claims(persona)
    token = provider.sign_claims(claims)
    return {"Authorization": f"Bearer {token}"}


def _parse_mcp_response(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        return response.json()
    for line in response.text.splitlines():
        if line.startswith("data:"):
            data = line[len("data:") :].strip()
            if data:
                return json.loads(data)
    raise AssertionError(f"No JSON-RPC payload in MCP response: {response.text!r}")


def _tool_call_body(name: str, arguments: dict[str, Any], req_id: int = 1) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


def _idp_client(provider: FakeOidcProvider) -> httpx.AsyncClient:
    async def discovery(_request):
        return JSONResponse(provider.discovery_document(MCP_ISSUER))

    async def jwks(_request):
        return JSONResponse(provider.jwks())

    idp = Starlette(
        routes=[
            Route("/.well-known/openid-configuration", discovery),
            Route("/jwks", jwks),
        ]
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=idp), base_url=MCP_ISSUER)


class TestDomainAndAccessSqlHelpers:
    """Unit tests for `DocumentVisibility`, `AccessScope.can_manage_owned`, and `document_read_access_sql`."""

    def test_can_manage_owned_and_sql_predicate_matrix(self) -> None:
        assert DocumentVisibility.ORG == "org"
        assert DocumentVisibility.PRIVATE == "private"

        disabled_scope = AccessScope.system_default(org_id="default", user_id="system")
        assert disabled_scope.can_manage_owned("usr_someone_else") is True
        assert document_read_access_sql("d", disabled_scope) == (
            "(d.deleted_at IS NULL AND d.org_id = ?)",
            ("default",),
        )

        admin_scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_alice",
            subject_key="usr_alice",
            roles=frozenset({"admin"}),
            permissions=EDITOR_PERMISSIONS | {Permission(Resource.ORG, Action.MANAGE)},
            auth_mode="fake-oidc",
        )
        assert admin_scope.can_manage_owned("usr_eve") is True
        assert document_read_access_sql("d", admin_scope) == (
            "(d.deleted_at IS NULL AND d.org_id = ?)",
            ("org-alpha",),
        )

        superadmin_scope = AccessScope(
            org_id="org-platform",
            user_id="usr_dana",
            subject_key="usr_dana",
            roles=frozenset({"superadmin"}),
            permissions=ALL_PERMISSIONS,
            auth_mode="fake-oidc",
        )
        assert superadmin_scope.can_manage_owned("usr_eve") is True
        assert document_read_access_sql("d", superadmin_scope) == (
            "(d.deleted_at IS NULL AND d.org_id = ?)",
            ("org-platform",),
        )

        editor_scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_frank",
            subject_key="usr_frank",
            roles=frozenset({"editor"}),
            permissions=EDITOR_PERMISSIONS,
            auth_mode="fake-oidc",
        )
        assert editor_scope.can_manage_owned("usr_frank") is True
        assert editor_scope.can_manage_owned("usr_eve") is False
        editor_sql, editor_params = document_read_access_sql("d", editor_scope)
        assert "d.org_id = ?" in editor_sql
        assert "d.created_by_user_id = ?" in editor_sql
        assert "document_shares" in editor_sql
        assert "workspaces" in editor_sql
        assert editor_params[0] == "org-alpha"
        assert "usr_frank" in editor_params

        viewer_scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_bob",
            subject_key="usr_bob",
            roles=frozenset({"viewer"}),
            permissions=VIEWER_PERMISSIONS,
            auth_mode="fake-oidc",
        )
        assert viewer_scope.can_manage_owned("usr_eve") is False
        viewer_sql, viewer_params = document_read_access_sql("documents", viewer_scope)
        assert "documents.org_id = ?" in viewer_sql
        assert "documents.created_by_user_id = ?" in viewer_sql
        assert "document_shares" in viewer_sql
        assert viewer_params[0] == "org-alpha"
        assert "usr_bob" in viewer_params

        mcp_scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_mcp",
            subject_key="usr_mcp",
            roles=frozenset({"mcp"}),
            permissions=MCP_PERMISSIONS,
            auth_mode="oidc",
        )
        assert mcp_scope.can_manage_owned("usr_eve") is False
        mcp_sql, mcp_params = document_read_access_sql("d", mcp_scope)
        assert "d.org_id = ?" in mcp_sql
        assert "d.created_by_user_id = ?" in mcp_sql
        assert mcp_params[0] == "org-alpha"
        assert "usr_mcp" in mcp_params

    async def test_service_rejects_invalid_visibility_values(self) -> None:
        service = DocumentService(
            document_repo=AsyncMock(),
            analysis_repo=AsyncMock(),
            config=DocumentConfig(),
            link_repo=AsyncMock(),
            store_repo=AsyncMock(),
            pdf_inspector=MagicMock(),
            file_store=MagicMock(),
        )
        with pytest.raises(UploadRefusedError, match="Invalid visibility"):
            await service.upload(
                "doc.pdf", "application/pdf", io.BytesIO(b"%PDF-1.4"), visibility="public"
            )
        with pytest.raises(UploadRefusedError, match="Invalid visibility"):
            await service.update_visibility("doc-1", "public")


class TestPrivateVisibilityAndOwnershipApi:
    """Full-stack REST tests for private/org visibility and owner/admin-only delete/manage."""

    def test_private_upload_intra_org_isolation_publish_and_ownership_guardrails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        assert provider is not None
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)
            alice = _persona_headers(client, "alice")  # org-alpha admin + editor
            bob = _persona_headers(client, "bob")  # org-alpha viewer
            charlie = _persona_headers(client, "charlie")  # org-beta admin
            eve = _mint_headers(provider, EVE_PERSONA)  # org-alpha editor (owner)
            frank = _mint_headers(provider, FRANK_PERSONA)  # org-alpha editor (non-owner)

            # 1. Eve uploads a private PDF and checks response metadata + capabilities
            upload_resp = client.post(
                "/api/documents/upload?visibility=private",
                headers=eve,
                files={"file": ("eve-private.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_resp.status_code == 200, upload_resp.text
            uploaded = upload_resp.json()
            doc_id = uploaded["id"]
            assert uploaded["visibility"] == "private"
            assert uploaded["createdByUserId"] == "usr_eve"
            assert uploaded["canEdit"] is True
            assert uploaded["canDelete"] is True
            assert uploaded["canManageAccess"] is True

            # Invalid visibility query parameter is rejected with 422
            bad_upload = client.post(
                "/api/documents/upload?visibility=public",
                headers=eve,
                files={"file": ("bad.pdf", pdf_bytes, "application/pdf")},
            )
            assert bad_upload.status_code == 422

            # 2. Eve imports an analysis, saves an edit, verifies page 1, runs Ask,
            # warms PreviewCache, adds chunks/push/store link.
            import_resp = client.post(
                "/api/analyses/import",
                headers=eve,
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert import_resp.status_code == 200, import_resp.text
            analysis_id = import_resp.json()["id"]

            editor_resp = client.get(f"/api/documents/{doc_id}/analysis-editor", headers=eve)
            assert editor_resp.status_code == 200, editor_resp.text
            text_el = next(
                el for el in editor_resp.json()["model"]["elements"] if el["type"] == "text"
            )
            edit_resp = client.post(
                f"/api/documents/{doc_id}/analysis-edits",
                headers=eve,
                json={
                    "expectedAppliedThroughSequence": 0,
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": text_el["id"],
                            "text": "Eve edited private text",
                        }
                    ],
                },
            )
            assert edit_resp.status_code == 200, edit_resp.text

            assert (
                client.put(f"/api/analyses/{analysis_id}/page-reviews/1", headers=eve).status_code
                == 200
            )
            ask_resp = client.post(
                f"/api/analyses/{analysis_id}/ask",
                headers=eve,
                json={"question": "What is in the memo?"},
            )
            assert ask_resp.status_code == 200, ask_resp.text
            assert "event: done" in ask_resp.text

            versions_resp = client.get(f"/api/documents/{doc_id}/versions", headers=eve)
            assert versions_resp.status_code == 200, versions_resp.text
            version_id = versions_resp.json()[0]["id"]

            assert (
                client.get(
                    f"/api/documents/{doc_id}/preview?page=1&dpi=150&format=png", headers=eve
                ).status_code
                == 200
            )
            assert client.get(f"/api/documents/{doc_id}/pages", headers=eve).status_code == 200

            async def _seed_chunk_and_store_link() -> None:
                now = datetime.now(UTC)
                with system_access_scope(org_id="org-alpha", user_id="usr_eve"):
                    await SqliteChunkRepository().insert(
                        Chunk(
                            id="chunk-private-1",
                            document_id=doc_id,
                            sequence=0,
                            text="Private chunk text",
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    await SqliteChunkPushRepository().insert(
                        ChunkPush(
                            id="push-private-1",
                            document_id=doc_id,
                            store_id="default",
                            chunkset_hash="hash-priv",
                            chunk_ids=["chunk-private-1"],
                            pushed_at=now,
                        )
                    )
                    await SqliteDocumentStoreLinkRepository().upsert(
                        DocumentStoreLink(
                            id="link-private-1",
                            document_id=doc_id,
                            store_id="default",
                            state=DocumentStoreLinkState.INGESTED,
                            chunkset_hash="hash-priv",
                            last_push_at=now,
                        )
                    )

            asyncio.run(_seed_chunk_and_store_link())

            # 3. Owner (Eve) and org admin (Alice) can read everything and see store count == 1
            for label, headers in (("eve", eve), ("alice", alice)):
                doc_resp = client.get(f"/api/documents/{doc_id}", headers=headers)
                assert doc_resp.status_code == 200, f"{label}: {doc_resp.text}"
                body = doc_resp.json()
                assert body["visibility"] == "private"
                assert body["createdByUserId"] == "usr_eve"
                assert body["canEdit"] is True
                assert body["canDelete"] is True
                assert body["canManageAccess"] is True

                assert [d["id"] for d in client.get("/api/documents", headers=headers).json()] == [
                    doc_id
                ]
                assert (
                    len(client.get("/api/documents/analysis-overview", headers=headers).json()) == 1
                )
                assert len(client.get("/api/analyses", headers=headers).json()) == 1
                assert (
                    client.get(f"/api/analyses/{analysis_id}", headers=headers).status_code == 200
                )
                stores = client.get("/api/stores", headers=headers).json()
                assert next(s for s in stores if s["slug"] == "default")["documentCount"] == 1
                store_docs = client.get("/api/stores/default/documents", headers=headers).json()
                assert [d["docId"] for d in store_docs] == [doc_id]

            # 4. Same-org viewer (Bob) and non-owner editor (Frank) see 0 docs / empty collections
            for label, headers in (("bob", bob), ("frank", frank)):
                assert client.get("/api/documents", headers=headers).json() == [], label
                assert (
                    client.get("/api/documents/analysis-overview", headers=headers).json() == []
                ), label
                assert client.get("/api/analyses", headers=headers).json() == [], label
                assert client.get("/api/analyses/summaries", headers=headers).json() == [], label
                assert (
                    client.get(f"/api/analyses?documentId={doc_id}", headers=headers).json() == []
                ), label
                stores = client.get("/api/stores", headers=headers).json()
                assert next(s for s in stores if s["slug"] == "default")["documentCount"] == 0, (
                    label
                )
                assert client.get("/api/stores/default/documents", headers=headers).json() == [], (
                    label
                )

            # 5. Same-org viewer (Bob) and non-owner editor (Frank) receive 404 on direct probes
            read_probes: list[tuple[str, str, dict | None]] = [
                ("GET", f"/api/documents/{doc_id}", None),
                ("GET", f"/api/analyses/{analysis_id}", None),
                ("GET", f"/api/documents/{doc_id}/preview?page=1&dpi=150&format=png", None),
                ("GET", f"/api/documents/{doc_id}/pages", None),
                ("GET", f"/api/documents/{doc_id}/export?format=pdf", None),
                ("GET", f"/api/documents/{doc_id}/export?format=md", None),
                ("GET", f"/api/documents/{doc_id}/export?format=json", None),
                ("GET", f"/api/documents/{doc_id}/analysis-editor", None),
                ("GET", f"/api/documents/{doc_id}/analysis-edits/history", None),
                ("GET", f"/api/analyses/{analysis_id}/page-reviews", None),
                ("GET", f"/api/analyses/{analysis_id}/ask/thread", None),
                ("POST", f"/api/analyses/{analysis_id}/ask", {"question": "Leak?"}),
                ("GET", f"/api/documents/{doc_id}/versions", None),
                ("GET", f"/api/documents/{doc_id}/chunks", None),
                ("GET", f"/api/documents/{doc_id}/chunks/pushes", None),
            ]
            for label, headers in (("bob", bob), ("frank", frank)):
                for method, path, body in read_probes:
                    kwargs = {"json": body} if body is not None else {}
                    resp = client.request(method, path, headers=headers, **kwargs)
                    assert resp.status_code == 404, (
                        f"{label} expected 404 on {method} {path}, got {resp.status_code}: {resp.text}"
                    )

            # Frank (editor) must also receive 404 (NEVER 403) on mutations against unshared private doc
            frank_private_mutation_probes: list[tuple[str, str, dict | None]] = [
                ("PATCH", f"/api/documents/{doc_id}", {"visibility": "org"}),
                ("DELETE", f"/api/documents/{doc_id}", None),
                ("PUT", f"/api/documents/{doc_id}/current-analysis", {"analysisId": analysis_id}),
                ("POST", "/api/analyses", {"documentId": doc_id}),
                (
                    "POST",
                    "/api/analyses/import",
                    {"documentId": doc_id, "document": _sample_docling_payload()},
                ),
                ("DELETE", f"/api/analyses/{analysis_id}", None),
                (
                    "POST",
                    f"/api/documents/{doc_id}/analysis-edits",
                    {
                        "expectedAppliedThroughSequence": 1,
                        "commands": [
                            {"type": "replaceText", "elementId": text_el["id"], "text": "tamper"}
                        ],
                    },
                ),
                ("PUT", f"/api/analyses/{analysis_id}/page-reviews/1", None),
                ("DELETE", f"/api/analyses/{analysis_id}/page-reviews/1", None),
                ("DELETE", f"/api/analyses/{analysis_id}/ask/thread", None),
                ("POST", f"/api/documents/{doc_id}/versions/{version_id}/restore", None),
                ("PATCH", f"/api/documents/{doc_id}/chunks/chunk-private-1", {"text": "tamper"}),
                ("DELETE", f"/api/documents/{doc_id}/chunks/chunk-private-1", None),
            ]
            for method, path, body in frank_private_mutation_probes:
                kwargs = {"json": body} if body is not None else {}
                resp = client.request(method, path, headers=frank, **kwargs)
                assert resp.status_code == 404, (
                    f"frank expected 404 on private {method} {path}, got {resp.status_code}: {resp.text}"
                )

            # Cross-org admin (Charlie) gets 404 on private doc
            assert (
                client.patch(
                    f"/api/documents/{doc_id}", headers=charlie, json={"visibility": "org"}
                ).status_code
                == 404
            )
            assert client.delete(f"/api/documents/{doc_id}", headers=charlie).status_code == 404
            assert client.delete(f"/api/analyses/{analysis_id}", headers=charlie).status_code == 404

            # 6. Eve publishes private -> org
            publish_resp = client.patch(
                f"/api/documents/{doc_id}",
                headers=eve,
                json={"visibility": "org"},
            )
            assert publish_resp.status_code == 200, publish_resp.text
            assert publish_resp.json()["visibility"] == "org"
            assert publish_resp.json()["canManageAccess"] is True

            # Bob and Frank immediately see and read (200) with accurate capability flags
            frank_doc = client.get(f"/api/documents/{doc_id}", headers=frank)
            assert frank_doc.status_code == 200, frank_doc.text
            assert frank_doc.json()["visibility"] == "org"
            assert frank_doc.json()["createdByUserId"] == "usr_eve"
            assert frank_doc.json()["canEdit"] is True
            assert frank_doc.json()["canDelete"] is False
            assert frank_doc.json()["canManageAccess"] is False

            bob_doc = client.get(f"/api/documents/{doc_id}", headers=bob)
            assert bob_doc.status_code == 200, bob_doc.text
            assert bob_doc.json()["canEdit"] is False
            assert bob_doc.json()["canDelete"] is False
            assert bob_doc.json()["canManageAccess"] is False

            assert [d["id"] for d in client.get("/api/documents", headers=bob).json()] == [doc_id]
            assert [d["id"] for d in client.get("/api/documents", headers=frank).json()] == [doc_id]
            assert (
                next(
                    s
                    for s in client.get("/api/stores", headers=frank).json()
                    if s["slug"] == "default"
                )["documentCount"]
                == 1
            )

            # 7. Non-owner editor guardrails (403 Forbidden) on org document
            assert client.delete(f"/api/documents/{doc_id}", headers=frank).status_code == 403
            assert client.delete(f"/api/analyses/{analysis_id}", headers=frank).status_code == 403
            assert (
                client.patch(
                    f"/api/documents/{doc_id}", headers=frank, json={"visibility": "private"}
                ).status_code
                == 403
            )

            # Cross-org admin (Charlie) STILL gets 404 (NEVER 403) even once doc is 'org'
            assert client.delete(f"/api/documents/{doc_id}", headers=charlie).status_code == 404
            assert (
                client.patch(
                    f"/api/documents/{doc_id}", headers=charlie, json={"visibility": "private"}
                ).status_code
                == 404
            )
            assert client.delete(f"/api/analyses/{analysis_id}", headers=charlie).status_code == 404

            # Frank CAN create his own analysis on Eve's org doc and delete his own analysis;
            # Eve (document owner) can also delete an analysis Frank created on Eve's doc.
            frank_an_1 = client.post(
                "/api/analyses/import",
                headers=frank,
                json={"documentId": doc_id, "document": _sample_docling_payload("Frank 1", "Body")},
            )
            assert frank_an_1.status_code == 200, frank_an_1.text
            assert (
                client.delete(f"/api/analyses/{frank_an_1.json()['id']}", headers=frank).status_code
                == 204
            )

            frank_an_2 = client.post(
                "/api/analyses/import",
                headers=frank,
                json={"documentId": doc_id, "document": _sample_docling_payload("Frank 2", "Body")},
            )
            assert frank_an_2.status_code == 200, frank_an_2.text
            assert (
                client.delete(f"/api/analyses/{frank_an_2.json()['id']}", headers=eve).status_code
                == 204
            )

            # 8. Owner (Eve) succeeds deleting her analysis and document
            assert client.delete(f"/api/analyses/{analysis_id}", headers=eve).status_code == 204
            assert client.delete(f"/api/documents/{doc_id}", headers=eve).status_code == 204
            assert client.get(f"/api/documents/{doc_id}", headers=eve).status_code == 404

            # 9. Org admin (Alice) succeeds updating visibility and deleting a document owned by Eve
            upload_2 = client.post(
                "/api/documents/upload?visibility=org",
                headers=eve,
                files={"file": ("eve-second.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_2.status_code == 200, upload_2.text
            doc_id_2 = upload_2.json()["id"]
            an_2 = client.post(
                "/api/analyses/import",
                headers=eve,
                json={"documentId": doc_id_2, "document": _sample_docling_payload()},
            )
            assert an_2.status_code == 200, an_2.text
            analysis_id_2 = an_2.json()["id"]

            alice_patch = client.patch(
                f"/api/documents/{doc_id_2}",
                headers=alice,
                json={"visibility": "private"},
            )
            assert alice_patch.status_code == 200, alice_patch.text
            assert alice_patch.json()["visibility"] == "private"
            assert client.delete(f"/api/analyses/{analysis_id_2}", headers=alice).status_code == 204
            assert client.delete(f"/api/documents/{doc_id_2}", headers=alice).status_code == 204

    def test_sample_document_cannot_be_made_private(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            opened = client.post("/api/sample-document", headers=alice)
            assert opened.status_code == 201, opened.text
            sample_doc_id = opened.json()["documentId"]

            doc_resp = client.get(f"/api/documents/{sample_doc_id}", headers=alice)
            assert doc_resp.status_code == 200
            assert doc_resp.json()["isSample"] is True
            assert doc_resp.json()["visibility"] == "org"
            assert doc_resp.json()["canManageAccess"] is False

            refused = client.patch(
                f"/api/documents/{sample_doc_id}",
                headers=alice,
                json={"visibility": "private"},
            )
            assert refused.status_code == 400
            assert "sample document" in refused.json()["detail"].lower()

            # Keeping it 'org' succeeds (idempotent)
            kept = client.patch(
                f"/api/documents/{sample_doc_id}",
                headers=alice,
                json={"visibility": "org"},
            )
            assert kept.status_code == 200
            assert kept.json()["visibility"] == "org"

    def test_auth_mode_disabled_allows_private_uploads_visibility_patch_and_deletes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch, auth_mode="disabled")
        pdf_bytes = _minimal_pdf_bytes()
        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)

            uploaded = client.post(
                "/api/documents/upload?visibility=private",
                files={"file": ("local-private.pdf", pdf_bytes, "application/pdf")},
            )
            assert uploaded.status_code == 200, uploaded.text
            body = uploaded.json()
            doc_id = body["id"]
            assert body["visibility"] == "private"
            assert body["canEdit"] is True
            assert body["canDelete"] is True
            assert body["canManageAccess"] is True

            assert [d["id"] for d in client.get("/api/documents").json()] == [doc_id]

            patched = client.patch(f"/api/documents/{doc_id}", json={"visibility": "org"})
            assert patched.status_code == 200
            assert patched.json()["visibility"] == "org"

            imported = client.post(
                "/api/analyses/import",
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert imported.status_code == 200
            analysis_id = imported.json()["id"]

            assert client.delete(f"/api/analyses/{analysis_id}").status_code == 204
            assert client.delete(f"/api/documents/{doc_id}").status_code == 204


class TestMcpPrivateDocumentIsolation:
    """MCP tools must treat another user's private document as non-existent even when cached."""

    async def test_mcp_tools_enforce_private_visibility_with_warm_parse_cache(
        self, tmp_path: Path
    ) -> None:
        await db_module.init_db()
        docs = SqliteDocumentRepository()
        analyses = SqliteAnalysisRepository()
        states = SqliteDocumentAnalysisRepository()
        current = CurrentAnalysisResolver(state_repo=states, analysis_repo=analyses)
        parses = build_parse_loader(docs, analyses, current)
        tools = build_document_tools(
            parses,
            McpRuntimeConfig(
                max_rounds=5,
                max_read_tokens=4000,
                studio_base_url="http://localhost:3000",
                enabled=True,
            ),
        )
        tools.images._raster = FakeRasterizer()

        pdf_path = tmp_path / "eve-private.pdf"
        pdf_path.write_bytes(b"%PDF-1.4 fake pdf")
        with system_access_scope(org_id="org-alpha", user_id="usr_eve"):
            await docs.insert(
                Document(
                    id="doc-eve-priv",
                    filename="eve-secret-contract.pdf",
                    page_count=2,
                    storage_path=str(pdf_path),
                    created_by_user_id="usr_eve",
                    visibility="private",
                )
            )
            job = AnalysisJob(id="an-eve-priv", document_id="doc-eve-priv")
            await analyses.insert(job)
            job.mark_running()
            job.mark_completed(
                AnalysisOutput(
                    markdown="# Contrat",
                    html="<h1>Contrat</h1>",
                    pages_json="[]",
                    document_json=json.dumps(SECTIONED),
                )
            )
            await analyses.complete_and_select(job)

        priv_uri = anchor_uri(PREAVIS_REF, doc_id="doc-eve-priv", job_id="an-eve-priv")

        provider = FakeOidcProvider(
            issuer_url=MCP_ISSUER,
            default_audience=MCP_AUDIENCE,
            org_id_claim="org_id",
            roles_claim="roles",
        )
        eve_token = provider.sign_claims(
            provider.build_persona_claims(EVE_PERSONA, audience=MCP_AUDIENCE)
        )
        frank_token = provider.sign_claims(
            provider.build_persona_claims(FRANK_PERSONA, audience=MCP_AUDIENCE)
        )
        alice_token = provider.sign_claims(
            provider.build_persona_claims(provider.get_persona("alice"), audience=MCP_AUDIENCE)  # type: ignore[arg-type]
        )
        bob_token = provider.sign_claims(
            provider.build_persona_claims(provider.get_persona("bob"), audience=MCP_AUDIENCE)  # type: ignore[arg-type]
        )

        cfg: Settings = replace(
            real_settings,
            mcp_enabled=True,
            mcp_apps_enabled=True,
            mcp_citation_card=True,
            mcp_allowed_hosts=["testserver", "studio.visibility.test"],
            mcp_auth_mode="oidc",
            mcp_resource_url=MCP_RESOURCE,
            mcp_oidc_issuer_url=MCP_ISSUER,
            mcp_oidc_audience=MCP_AUDIENCE,
            oidc_org_id_claim="org_id",
            oidc_roles_claim="roles",
            auth_mode="disabled",
        )
        verifier = OidcJwksTokenVerifier(
            issuer_url=MCP_ISSUER,
            claim_mapper=McpClaimMapper(org_id_claim="org_id", roles_claim="roles"),
            audience=MCP_AUDIENCE,
            http_client=_idp_client(provider),
        )

        session = None

        @asynccontextmanager
        async def lifespan(_app: FastAPI):
            assert session is not None
            async with session:
                yield

        app = FastAPI(lifespan=lifespan)
        with patch("bootstrap.mcp_mount.settings", cfg):
            mounted = mount_mcp_server(
                app,
                token_verifier=verifier,
                idp_http_client=_idp_client(provider),
                active_settings=cfg,
            )
        assert mounted is not None
        session = mounted.session
        wire_state(app, document_tools=tools, mcp_serving=True)

        def call(client: TestClient, token: str, tool_name: str, args: dict[str, Any]):
            resp = client.post(
                "/mcp",
                json=_tool_call_body(tool_name, args),
                headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
            )
            return _parse_mcp_response(resp)["result"]

        with unbind_access_scope(), TestClient(app) as client:
            # 1. Owner (Eve) discovers the private doc and warms ParseLoader._cache
            eve_docs = call(client, eve_token, "find_documents", {})
            assert [d["document_id"] for d in eve_docs["structuredContent"]["documents"]] == [
                "doc-eve-priv"
            ]
            assert (
                call(client, eve_token, "get_outline", {"document_id": "doc-eve-priv"})["isError"]
                is False
            )
            assert ("org-alpha", "an-eve-priv") in tools.navigation._parses._cache

            # 2. Org admin (Alice) also discovers and reads the private doc
            alice_docs = call(client, alice_token, "find_documents", {})
            assert [d["document_id"] for d in alice_docs["structuredContent"]["documents"]] == [
                "doc-eve-priv"
            ]
            assert (
                call(
                    client,
                    alice_token,
                    "read_element",
                    {"document_id": "doc-eve-priv", "ref": PREAVIS_REF},
                )["isError"]
                is False
            )

            # 3. Same-org viewer (Bob) and non-owner editor (Frank) cannot see or hit warm cache
            for label, tok in (("bob", bob_token), ("frank", frank_token)):
                found = call(client, tok, "find_documents", {})
                assert found["isError"] is False, label
                assert found["structuredContent"]["documents"] == [], label

                outline = call(client, tok, "get_outline", {"document_id": "doc-eve-priv"})
                assert outline["isError"] is True, label
                assert "Document not found" in outline["content"][0]["text"]

                read = call(
                    client,
                    tok,
                    "read_element",
                    {"document_id": "doc-eve-priv", "ref": PREAVIS_REF},
                )
                assert read["isError"] is True, label
                assert "Document not found" in read["content"][0]["text"]

                verify = call(
                    client,
                    tok,
                    "verify_citation",
                    {"uri": priv_uri, "quote": PREAVIS_TEXT},
                )
                assert verify["structuredContent"]["valid"] is False, label
                assert "Document not found" in verify["structuredContent"]["detail"]
                assert PREAVIS_TEXT not in json.dumps(verify)

                sources = call(
                    client,
                    tok,
                    "show_sources",
                    {
                        "question": "Quel est le préavis ?",
                        "read": [{"uri": priv_uri, "why": "probe", "found": "none"}],
                        "cited": [{"uri": priv_uri, "quote": PREAVIS_TEXT}],
                    },
                )
                assert sources["isError"] is True, label
                assert "Document not found" in sources["content"][0]["text"]

                src_page = call(client, tok, "get_source_page", {"uri": priv_uri})
                assert src_page["isError"] is True, label
                assert "Document not found" in src_page["content"][0]["text"]

                show_cit = call(client, tok, "show_citation", {"uri": priv_uri})
                assert show_cit["isError"] is True, label
                assert "Document not found" in show_cit["content"][0]["text"]

                cit_img = call(client, tok, "get_citation_image", {"uri": priv_uri})
                assert cit_img["isError"] is True, label
                assert "Document not found" in cit_img["content"][0]["text"]

            # 4. After Eve publishes to 'org', Bob and Frank immediately discover and read it
            with bind_access_scope(
                AccessScope(
                    org_id="org-alpha",
                    user_id="usr_eve",
                    subject_key="usr_eve",
                    roles=frozenset({"editor"}),
                    permissions=EDITOR_PERMISSIONS,
                    auth_mode="oidc",
                )
            ):
                updated = await docs.update_visibility("doc-eve-priv", "org")
                assert updated is not None and updated.visibility == "org"

            for label, tok in (("bob", bob_token), ("frank", frank_token)):
                found = call(client, tok, "find_documents", {})
                assert [d["document_id"] for d in found["structuredContent"]["documents"]] == [
                    "doc-eve-priv"
                ], label
                outline = call(client, tok, "get_outline", {"document_id": "doc-eve-priv"})
                assert outline["isError"] is False, label
                verify = call(
                    client,
                    tok,
                    "verify_citation",
                    {"uri": priv_uri, "quote": PREAVIS_TEXT},
                )
                assert verify["structuredContent"]["valid"] is True, label
