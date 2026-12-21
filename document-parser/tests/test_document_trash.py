"""End-to-end tests for Document Soft-Delete Trash & Restore (Gap 3).

Covers:
1. Soft-delete (`DELETE /api/documents/{doc_id}`, default `permanent=false`) hides
   the document from Library, overview, direct GET, preview, export, analyses,
   ask, versions, chunks, store counts, and `/mcp` (`404` / Document not found,
   even with warm `ParseLoader._cache`), while preserving files and DB rows.
2. `GET /api/documents/trash` returns only caller-visible trashed documents:
   owner sees their own trashed docs, same-org admin sees all org trashed docs,
   non-owner editor and viewer see `[]`, cross-org admin sees `[]`, and API keys
   see `[]`.
3. `POST /api/documents/{doc_id}/restore` restores `deleted_at = NULL`,
   `deleted_by_user_id = NULL`, brings the document and its analyses/MCP back
   cleanly, and returns `404` on active, non-owner, or cross-org docs.
4. `DELETE /api/documents/{doc_id}?permanent=true` hard-deletes both active and
   trashed documents, removing DB rows, analysis artifacts on disk, and the
   uploaded PDF file from disk.
5. Ownership guardrails: non-owner editor gets `403` on active org docs for both
   soft-delete and permanent delete, and `404` once trashed or on private docs;
   viewer gets `403` on restore and delete; cross-org admin always gets `404`.
6. `AUTH_MODE=disabled` full Trash & Restore lifecycle works without auth headers.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
from contextlib import asynccontextmanager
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
    VIEWER_PERMISSIONS,
    AccessScope,
    Action,
    Permission,
    Resource,
)
from domain.mcp_config import McpRuntimeConfig
from domain.models import AnalysisJob, AnalysisOutput, Document, DocumentStoreLink
from domain.value_objects import ConversionResult, DocumentStoreLinkState, PageDetail
from infra.auth import DEV_PERSONA_GRANT_TYPE, DevPersona, FakeOidcProvider, OidcJwksTokenVerifier
from infra.auth.mcp_resource import McpClaimMapper
from infra.settings import Settings
from infra.settings import settings as real_settings
from persistence.access_sql import document_trash_access_sql
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.document_store_link_repo import SqliteDocumentStoreLinkRepository
from services.ask_service import AskService
from services.current_analysis import CurrentAnalysisResolver
from tests.app_state import wire_state
from tests.navigation_fixtures import SECTIONED, FakeRasterizer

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

MCP_ISSUER = "https://idp.trash.test"
MCP_RESOURCE = "https://studio.trash.test/mcp"
MCP_AUDIENCE = "docling-mcp"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "trash.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


def _minimal_pdf_bytes() -> bytes:
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(612, 792).close()
    buf = io.BytesIO()
    pdf.save(buf)
    pdf.close()
    return buf.getvalue()


def _sample_docling_payload(title: str = "Quarterly Memo", body: str = "Board forecast") -> dict:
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
        db_path=str(tmp_path / "trash.db"),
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
        content_markdown="# Converted\n\nBody.",
        content_html="<h1>Converted</h1><p>Body.</p>",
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


class TestTrashAccessSql:
    """Unit checks for `document_trash_access_sql`."""

    def test_trash_predicate_matrix(self) -> None:
        disabled = AccessScope.system_default(org_id="default", user_id="system")
        assert document_trash_access_sql("d", disabled) == (
            "(d.deleted_at IS NOT NULL AND d.org_id = ?)",
            ("default",),
        )

        admin = AccessScope(
            org_id="org-alpha",
            user_id="usr_alice",
            subject_key="usr_alice",
            roles=frozenset({"admin"}),
            permissions=EDITOR_PERMISSIONS | {Permission(Resource.ORG, Action.MANAGE)},
            auth_mode="fake-oidc",
        )
        assert document_trash_access_sql("d", admin) == (
            "(d.deleted_at IS NOT NULL AND d.org_id = ?)",
            ("org-alpha",),
        )

        editor = AccessScope(
            org_id="org-alpha",
            user_id="usr_eve",
            subject_key="usr_eve",
            roles=frozenset({"editor"}),
            permissions=EDITOR_PERMISSIONS,
            auth_mode="fake-oidc",
        )
        assert document_trash_access_sql("d", editor) == (
            "(d.deleted_at IS NOT NULL AND d.org_id = ? AND d.created_by_user_id = ?)",
            ("org-alpha", "usr_eve"),
        )

        api_key_scope = AccessScope(
            org_id="org-alpha",
            user_id="apikey:k1",
            subject_key="apikey:k1",
            permissions=VIEWER_PERMISSIONS,
            auth_mode="fake-oidc",
            api_key_id="k1",
        )
        assert document_trash_access_sql("d", api_key_scope) == ("1 = 0", ())


class TestDocumentTrashAndRestoreApi:
    """Full-stack REST tests for soft-delete, Trash listing, Restore, and Permanent Delete."""

    def test_soft_delete_hides_doc_trash_scoping_restore_and_permanent_delete(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        assert provider is not None
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)
            alice = _persona_headers(client, "alice")  # org-alpha admin
            bob = _persona_headers(client, "bob")  # org-alpha viewer
            charlie = _persona_headers(client, "charlie")  # org-beta admin
            eve = _mint_headers(provider, EVE_PERSONA)  # org-alpha editor (owner)
            frank = _mint_headers(provider, FRANK_PERSONA)  # org-alpha editor (non-owner)

            # Eve uploads an org-visible document and imports an analysis + store link.
            upload_resp = client.post(
                "/api/documents/upload?visibility=org",
                headers=eve,
                files={"file": ("quarterly.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_resp.status_code == 200, upload_resp.text
            doc_id = upload_resp.json()["id"]
            assert upload_resp.json()["deletedAt"] is None
            assert upload_resp.json()["deletedByUserId"] is None

            import_resp = client.post(
                "/api/analyses/import",
                headers=eve,
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert import_resp.status_code == 200, import_resp.text
            analysis_id = import_resp.json()["id"]

            async def _seed_store_link() -> None:
                with system_access_scope(org_id="org-alpha", user_id="usr_eve"):
                    await SqliteDocumentStoreLinkRepository().upsert(
                        DocumentStoreLink(
                            id="link-trash-1",
                            document_id=doc_id,
                            store_id="default",
                            state=DocumentStoreLinkState.INGESTED,
                            chunkset_hash="hash-1",
                            last_push_at=datetime.now(UTC),
                        )
                    )

            asyncio.run(_seed_store_link())

            # Uploaded PDF and analysis artifacts exist on disk.
            upload_files = list((tmp_path / "uploads" / "org-alpha").iterdir())
            assert len(upload_files) == 1
            artifact_dir = tmp_path / "artifacts" / "org-alpha" / analysis_id
            assert artifact_dir.is_dir()

            # Non-owner editor (Frank) gets 403 on active org doc (both soft and permanent delete).
            assert client.delete(f"/api/documents/{doc_id}", headers=frank).status_code == 403
            assert (
                client.delete(f"/api/documents/{doc_id}?permanent=true", headers=frank).status_code
                == 403
            )
            # Viewer (Bob) gets 403 on delete and restore, 200 [] on trash.
            assert client.delete(f"/api/documents/{doc_id}", headers=bob).status_code == 403
            assert client.post(f"/api/documents/{doc_id}/restore", headers=bob).status_code == 403
            assert client.get("/api/documents/trash", headers=bob).json() == []
            # Cross-org admin (Charlie) gets 404 on active doc.
            assert client.delete(f"/api/documents/{doc_id}", headers=charlie).status_code == 404
            assert (
                client.delete(
                    f"/api/documents/{doc_id}?permanent=true", headers=charlie
                ).status_code
                == 404
            )
            # Restoring an active (non-trashed) document returns 404 even for owner.
            assert client.post(f"/api/documents/{doc_id}/restore", headers=eve).status_code == 404

            # 1. Eve soft-deletes the document (default permanent=false).
            del_resp = client.delete(f"/api/documents/{doc_id}", headers=eve)
            assert del_resp.status_code == 204

            # Soft-deleting again returns 404 (no longer active).
            assert client.delete(f"/api/documents/{doc_id}", headers=eve).status_code == 404

            # Files and analysis artifacts are still preserved on disk!
            assert len(list((tmp_path / "uploads" / "org-alpha").iterdir())) == 1
            assert artifact_dir.is_dir()

            # 2. Document immediately disappears from Library, Overview, Analyses, Ask, Stores, etc.
            for label, headers in (("eve", eve), ("alice", alice), ("frank", frank), ("bob", bob)):
                assert client.get("/api/documents", headers=headers).json() == [], label
                assert (
                    client.get("/api/documents/analysis-overview", headers=headers).json() == []
                ), label
                assert client.get("/api/analyses", headers=headers).json() == [], label
                assert client.get("/api/analyses/summaries", headers=headers).json() == [], label
                assert client.get(f"/api/documents/{doc_id}", headers=headers).status_code == 404, (
                    label
                )
                assert (
                    client.get(f"/api/analyses/{analysis_id}", headers=headers).status_code == 404
                ), label
                assert (
                    client.get(
                        f"/api/documents/{doc_id}/preview?page=1", headers=headers
                    ).status_code
                    == 404
                ), label
                assert (
                    client.get(
                        f"/api/documents/{doc_id}/export?format=pdf", headers=headers
                    ).status_code
                    == 404
                ), label
                assert (
                    client.post(
                        f"/api/analyses/{analysis_id}/ask",
                        headers=headers,
                        json={"question": "Still visible?"},
                    ).status_code
                    == 404
                ), label
                assert (
                    client.get(f"/api/documents/{doc_id}/versions", headers=headers).status_code
                    == 404
                ), label
                stores = client.get("/api/stores", headers=headers).json()
                assert next(s for s in stores if s["slug"] == "default")["documentCount"] == 0, (
                    label
                )

            # 3. Trash visibility: owner (Eve) and org admin (Alice) see it;
            # non-owner editor (Frank), viewer (Bob), and cross-org admin (Charlie) see [].
            eve_trash = client.get("/api/documents/trash", headers=eve)
            assert eve_trash.status_code == 200, eve_trash.text
            assert len(eve_trash.json()) == 1
            trashed_item = eve_trash.json()[0]
            assert trashed_item["id"] == doc_id
            assert trashed_item["filename"] == "quarterly.pdf"
            assert trashed_item["deletedAt"] is not None
            assert trashed_item["deletedByUserId"] == "usr_eve"

            alice_trash = client.get("/api/documents/trash", headers=alice)
            assert alice_trash.status_code == 200
            assert [d["id"] for d in alice_trash.json()] == [doc_id]

            assert client.get("/api/documents/trash", headers=frank).json() == []
            assert client.get("/api/documents/trash", headers=bob).json() == []
            assert client.get("/api/documents/trash", headers=charlie).json() == []

            # Non-owner editor (Frank) and cross-org admin (Charlie) get 404 on trashed doc
            # restore and permanent delete.
            for label, headers in (("frank", frank), ("charlie", charlie)):
                assert (
                    client.post(f"/api/documents/{doc_id}/restore", headers=headers).status_code
                    == 404
                ), label
                assert (
                    client.delete(
                        f"/api/documents/{doc_id}?permanent=true", headers=headers
                    ).status_code
                    == 404
                ), label

            # M2M API key also sees [] in Trash and cannot restore/delete.
            token_resp = client.post(
                "/api/auth/tokens",
                headers=alice,
                json={"name": "bot", "permissions": ["document:read", "document:delete"]},
            )
            assert token_resp.status_code == 201, token_resp.text
            api_key_headers = {"Authorization": f"Bearer {token_resp.json()['token']}"}
            assert client.get("/api/documents/trash", headers=api_key_headers).json() == []
            assert (
                client.post(f"/api/documents/{doc_id}/restore", headers=api_key_headers).status_code
                == 404
            )

            # 4. Eve restores the document -> immediately active again with analyses intact!
            restore_resp = client.post(f"/api/documents/{doc_id}/restore", headers=eve)
            assert restore_resp.status_code == 200, restore_resp.text
            restored = restore_resp.json()
            assert restored["id"] == doc_id
            assert restored["deletedAt"] is None
            assert restored["deletedByUserId"] is None

            assert client.get("/api/documents/trash", headers=eve).json() == []
            assert [d["id"] for d in client.get("/api/documents", headers=eve).json()] == [doc_id]
            assert client.get(f"/api/documents/{doc_id}", headers=frank).status_code == 200
            assert client.get(f"/api/analyses/{analysis_id}", headers=eve).status_code == 200
            assert (
                next(
                    s
                    for s in client.get("/api/stores", headers=eve).json()
                    if s["slug"] == "default"
                )["documentCount"]
                == 1
            )

            # 5. Same-org admin (Alice) soft-deletes Eve's doc, then permanently deletes it from Trash.
            assert client.delete(f"/api/documents/{doc_id}", headers=alice).status_code == 204
            alice_trash_2 = client.get("/api/documents/trash", headers=alice).json()
            assert [d["id"] for d in alice_trash_2] == [doc_id]
            assert alice_trash_2[0]["deletedByUserId"] == "usr_alice"

            perm_resp = client.delete(f"/api/documents/{doc_id}?permanent=true", headers=alice)
            assert perm_resp.status_code == 204

            # Permanently gone: absent from active list, absent from trash, files & artifacts purged!
            assert client.get("/api/documents", headers=alice).json() == []
            assert client.get("/api/documents/trash", headers=alice).json() == []
            assert client.get(f"/api/documents/{doc_id}", headers=alice).status_code == 404
            assert client.post(f"/api/documents/{doc_id}/restore", headers=alice).status_code == 404
            assert list((tmp_path / "uploads" / "org-alpha").iterdir()) == []
            assert not artifact_dir.exists()

    def test_permanent_delete_on_active_document_skips_trash(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch, auth_mode="fake-oidc")
        assert provider is not None
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)
            eve = _mint_headers(provider, EVE_PERSONA)

            upload = client.post(
                "/api/documents/upload",
                headers=eve,
                files={"file": ("direct-hard-delete.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload.status_code == 200
            doc_id = upload.json()["id"]
            assert len(list((tmp_path / "uploads" / "org-alpha").iterdir())) == 1

            resp = client.delete(f"/api/documents/{doc_id}?permanent=true", headers=eve)
            assert resp.status_code == 204
            assert client.get("/api/documents", headers=eve).json() == []
            assert client.get("/api/documents/trash", headers=eve).json() == []
            assert list((tmp_path / "uploads" / "org-alpha").iterdir()) == []

    def test_auth_mode_disabled_trash_restore_and_permanent_delete(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch, auth_mode="disabled")
        pdf_bytes = _minimal_pdf_bytes()

        with TestClient(app, base_url="http://localhost") as client:
            _wire_fast_test_doubles(app)

            upload = client.post(
                "/api/documents/upload",
                files={"file": ("local.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload.status_code == 200
            doc_id = upload.json()["id"]

            assert client.delete(f"/api/documents/{doc_id}").status_code == 204
            assert client.get("/api/documents").json() == []
            assert [d["id"] for d in client.get("/api/documents/trash").json()] == [doc_id]

            restored = client.post(f"/api/documents/{doc_id}/restore")
            assert restored.status_code == 200
            assert restored.json()["deletedAt"] is None
            assert [d["id"] for d in client.get("/api/documents").json()] == [doc_id]

            assert client.delete(f"/api/documents/{doc_id}").status_code == 204
            assert client.delete(f"/api/documents/{doc_id}?permanent=true").status_code == 204
            assert client.get("/api/documents/trash").json() == []
            assert list((tmp_path / "uploads" / "default").iterdir()) == []


class TestMcpSoftDeleteIsolation:
    """Soft-deleted documents disappear immediately from `/mcp` (even with warm ParseLoader cache)."""

    async def test_soft_deleted_document_hidden_from_mcp_and_restored_cleanly(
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

        pdf_path = tmp_path / "mcp-memo.pdf"
        pdf_path.write_bytes(b"%PDF-1.4 fake pdf")
        eve_scope = AccessScope(
            org_id="org-alpha",
            user_id="usr_eve",
            subject_key="usr_eve",
            roles=frozenset({"editor"}),
            permissions=ALL_PERMISSIONS,
            auth_mode="oidc",
        )
        with bind_access_scope(eve_scope):
            await docs.insert(
                Document(
                    id="doc-mcp-trash",
                    filename="mcp-memo.pdf",
                    page_count=2,
                    storage_path=str(pdf_path),
                    org_id="org-alpha",
                    created_by_user_id="usr_eve",
                    visibility="org",
                )
            )
            job = AnalysisJob(
                id="ana-mcp-trash",
                document_id="doc-mcp-trash",
                org_id="org-alpha",
                created_by_user_id="usr_eve",
            )
            await analyses.insert(job)
            job.mark_running()
            job.mark_completed(
                AnalysisOutput(
                    markdown="# Memo",
                    html="<h1>Memo</h1>",
                    pages_json="[]",
                    document_json=json.dumps(SECTIONED),
                )
            )
            await analyses.complete_and_select(job)

        provider = FakeOidcProvider(
            issuer_url=MCP_ISSUER,
            default_audience=MCP_AUDIENCE,
            org_id_claim="org_id",
            roles_claim="roles",
        )
        eve_token = provider.sign_claims(
            provider.build_persona_claims(EVE_PERSONA, audience=MCP_AUDIENCE)
        )

        cfg = dataclasses.replace(
            real_settings,
            mcp_enabled=True,
            mcp_apps_enabled=True,
            mcp_citation_card=True,
            mcp_allowed_hosts=["testserver", "studio.trash.test"],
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

        def call(client: TestClient, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
            resp = client.post(
                "/mcp",
                json=_tool_call_body(tool_name, args),
                headers={**MCP_HEADERS, "Authorization": f"Bearer {eve_token}"},
            )
            return _parse_mcp_response(resp)["result"]

        with unbind_access_scope(), TestClient(app) as client:
            # 1. Warm ParseLoader._cache while active.
            active_list = call(client, "find_documents", {})
            assert [d["document_id"] for d in active_list["structuredContent"]["documents"]] == [
                "doc-mcp-trash"
            ]
            active_outline = call(client, "get_outline", {"document_id": "doc-mcp-trash"})
            assert active_outline["isError"] is False
            assert ("org-alpha", "ana-mcp-trash") in tools.navigation._parses._cache

            # 2. Soft-delete the document -> immediately disappears from /mcp despite warm cache!
            with bind_access_scope(eve_scope):
                assert await docs.soft_delete(
                    "doc-mcp-trash",
                    deleted_at=datetime.now(UTC),
                    deleted_by_user_id="usr_eve",
                )

            trashed_list = call(client, "find_documents", {})
            assert trashed_list["structuredContent"]["documents"] == []

            trashed_outline = call(client, "get_outline", {"document_id": "doc-mcp-trash"})
            assert trashed_outline["isError"] is True
            assert "Document not found" in json.dumps(trashed_outline)

            # 3. Restore the document -> immediately readable via /mcp again!
            with bind_access_scope(eve_scope):
                restored = await docs.restore("doc-mcp-trash")
                assert restored is not None

            restored_list = call(client, "find_documents", {})
            assert [d["document_id"] for d in restored_list["structuredContent"]["documents"]] == [
                "doc-mcp-trash"
            ]
            restored_outline = call(client, "get_outline", {"document_id": "doc-mcp-trash"})
            assert restored_outline["isError"] is False
