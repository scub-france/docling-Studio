"""End-to-end tests for ADR-003 Phase B: team workspaces, document shares,
`org_members` auto-directory, `ResourceAccessResolver`, workspace-scoped M2M API keys,
`/mcp`, and `mcp_stdio.py`.
"""

from __future__ import annotations

import io
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, patch

import httpx
import pypdfium2 as pdfium
import pytest
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem, Size
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

import bootstrap.factories as factories_module
import main as main_module
import mcp_stdio
import persistence.database as db_module
from bootstrap.factories import build_document_tools, build_parse_loader
from bootstrap.mcp_mount import mount_mcp_server
from domain.access_context import bind_access_scope, system_access_scope, unbind_access_scope
from domain.mcp_config import McpRuntimeConfig
from domain.models import AnalysisJob, AnalysisOutput, Document, Workspace
from domain.value_objects import ConversionResult, PageDetail
from infra.auth import (
    DEV_PERSONA_GRANT_TYPE,
    ApiKeyAuthenticator,
    DevPersona,
    FakeOidcProvider,
    OidcJwksTokenVerifier,
)
from infra.auth.mcp_resource import McpClaimMapper
from infra.settings import Settings
from infra.settings import settings as real_settings
from mcp_adapter.server import McpSurface, build_mcp_server
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.api_key_repo import SqliteApiKeyRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from persistence.workspace_repo import SqliteWorkspaceRepository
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
DAVE_PERSONA = DevPersona(
    id="dave",
    user_id="usr_dave",
    email="Dave@Alpha.Example",
    display_name="Dave Newcomer",
    org_id="org-alpha",
    org_name="Alpha Corp",
    roles=("viewer",),
)

MCP_ISSUER = "https://idp.collab.test"
MCP_RESOURCE = "https://studio.collab.test/mcp"
MCP_AUDIENCE = "docling-mcp"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "collab.db"))
    monkeypatch.setattr(db_module, "ARTIFACT_DIR", None)
    yield


def _minimal_pdf() -> bytes:
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(612, 792).close()
    buf = io.BytesIO()
    pdf.save(buf)
    pdf.close()
    return buf.getvalue()


def _sample_docling_payload(title: str = "Spec", body: str = "Shared body text") -> dict:
    doc = DoclingDocument(name="spec")
    doc.add_page(page_no=1, size=Size(width=612, height=792))
    doc.add_heading(
        text=title,
        level=1,
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=50, t=50, r=550, b=80),
            charspan=(0, len(title)),
        ),
    )
    doc.add_text(
        label=DocItemLabel.TEXT,
        text=body,
        prov=ProvenanceItem(
            page_no=1,
            bbox=BoundingBox(l=50, t=100, r=550, b=140),
            charspan=(0, len(body)),
        ),
    )
    return doc.export_to_dict()


def _build_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[FastAPI, FakeOidcProvider]:
    cfg = Settings(
        conversion_engine="remote",
        mcp_enabled=False,
        api_allowed_hosts=["localhost"],
        auth_mode="fake-oidc",
        rate_limit_rpm=0,
        db_path=str(tmp_path / "collab.db"),
        upload_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(factories_module, "settings", cfg)
    provider = FakeOidcProvider(
        default_audience=cfg.oidc_audience or cfg.oidc_client_id,
        org_id_claim="org_id",
        roles_claim="roles",
    )
    monkeypatch.setattr(main_module, "build_fake_oidc_provider", lambda _s=None: provider)
    return main_module.create_app(cfg), provider


def _stub_converter(app: FastAPI) -> None:
    svc = app.state.container.analysis_service
    assert svc is not None
    converter = AsyncMock()
    converter.convert.return_value = ConversionResult(
        page_count=1,
        content_markdown="# Parsed\n\nBody.",
        content_html="<h1>Parsed</h1><p>Body.</p>",
        pages=[PageDetail(page_number=1, width=612.0, height=792.0)],
        document_json=DoclingDocument(name="parsed").model_dump_json(),
    )
    svc._converter = converter


def _wait_analysis_settled(client: TestClient, analysis_id: str, headers: dict[str, str]) -> None:
    import time

    for _ in range(50):
        resp = client.get(f"/api/analyses/{analysis_id}", headers=headers)
        if resp.status_code == 200 and resp.json()["status"] in ("COMPLETED", "FAILED"):
            return
        time.sleep(0.02)


def _persona_headers(client: TestClient, persona: str, **extra: str) -> dict[str, str]:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}", **extra}


def _mint_headers(provider: FakeOidcProvider, persona: DevPersona, **extra: str) -> dict[str, str]:
    token = provider.sign_claims(provider.build_persona_claims(persona))
    return {"Authorization": f"Bearer {token}", **extra}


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


def _parse_mcp_response(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    if "application/json" in response.headers.get("content-type", ""):
        return response.json()
    for line in response.text.splitlines():
        if line.startswith("data:"):
            data = line[len("data:") :].strip()
            if data:
                return json.loads(data)
    raise AssertionError(f"No JSON-RPC payload in MCP response: {response.text!r}")


def _mount_mcp_app(*, provider: FakeOidcProvider) -> FastAPI:
    docs = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    states = SqliteDocumentAnalysisRepository()
    current = CurrentAnalysisResolver(state_repo=states, analysis_repo=analyses)
    tools = build_document_tools(
        build_parse_loader(docs, analyses, current),
        McpRuntimeConfig(
            max_rounds=5,
            max_read_tokens=4000,
            studio_base_url="http://localhost:3000",
            enabled=True,
        ),
    )
    tools.images._raster = FakeRasterizer()
    cfg = replace(
        real_settings,
        mcp_enabled=True,
        mcp_apps_enabled=False,
        mcp_citation_card=False,
        mcp_allowed_hosts=["testserver", "studio.collab.test"],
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
            api_key_authenticator=ApiKeyAuthenticator(SqliteApiKeyRepository()),
        )
    assert mounted is not None
    session = mounted.session
    wire_state(app, document_tools=tools, mcp_serving=True)
    return app


def _mcp_find_docs(client: TestClient, headers: dict[str, str]) -> list[str]:
    resp = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "find_documents", "arguments": {}},
        },
        headers={**MCP_HEADERS, **headers},
    )
    result = _parse_mcp_response(resp)["result"]
    assert result["isError"] is False, result
    return [d["document_id"] for d in result["structuredContent"]["documents"]]


class TestOrgMemberAutoDirectory:
    def test_org_members_auto_populated_and_isolated_per_org(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            charlie = _persona_headers(client, "charlie")  # org-beta
            eve = _mint_headers(provider, EVE_PERSONA)

            # Each user hits an authenticated endpoint so `org_members` records them.
            assert client.get("/api/auth/me", headers=alice).status_code == 200
            assert client.get("/api/auth/me", headers=bob).status_code == 200
            assert client.get("/api/auth/me", headers=charlie).status_code == 200
            assert client.get("/api/auth/me", headers=eve).status_code == 200

            alpha_members = client.get("/api/org/members", headers=bob).json()
            assert {m["email"] for m in alpha_members} == {
                "alice@alpha.example",
                "bob@alpha.example",
                "eve@alpha.example",
            }
            assert "charlie@beta.example" not in {m["email"] for m in alpha_members}

            filtered = client.get("/api/org/members?q=eve", headers=alice).json()
            assert [m["userId"] for m in filtered] == ["usr_eve"]

            beta_members = client.get("/api/org/members", headers=charlie).json()
            assert [m["email"] for m in beta_members] == ["charlie@beta.example"]


class TestWorkspacesAndSampleInvariants:
    def test_restricted_vs_org_workspaces_across_rest_and_mcp(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        pdf = _minimal_pdf()
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")
            frank = _mint_headers(provider, FRANK_PERSONA)

            # Create an 'org' workspace and a 'restricted' workspace.
            ws_org_resp = client.post(
                "/api/workspaces",
                headers=alice,
                json={"name": "Legal Ops", "visibility": "org"},
            )
            assert ws_org_resp.status_code == 201, ws_org_resp.text
            ws_org_id = ws_org_resp.json()["id"]

            ws_rest_resp = client.post(
                "/api/workspaces",
                headers=alice,
                json={"name": "Boardroom", "visibility": "restricted"},
            )
            assert ws_rest_resp.status_code == 201, ws_rest_resp.text
            ws_rest_id = ws_rest_resp.json()["id"]

            # Upload one doc into each workspace and one unassigned doc.
            doc_org = client.post(
                f"/api/documents/upload?workspaceId={ws_org_id}",
                headers=alice,
                files={"file": ("org-ws.pdf", pdf, "application/pdf")},
            ).json()["id"]
            doc_rest = client.post(
                f"/api/documents/upload?workspaceId={ws_rest_id}",
                headers=alice,
                files={"file": ("restricted-ws.pdf", pdf, "application/pdf")},
            ).json()["id"]
            doc_unassigned = client.post(
                "/api/documents/upload",
                headers=alice,
                files={"file": ("unassigned.pdf", pdf, "application/pdf")},
            ).json()["id"]

            # Import analyses so `/mcp` `find_documents` can see them.
            for doc_id in (doc_org, doc_rest, doc_unassigned):
                r = client.post(
                    "/api/analyses/import",
                    headers=alice,
                    json={"documentId": doc_id, "document": _sample_docling_payload()},
                )
                assert r.status_code == 200, r.text

            # Non-member viewer (Bob) and editor (Frank) see ONLY ws_org, get 404 on restricted workspace & its doc.
            for headers in (bob, frank):
                ws_list = client.get("/api/workspaces", headers=headers).json()
                assert [w["id"] for w in ws_list] == [ws_org_id]
                assert (
                    client.get(f"/api/workspaces/{ws_rest_id}", headers=headers).status_code == 404
                )
                assert client.get(f"/api/documents/{doc_rest}", headers=headers).status_code == 404
                assert client.get(f"/api/documents/{doc_org}", headers=headers).status_code == 200

                # Workspace query filters (`workspaceId` and `__unassigned__`)
                assert [
                    d["id"]
                    for d in client.get(
                        f"/api/documents?workspaceId={ws_org_id}", headers=headers
                    ).json()
                ] == [doc_org]
                assert [
                    d["id"]
                    for d in client.get(
                        "/api/documents?workspaceId=__unassigned__", headers=headers
                    ).json()
                ] == [doc_unassigned]
                assert (
                    client.get(f"/api/documents?workspaceId={ws_rest_id}", headers=headers).json()
                    == []
                )

            # Check `/mcp` excludes restricted workspace doc for non-member Frank.
            mcp_provider = FakeOidcProvider(
                issuer_url=MCP_ISSUER,
                default_audience=MCP_AUDIENCE,
                org_id_claim="org_id",
                roles_claim="roles",
            )
            frank_mcp = {
                "Authorization": f"Bearer {mcp_provider.sign_claims(mcp_provider.build_persona_claims(FRANK_PERSONA, audience=MCP_AUDIENCE))}"
            }
            mcp_app = _mount_mcp_app(provider=mcp_provider)
            with unbind_access_scope(), TestClient(mcp_app) as mcp_client:
                visible_before = _mcp_find_docs(mcp_client, frank_mcp)
                assert doc_rest not in visible_before
                assert {doc_org, doc_unassigned} == set(visible_before)

            # Add Frank as 'editor' and Bob as 'viewer' in the restricted workspace.
            add_frank = client.post(
                f"/api/workspaces/{ws_rest_id}/members",
                headers=alice,
                json={"userId": "usr_frank", "role": "editor"},
            )
            assert add_frank.status_code == 201, add_frank.text
            add_bob = client.post(
                f"/api/workspaces/{ws_rest_id}/members",
                headers=alice,
                json={"userId": "usr_bob", "role": "viewer"},
            )
            assert add_bob.status_code == 201, add_bob.text

            # Now both Frank and Bob see ws_rest and doc_rest (with Frank canEdit=True, Bob canEdit=False).
            assert client.get(f"/api/workspaces/{ws_rest_id}", headers=frank).status_code == 200
            frank_doc = client.get(f"/api/documents/{doc_rest}", headers=frank).json()
            assert frank_doc["canEdit"] is True
            assert frank_doc["canDelete"] is False

            bob_doc = client.get(f"/api/documents/{doc_rest}", headers=bob).json()
            assert bob_doc["canEdit"] is False
            assert bob_doc["canDelete"] is False

            mcp_app_after = _mount_mcp_app(provider=mcp_provider)
            with unbind_access_scope(), TestClient(mcp_app_after) as mcp_client:
                visible_after = _mcp_find_docs(mcp_client, frank_mcp)
                assert doc_rest in visible_after

            # Sample document invariants: cannot assign to restricted workspace or create shares,
            # and flipping an org workspace with sample to restricted detaches the sample.
            sample_open = client.post("/api/sample-document", headers=alice)
            assert sample_open.status_code == 201, sample_open.text
            sample_id = sample_open.json()["documentId"]

            assert (
                client.patch(
                    f"/api/documents/{sample_id}",
                    headers=alice,
                    json={"workspaceId": ws_rest_id},
                ).status_code
                == 400
            )
            assert (
                client.post(
                    f"/api/documents/{sample_id}/shares",
                    headers=alice,
                    json={"email": "bob@alpha.example", "role": "viewer"},
                ).status_code
                == 400
            )
            # Assign sample to org workspace -> succeeds; flip org workspace to restricted -> detaches sample.
            moved = client.patch(
                f"/api/documents/{sample_id}",
                headers=alice,
                json={"workspaceId": ws_org_id},
            )
            assert moved.status_code == 200 and moved.json()["workspaceId"] == ws_org_id
            flipped = client.patch(
                f"/api/workspaces/{ws_org_id}",
                headers=alice,
                json={"visibility": "restricted"},
            )
            assert flipped.status_code == 200
            sample_after = client.get(f"/api/documents/{sample_id}", headers=alice).json()
            assert sample_after["workspaceId"] is None


class TestDocumentSharesAndResourceAccessResolver:
    def test_pre_login_email_invite_activates_case_insensitively(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        pdf = _minimal_pdf()
        with TestClient(app, base_url="http://localhost") as client:
            _stub_converter(app)
            alice = _persona_headers(client, "alice")

            # Alice uploads a private doc and shares it with dave@alpha.example BEFORE Dave ever logs in.
            doc_id = client.post(
                "/api/documents/upload?visibility=private",
                headers=alice,
                files={"file": ("secret-plan.pdf", pdf, "application/pdf")},
            ).json()["id"]
            an_resp = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_id, "document": _sample_docling_payload()},
            )
            assert an_resp.status_code == 200, an_resp.text
            analysis_id = an_resp.json()["id"]

            share_resp = client.post(
                f"/api/documents/{doc_id}/shares",
                headers=alice,
                json={"email": "dave@alpha.example", "role": "editor"},
            )
            assert share_resp.status_code == 201, share_resp.text
            assert share_resp.json()["email"] == "dave@alpha.example"
            assert share_resp.json()["role"] == "editor"

            # Dave logs in for the first time with mixed-case email "Dave@Alpha.Example" (org viewer role).
            dave = _mint_headers(provider, DAVE_PERSONA)
            dave_list = client.get("/api/documents", headers=dave).json()
            assert [d["id"] for d in dave_list] == [doc_id]
            assert dave_list[0]["canEdit"] is True
            assert dave_list[0]["canDelete"] is False
            assert dave_list[0]["canManageAccess"] is False

            # Dave edits the analysis, verifies page 1, and triggers a new analysis (200).
            editor_data = client.get(
                f"/api/documents/{doc_id}/analysis-editor", headers=dave
            ).json()
            text_el = next(el for el in editor_data["model"]["elements"] if el["type"] == "text")
            edit_resp = client.post(
                f"/api/documents/{doc_id}/analysis-edits",
                headers=dave,
                json={
                    "expectedAppliedThroughSequence": 0,
                    "commands": [
                        {
                            "type": "replaceText",
                            "elementId": text_el["id"],
                            "text": "Dave updated shared private doc",
                        }
                    ],
                },
            )
            assert edit_resp.status_code == 200, edit_resp.text
            assert (
                client.put(f"/api/analyses/{analysis_id}/page-reviews/1", headers=dave).status_code
                == 200
            )
            run_resp = client.post("/api/analyses", headers=dave, json={"documentId": doc_id})
            assert run_resp.status_code == 200, run_resp.text
            _wait_analysis_settled(client, run_resp.json()["id"], dave)

            # Share listing now hydrates Dave's displayName and backfills userId (no longer PENDING).
            shares = client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()
            assert shares[0]["displayName"] == "Dave Newcomer"
            assert shares[0]["userId"] == "usr_dave"

    def test_viewer_grant_upgrade_and_editor_readonly_cap(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        pdf = _minimal_pdf()
        with TestClient(app, base_url="http://localhost") as client:
            _stub_converter(app)
            alice = _persona_headers(client, "alice")
            bob = _persona_headers(client, "bob")  # org viewer
            eve = _mint_headers(provider, EVE_PERSONA)  # org editor
            frank = _mint_headers(provider, FRANK_PERSONA)  # org editor

            # 1. Grant upgrade: Alice creates two org docs; invites Bob (viewer) as 'editor' on doc_shared ONLY.
            doc_shared = client.post(
                "/api/documents/upload?visibility=org",
                headers=alice,
                files={"file": ("shared.pdf", pdf, "application/pdf")},
            ).json()["id"]
            doc_unshared = client.post(
                "/api/documents/upload?visibility=org",
                headers=alice,
                files={"file": ("unshared.pdf", pdf, "application/pdf")},
            ).json()["id"]
            an_shared = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_shared, "document": _sample_docling_payload()},
            ).json()["id"]
            an_unshared = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": doc_unshared, "document": _sample_docling_payload()},
            ).json()["id"]

            assert (
                client.post(
                    f"/api/documents/{doc_shared}/shares",
                    headers=alice,
                    json={"userId": "usr_bob", "role": "editor"},
                ).status_code
                == 201
            )

            # Bob sees accurate flags on BOTH list and detail endpoints.
            bob_docs = {d["id"]: d for d in client.get("/api/documents", headers=bob).json()}
            assert bob_docs[doc_shared]["canEdit"] is True
            assert bob_docs[doc_shared]["canDelete"] is False
            assert bob_docs[doc_shared]["canManageAccess"] is False
            assert bob_docs[doc_unshared]["canEdit"] is False

            bob_detail = client.get(f"/api/documents/{doc_shared}", headers=bob).json()
            assert bob_detail["canEdit"] is True
            assert bob_detail["canDelete"] is False

            # Bob succeeds on analysis-edits, page-reviews, and POST /api/analyses on doc_shared.
            ed = client.get(
                f"/api/documents/{doc_shared}/analysis-editor?analysisId={an_shared}", headers=bob
            ).json()
            text_el = next(el for el in ed["model"]["elements"] if el["type"] == "text")
            assert (
                client.post(
                    f"/api/documents/{doc_shared}/analysis-edits?analysisId={an_shared}",
                    headers=bob,
                    json={
                        "expectedAppliedThroughSequence": 0,
                        "commands": [
                            {"type": "replaceText", "elementId": text_el["id"], "text": "Bob edit"}
                        ],
                    },
                ).status_code
                == 200
            )
            assert (
                client.put(f"/api/analyses/{an_shared}/page-reviews/1", headers=bob).status_code
                == 200
            )
            bob_run = client.post("/api/analyses", headers=bob, json={"documentId": doc_shared})
            assert bob_run.status_code == 200, bob_run.text
            _wait_analysis_settled(client, bob_run.json()["id"], bob)

            # Bob STILL gets 403 on DELETE doc_shared, GET shares on doc_shared, and writes on doc_unshared.
            assert client.delete(f"/api/documents/{doc_shared}", headers=bob).status_code == 403
            assert client.get(f"/api/documents/{doc_shared}/shares", headers=bob).status_code == 403
            assert (
                client.post(
                    "/api/analyses", headers=bob, json={"documentId": doc_unshared}
                ).status_code
                == 403
            )
            assert (
                client.put(f"/api/analyses/{an_unshared}/page-reviews/1", headers=bob).status_code
                == 403
            )

            # 2. Read-only cap on private share AND restricted workspace for org editor (Frank).
            eve_priv = client.post(
                "/api/documents/upload?visibility=private",
                headers=eve,
                files={"file": ("eve-priv.pdf", pdf, "application/pdf")},
            ).json()["id"]
            eve_priv_an = client.post(
                "/api/analyses/import",
                headers=eve,
                json={"documentId": eve_priv, "document": _sample_docling_payload()},
            ).json()["id"]
            assert (
                client.post(
                    f"/api/documents/{eve_priv}/shares",
                    headers=eve,
                    json={"userId": "usr_frank", "role": "viewer"},
                ).status_code
                == 201
            )

            ws_rest = client.post(
                "/api/workspaces",
                headers=alice,
                json={"name": "Exec Confidential", "visibility": "restricted"},
            ).json()["id"]
            assert (
                client.post(
                    f"/api/workspaces/{ws_rest}/members",
                    headers=alice,
                    json={"userId": "usr_frank", "role": "viewer"},
                ).status_code
                == 201
            )
            ws_doc = client.post(
                f"/api/documents/upload?visibility=org&workspaceId={ws_rest}",
                headers=alice,
                files={"file": ("exec-doc.pdf", pdf, "application/pdf")},
            ).json()["id"]
            ws_doc_an = client.post(
                "/api/analyses/import",
                headers=alice,
                json={"documentId": ws_doc, "document": _sample_docling_payload()},
            ).json()["id"]

            for label, target_doc, target_an in (
                ("private-share", eve_priv, eve_priv_an),
                ("restricted-workspace", ws_doc, ws_doc_an),
            ):
                doc_resp = client.get(f"/api/documents/{target_doc}", headers=frank)
                assert doc_resp.status_code == 200, label
                assert doc_resp.json()["canEdit"] is False, label
                assert doc_resp.json()["canDelete"] is False, label

                assert (
                    client.post(
                        "/api/analyses", headers=frank, json={"documentId": target_doc}
                    ).status_code
                    == 403
                ), label
                assert (
                    client.post(
                        "/api/analyses/import",
                        headers=frank,
                        json={"documentId": target_doc, "document": _sample_docling_payload()},
                    ).status_code
                    == 403
                ), label
                assert (
                    client.post(
                        f"/api/documents/{target_doc}/analysis-edits",
                        headers=frank,
                        json={"expectedAppliedThroughSequence": 0, "commands": []},
                    ).status_code
                    == 403
                ), label
                assert (
                    client.put(
                        f"/api/analyses/{target_an}/page-reviews/1", headers=frank
                    ).status_code
                    == 403
                ), label
                assert (
                    client.post(
                        f"/api/documents/{target_doc}/chunks/push",
                        headers=frank,
                        json={"store": "default"},
                    ).status_code
                    == 403
                ), label
                assert (
                    client.delete(f"/api/documents/{target_doc}", headers=frank).status_code == 403
                ), label


class TestWorkspaceScopedApiKeysAndStdio:
    def test_workspace_pinned_api_key_ceiling_mcp_and_auto_revoke_on_delete(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, _ = _build_app(tmp_path, monkeypatch)
        pdf = _minimal_pdf()
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")

            ws_1 = client.post(
                "/api/workspaces",
                headers=alice,
                json={"name": "Support KB", "visibility": "restricted"},
            ).json()["id"]
            ws_2 = client.post(
                "/api/workspaces",
                headers=alice,
                json={"name": "Other Team", "visibility": "org"},
            ).json()["id"]

            doc_ws1_org = client.post(
                f"/api/documents/upload?visibility=org&workspaceId={ws_1}",
                headers=alice,
                files={"file": ("ws1-org.pdf", pdf, "application/pdf")},
            ).json()["id"]
            doc_ws1_priv = client.post(
                f"/api/documents/upload?visibility=private&workspaceId={ws_1}",
                headers=alice,
                files={"file": ("ws1-priv.pdf", pdf, "application/pdf")},
            ).json()["id"]
            doc_ws2_org = client.post(
                f"/api/documents/upload?visibility=org&workspaceId={ws_2}",
                headers=alice,
                files={"file": ("ws2-org.pdf", pdf, "application/pdf")},
            ).json()["id"]

            for doc_id in (doc_ws1_org, doc_ws1_priv, doc_ws2_org):
                assert (
                    client.post(
                        "/api/analyses/import",
                        headers=alice,
                        json={"documentId": doc_id, "document": _sample_docling_payload()},
                    ).status_code
                    == 200
                )

            # Mint API key pinned to ws_1 with ONLY document:read.
            token_resp = client.post(
                "/api/auth/tokens",
                headers=alice,
                json={
                    "name": "Support Bot",
                    "permissions": ["document:read"],
                    "workspaceId": ws_1,
                },
            )
            assert token_resp.status_code == 201, token_resp.text
            assert token_resp.json()["workspaceId"] == ws_1
            api_token = token_resp.json()["token"]
            key_bearer = {"Authorization": f"Bearer {api_token}"}
            key_header = {"X-API-Key": api_token}

            # Sees ONLY 'org' docs in ws_1 (never private draft in ws_1, never ws_2).
            listed = client.get("/api/documents", headers=key_bearer).json()
            assert [d["id"] for d in listed] == [doc_ws1_org]
            assert listed[0]["canEdit"] is False
            assert listed[0]["canDelete"] is False
            assert listed[0]["canManageAccess"] is False

            # Conflicting X-Docling-Workspace header is rejected with 403; matching header succeeds.
            assert (
                client.get(
                    "/api/documents", headers={**key_bearer, "X-Docling-Workspace": ws_2}
                ).status_code
                == 403
            )
            assert (
                client.get(
                    "/api/documents", headers={**key_bearer, "X-Docling-Workspace": ws_1}
                ).status_code
                == 200
            )

            # Mutations are rejected with 403.
            assert (
                client.post(
                    "/api/documents/upload",
                    headers=key_bearer,
                    files={"file": ("nope.pdf", pdf, "application/pdf")},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/workspaces", headers=key_bearer, json={"name": "Forbidden"}
                ).status_code
                == 403
            )
            assert (
                client.patch(
                    f"/api/documents/{doc_ws1_org}",
                    headers=key_bearer,
                    json={"visibility": "private"},
                ).status_code
                == 403
            )
            assert (
                client.delete(f"/api/documents/{doc_ws1_org}", headers=key_bearer).status_code
                == 403
            )

            # `/mcp` honors workspace-pinned API key via Bearer AND X-API-Key, plus X-Docling-Workspace check.
            mcp_provider = FakeOidcProvider(
                issuer_url=MCP_ISSUER,
                default_audience=MCP_AUDIENCE,
                org_id_claim="org_id",
                roles_claim="roles",
            )
            mcp_app = _mount_mcp_app(provider=mcp_provider)
            with unbind_access_scope(), TestClient(mcp_app) as mcp_client:
                assert _mcp_find_docs(mcp_client, key_bearer) == [doc_ws1_org]
                assert _mcp_find_docs(mcp_client, key_header) == [doc_ws1_org]
                conflict = mcp_client.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "find_documents", "arguments": {}},
                    },
                    headers={**MCP_HEADERS, **key_bearer, "X-Docling-Workspace": ws_2},
                )
                assert conflict.status_code == 403

            # Deleting ws_1 detaches its documents and auto-revokes the pinned API key (401).
            assert client.delete(f"/api/workspaces/{ws_1}", headers=alice).status_code == 204
            detached = client.get(f"/api/documents/{doc_ws1_org}", headers=alice).json()
            assert detached["workspaceId"] is None
            assert client.get("/api/documents", headers=key_bearer).status_code == 401

            mcp_app_revoked = _mount_mcp_app(provider=mcp_provider)
            with unbind_access_scope(), TestClient(mcp_app_revoked) as mcp_client:
                revoked_mcp = mcp_client.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "find_documents", "arguments": {}},
                    },
                    headers={**MCP_HEADERS, **key_bearer},
                )
                assert revoked_mcp.status_code == 401

    async def test_mcp_stdio_respects_docling_workspace_id(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await db_module.init_db()
        docs = SqliteDocumentRepository()
        analyses = SqliteAnalysisRepository()
        states = SqliteDocumentAnalysisRepository()
        workspaces = SqliteWorkspaceRepository()
        current = CurrentAnalysisResolver(state_repo=states, analysis_repo=analyses)
        tools = build_document_tools(
            build_parse_loader(docs, analyses, current),
            McpRuntimeConfig(
                max_rounds=5,
                max_read_tokens=4000,
                studio_base_url="http://localhost:3000",
                enabled=True,
            ),
        )
        with system_access_scope(org_id="default"):
            await workspaces.insert(Workspace(id="ws-a", name="WS A", slug="ws-a"))
            await workspaces.insert(Workspace(id="ws-b", name="WS B", slug="ws-b"))
            for doc_id, job_id, ws_id in (
                ("doc-a", "an-a", "ws-a"),
                ("doc-b", "an-b", "ws-b"),
            ):
                await docs.insert(
                    Document(
                        id=doc_id,
                        filename=f"{doc_id}.pdf",
                        page_count=1,
                        storage_path=str(tmp_path / f"{doc_id}.pdf"),
                        workspace_id=ws_id,
                    )
                )
                job = AnalysisJob(id=job_id, document_id=doc_id)
                await analyses.insert(job)
                job.mark_running()
                job.mark_completed(
                    AnalysisOutput(
                        markdown="# M",
                        html="<h1>M</h1>",
                        pages_json="[]",
                        document_json=json.dumps(SECTIONED),
                    )
                )
                await analyses.complete_and_select(job)

        monkeypatch.delenv("DOCLING_ORG_ID", raising=False)
        monkeypatch.setenv("DOCLING_WORKSPACE_ID", "  ws-a  ")
        scope = mcp_stdio.resolve_stdio_scope()
        assert scope.org_id == "default"
        assert scope.workspace_id == "ws-a"

        server = build_mcp_server(lambda: tools, surface=McpSurface(apps=False))
        with bind_access_scope(scope):
            async with Client(server) as client:
                res = await client.call_tool("find_documents", {})
        assert res.is_error is False
        assert [d["document_id"] for d in res.structured_content["documents"]] == ["doc-a"]


class TestOwnershipTransferAndCollabFixes:
    """Tests for document/workspace ownership transfer, invite backfill, and org_members dedup."""

    def test_document_ownership_transfer_guardrails_and_target_validation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        pdf = _minimal_pdf()
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")  # org-alpha admin
            bob = _persona_headers(client, "bob")  # org-alpha viewer
            charlie = _persona_headers(client, "charlie")  # org-beta admin
            eve = _mint_headers(provider, EVE_PERSONA)  # org-alpha editor
            frank = _mint_headers(provider, FRANK_PERSONA)  # org-alpha editor

            # Record all principals in org_members
            for h in (alice, bob, charlie, eve, frank):
                assert client.get("/api/auth/me", headers=h).status_code == 200

            # Eve creates a workspace where Frank is a delegated workspace admin (not doc owner)
            ws_id = client.post(
                "/api/workspaces",
                headers=eve,
                json={"name": "Shared Hub", "visibility": "org"},
            ).json()["id"]
            assert (
                client.post(
                    f"/api/workspaces/{ws_id}/members",
                    headers=eve,
                    json={"userId": "usr_frank", "role": "admin"},
                ).status_code
                == 201
            )

            # Eve uploads an org doc in ws_id and a private doc
            org_doc = client.post(
                f"/api/documents/upload?visibility=org&workspaceId={ws_id}",
                headers=eve,
                files={"file": ("shared.pdf", pdf, "application/pdf")},
            ).json()["id"]
            priv_doc = client.post(
                "/api/documents/upload?visibility=private",
                headers=eve,
                files={"file": ("private.pdf", pdf, "application/pdf")},
            ).json()["id"]

            # Non-owners who can view (Bob viewer, Frank editor & delegated ws admin) get 403
            assert (
                client.patch(
                    f"/api/documents/{org_doc}/owner",
                    headers=bob,
                    json={"ownerUserId": "usr_bob"},
                ).status_code
                == 403
            )
            assert (
                client.patch(
                    f"/api/documents/{org_doc}/owner",
                    headers=frank,
                    json={"ownerUserId": "usr_frank"},
                ).status_code
                == 403
            )

            # Cross-org admin (Charlie) and invisible private doc (Frank) get 404
            assert (
                client.patch(
                    f"/api/documents/{org_doc}/owner",
                    headers=charlie,
                    json={"ownerUserId": "usr_charlie"},
                ).status_code
                == 404
            )
            assert (
                client.patch(
                    f"/api/documents/{priv_doc}/owner",
                    headers=frank,
                    json={"ownerUserId": "usr_frank"},
                ).status_code
                == 404
            )

            # Invalid / cross-org target owner is rejected with 400
            assert (
                client.patch(
                    f"/api/documents/{org_doc}/owner",
                    headers=eve,
                    json={"ownerUserId": "usr_charlie"},
                ).status_code
                == 400
            )
            assert (
                client.patch(
                    f"/api/documents/{org_doc}/owner",
                    headers=eve,
                    json={"ownerUserId": "usr_nonexistent"},
                ).status_code
                == 400
            )

            # Sample document ownership cannot be transferred
            sample_id = client.post("/api/sample-document", headers=alice).json()["documentId"]
            assert (
                client.patch(
                    f"/api/documents/{sample_id}/owner",
                    headers=alice,
                    json={"ownerUserId": "usr_eve"},
                ).status_code
                == 400
            )

            # Current owner (Eve) transfers private doc to Frank -> 200
            transferred = client.patch(
                f"/api/documents/{priv_doc}/owner",
                headers=eve,
                json={"ownerUserId": "usr_frank"},
            )
            assert transferred.status_code == 200, transferred.text
            assert transferred.json()["createdByUserId"] == "usr_frank"
            assert transferred.json()["canManageAccess"] is False

            # Frank now owns priv_doc; Eve can no longer read it (404)
            assert client.get(f"/api/documents/{priv_doc}", headers=eve).status_code == 404
            frank_priv = client.get(f"/api/documents/{priv_doc}", headers=frank)
            assert frank_priv.status_code == 200
            assert frank_priv.json()["createdByUserId"] == "usr_frank"
            assert frank_priv.json()["canManageAccess"] is True

            # Same-org admin (Alice) can transfer Frank's doc back to Bob -> 200
            admin_transfer = client.patch(
                f"/api/documents/{priv_doc}/owner",
                headers=alice,
                json={"ownerUserId": "usr_bob"},
            )
            assert admin_transfer.status_code == 200, admin_transfer.text
            assert admin_transfer.json()["createdByUserId"] == "usr_bob"
            assert admin_transfer.json()["canManageAccess"] is True

            # Bob (even though org viewer) is now owner and can transfer it to Eve
            bob_transfer = client.patch(
                f"/api/documents/{priv_doc}/owner",
                headers=bob,
                json={"ownerUserId": "usr_eve"},
            )
            assert bob_transfer.status_code == 200, bob_transfer.text
            assert bob_transfer.json()["createdByUserId"] == "usr_eve"

    def test_workspace_ownership_transfer_guardrails_and_target_validation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")  # org-alpha admin
            bob = _persona_headers(client, "bob")  # org-alpha viewer
            charlie = _persona_headers(client, "charlie")  # org-beta admin
            eve = _mint_headers(provider, EVE_PERSONA)  # org-alpha editor
            frank = _mint_headers(provider, FRANK_PERSONA)  # org-alpha editor

            for h in (alice, bob, charlie, eve, frank):
                assert client.get("/api/auth/me", headers=h).status_code == 200

            ws_org = client.post(
                "/api/workspaces",
                headers=eve,
                json={"name": "Product", "visibility": "org"},
            ).json()["id"]
            ws_rest = client.post(
                "/api/workspaces",
                headers=eve,
                json={"name": "Secret Ops", "visibility": "restricted"},
            ).json()["id"]

            # Make Frank a delegated workspace admin on ws_org
            assert (
                client.post(
                    f"/api/workspaces/{ws_org}/members",
                    headers=eve,
                    json={"userId": "usr_frank", "role": "admin"},
                ).status_code
                == 201
            )

            # Non-owners who can view (Bob viewer, Frank delegated ws admin) get 403
            assert (
                client.patch(
                    f"/api/workspaces/{ws_org}/owner",
                    headers=bob,
                    json={"ownerUserId": "usr_bob"},
                ).status_code
                == 403
            )
            assert (
                client.patch(
                    f"/api/workspaces/{ws_org}/owner",
                    headers=frank,
                    json={"ownerUserId": "usr_frank"},
                ).status_code
                == 403
            )

            # Cross-org admin (Charlie) and invisible restricted workspace (Frank) get 404
            assert (
                client.patch(
                    f"/api/workspaces/{ws_org}/owner",
                    headers=charlie,
                    json={"ownerUserId": "usr_charlie"},
                ).status_code
                == 404
            )
            assert (
                client.patch(
                    f"/api/workspaces/{ws_rest}/owner",
                    headers=frank,
                    json={"ownerUserId": "usr_frank"},
                ).status_code
                == 404
            )

            # Cross-org or unknown target owner rejected with 400
            assert (
                client.patch(
                    f"/api/workspaces/{ws_org}/owner",
                    headers=eve,
                    json={"ownerUserId": "usr_charlie"},
                ).status_code
                == 400
            )
            assert (
                client.patch(
                    f"/api/workspaces/{ws_org}/owner",
                    headers=eve,
                    json={"ownerUserId": "usr_missing"},
                ).status_code
                == 400
            )

            # Owner (Eve) transfers restricted workspace to Frank -> 200 even though Eve is no longer owner
            transfer_rest = client.patch(
                f"/api/workspaces/{ws_rest}/owner",
                headers=eve,
                json={"ownerUserId": "usr_frank"},
            )
            assert transfer_rest.status_code == 200, transfer_rest.text
            assert transfer_rest.json()["createdByUserId"] == "usr_frank"
            assert transfer_rest.json()["canManage"] is False

            # Eve can no longer see restricted ws_rest (404); Frank owns & manages it
            assert client.get(f"/api/workspaces/{ws_rest}", headers=eve).status_code == 404
            frank_ws = client.get(f"/api/workspaces/{ws_rest}", headers=frank)
            assert frank_ws.status_code == 200
            assert frank_ws.json()["createdByUserId"] == "usr_frank"
            assert frank_ws.json()["canManage"] is True

            # Same-org admin (Alice) can transfer Frank's workspace to Eve -> 200
            admin_transfer = client.patch(
                f"/api/workspaces/{ws_rest}/owner",
                headers=alice,
                json={"ownerUserId": "usr_eve"},
            )
            assert admin_transfer.status_code == 200, admin_transfer.text
            assert admin_transfer.json()["createdByUserId"] == "usr_eve"
            assert admin_transfer.json()["canManage"] is True

    def test_email_invite_backfills_grantee_user_id_for_documents_and_workspaces(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app, provider = _build_app(tmp_path, monkeypatch)
        pdf = _minimal_pdf()
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            charlie = _persona_headers(client, "charlie")  # org-beta

            doc_id = client.post(
                "/api/documents/upload?visibility=private",
                headers=alice,
                files={"file": ("invite.pdf", pdf, "application/pdf")},
            ).json()["id"]
            ws_id = client.post(
                "/api/workspaces",
                headers=alice,
                json={"name": "Invite Team", "visibility": "restricted"},
            ).json()["id"]

            # Pre-login email invites for Dave (never logged in yet) -> userId is None (PENDING)
            doc_share = client.post(
                f"/api/documents/{doc_id}/shares",
                headers=alice,
                json={"email": "Dave@Alpha.Example", "role": "viewer"},
            )
            assert doc_share.status_code == 201
            assert doc_share.json()["userId"] is None

            ws_member = client.post(
                f"/api/workspaces/{ws_id}/members",
                headers=alice,
                json={"email": "Dave@Alpha.Example", "role": "editor"},
            )
            assert ws_member.status_code == 201
            assert ws_member.json()["userId"] is None

            # A cross-org user with the SAME email must NOT backfill org-alpha invites
            cross_org_dave = DevPersona(
                id="dave-beta",
                user_id="usr_dave_beta",
                email="dave@alpha.example",
                display_name="Beta Dave",
                org_id="org-beta",
                org_name="Beta Corp",
                roles=("viewer",),
            )
            assert (
                client.get(
                    "/api/auth/me", headers=_mint_headers(provider, cross_org_dave)
                ).status_code
                == 200
            )
            assert client.get("/api/auth/me", headers=charlie).status_code == 200
            assert (
                client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()[0]["userId"]
                is None
            )

            # Dave logs into org-alpha -> record_seen backfills grantee_user_id on both tables
            dave = _mint_headers(provider, DAVE_PERSONA)
            assert client.get("/api/auth/me", headers=dave).status_code == 200

            shares = client.get(f"/api/documents/{doc_id}/shares", headers=alice).json()
            assert len(shares) == 1
            assert shares[0]["userId"] == "usr_dave"
            assert shares[0]["displayName"] == "Dave Newcomer"

            members = client.get(f"/api/workspaces/{ws_id}/members", headers=alice).json()
            assert len(members) == 1
            assert members[0]["userId"] == "usr_dave"
            assert members[0]["displayName"] == "Dave Newcomer"

            # Post-login email invite for an already-seen user immediately populates userId
            doc2 = client.post(
                "/api/documents/upload?visibility=private",
                headers=alice,
                files={"file": ("invite2.pdf", pdf, "application/pdf")},
            ).json()["id"]
            direct_email = client.post(
                f"/api/documents/{doc2}/shares",
                headers=alice,
                json={"email": "dave@alpha.example", "role": "editor"},
            )
            assert direct_email.status_code == 201
            assert direct_email.json()["userId"] == "usr_dave"

    def test_org_members_deduplicates_recreated_idp_user_with_same_email(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio

        app, provider = _build_app(tmp_path, monkeypatch)
        with TestClient(app, base_url="http://localhost") as client:
            alice = _persona_headers(client, "alice")
            eve_v1 = _mint_headers(provider, EVE_PERSONA)
            assert client.get("/api/auth/me", headers=alice).status_code == 200
            assert client.get("/api/auth/me", headers=eve_v1).status_code == 200

            # Eve is deleted and recreated in Zitadel with the same email and a new user_id
            eve_recreated_persona = DevPersona(
                id="eve-v2",
                user_id="usr_eve_recreated",
                email="EVE@alpha.example",
                display_name="Eve Recreated",
                org_id="org-alpha",
                org_name="Alpha Corp",
                roles=("editor",),
            )
            eve_v2 = _mint_headers(provider, eve_recreated_persona)
            assert client.get("/api/auth/me", headers=eve_v2).status_code == 200

            members = client.get("/api/org/members", headers=alice).json()
            eve_entries = [m for m in members if (m["email"] or "").lower() == "eve@alpha.example"]
            assert len(eve_entries) == 1
            assert eve_entries[0]["userId"] == "usr_eve_recreated"
            assert eve_entries[0]["displayName"] == "Eve Recreated"

            # Even if a legacy DB already had two rows for the same normalized email,
            # search() and find_by_user_id() keep only the most recently seen user_id.
            async def _seed_legacy_duplicate() -> None:
                async with db_module.get_connection() as db:
                    await db.execute(
                        "INSERT INTO org_members "
                        "(org_id, user_id, email, display_name, roles_json, last_seen_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            "org-alpha",
                            "usr_eve_stale_legacy",
                            "eve@alpha.example",
                            "Eve Old",
                            '["editor"]',
                            "2020-01-01T00:00:00+00:00",
                        ),
                    )
                    await db.commit()

            asyncio.run(_seed_legacy_duplicate())

            members_after_seed = client.get("/api/org/members?q=eve", headers=alice).json()
            assert [m["userId"] for m in members_after_seed] == ["usr_eve_recreated"]

            # Ownership transfer rejects the stale duplicate user_id (400) and accepts the active one
            pdf = _minimal_pdf()
            doc_id = client.post(
                "/api/documents/upload",
                headers=alice,
                files={"file": ("dedup.pdf", pdf, "application/pdf")},
            ).json()["id"]
            assert (
                client.patch(
                    f"/api/documents/{doc_id}/owner",
                    headers=alice,
                    json={"ownerUserId": "usr_eve_stale_legacy"},
                ).status_code
                == 400
            )
            ok = client.patch(
                f"/api/documents/{doc_id}/owner",
                headers=alice,
                json={"ownerUserId": "usr_eve_recreated"},
            )
            assert ok.status_code == 200, ok.text
            assert ok.json()["createdByUserId"] == "usr_eve_recreated"
