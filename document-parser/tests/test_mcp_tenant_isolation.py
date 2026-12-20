"""End-to-end multi-tenant isolation tests for the `/mcp` HTTP transport (Issue 449).

Exercises the full ASGI stack (`BearerGuard` / `_DefaultScopeGuard` -> `_ServingGate` ->
MCP `StreamableHTTPSessionManager` -> `mcp_adapter` tools & Apps -> document-agent services ->
SQLite repositories & `ParseLoader._cache`) unified on `domain.access_context`:

1. Under `MCP_AUTH_MODE=oidc`, an authenticated Org B MCP client sees zero Org A
   documents in `find_documents` and gets not-found on Org A `document_id`s and
   `dstudio://` anchors across all 8 tools (`find_documents`, `get_outline`,
   `read_element`, `verify_citation`, `show_sources`, `get_source_page`,
   `show_citation`, `get_citation_image`) — even after Org A warms `ParseLoader._cache`.
2. Tokens missing `org_id` fail closed with HTTP 403 unless `MCP_SINGLE_TENANT_ORG_ID`
   is explicitly configured or an unambiguous role-grant org is present.
3. `MCP_AUTH_MODE=none` binds `system_access_scope()` (`org_id="default"`) and works
   seamlessly against `"default"` without leaking non-default org documents.
4. Direct tool invocation under `unbind_access_scope()` fails closed (never leaks
   `"default"` rows).
5. Concurrent HTTP `/mcp` requests from Org A and Org B stay strictly isolated via
   `domain.access_context`, which resets cleanly after each request.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from bootstrap.factories import build_document_tools, build_parse_loader
from bootstrap.mcp_mount import mount_mcp_server
from domain.access_context import (
    UnboundAccessScopeError,
    current_access_scope,
    system_access_scope,
    unbind_access_scope,
)
from domain.mcp_config import McpRuntimeConfig
from domain.models import AnalysisJob, AnalysisOutput, Document
from infra.auth import FakeOidcProvider, OidcJwksTokenVerifier
from infra.auth.mcp_resource import McpClaimMapper
from infra.settings import Settings
from infra.settings import settings as real_settings
from mcp_adapter.server import McpSurface, build_mcp_server
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.current_analysis import CurrentAnalysisResolver
from tests.app_state import wire_state
from tests.navigation_fixtures import (
    PREAVIS_REF,
    PREAVIS_TEXT,
    SECTIONED,
    FakeRasterizer,
    anchor_uri,
)

if TYPE_CHECKING:
    from pathlib import Path

ISSUER = "https://idp.test"
RESOURCE = "https://studio.test/mcp"
AUDIENCE = "docling-mcp"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def _idp_client(provider: FakeOidcProvider) -> httpx.AsyncClient:
    async def discovery(_request):
        return JSONResponse(provider.discovery_document(ISSUER))

    async def jwks(_request):
        return JSONResponse(provider.jwks())

    idp = Starlette(
        routes=[
            Route("/.well-known/openid-configuration", discovery),
            Route("/jwks", jwks),
        ]
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=idp), base_url=ISSUER)


def _provider(*, roles_as_org_map: bool = False) -> FakeOidcProvider:
    return FakeOidcProvider(
        issuer_url=ISSUER,
        default_audience=AUDIENCE,
        org_id_claim="org_id",
        roles_claim="roles",
        roles_as_org_map=roles_as_org_map,
    )


def _token(provider: FakeOidcProvider, persona: str, **claims: Any) -> str:
    payload = provider.build_persona_claims(provider.get_persona(persona), audience=AUDIENCE)
    payload.update(claims)
    return provider.sign_claims(payload)


def _parse_mcp_response(response: httpx.Response) -> dict[str, Any]:
    """Extract the JSON-RPC payload from either JSON or SSE streamable-HTTP responses."""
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


def _build_real_tools(rasterizer: FakeRasterizer | None = None):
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
    tools.images._raster = rasterizer or FakeRasterizer()
    return tools, docs, analyses


async def _seed_org_doc(
    docs: SqliteDocumentRepository,
    analyses: SqliteAnalysisRepository,
    *,
    tmp_path: Path,
    org_id: str,
    doc_id: str,
    job_id: str,
    filename: str,
) -> str:
    pdf_path = tmp_path / f"{org_id}_{doc_id}.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 fake pdf")
    with system_access_scope(org_id=org_id, user_id=f"user-{org_id}"):
        await docs.insert(
            Document(id=doc_id, filename=filename, page_count=2, storage_path=str(pdf_path))
        )
        job = AnalysisJob(id=job_id, document_id=doc_id)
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
    return anchor_uri(PREAVIS_REF, doc_id=doc_id, job_id=job_id)


def _mount_app(
    *,
    tools,
    mcp_auth_mode: str = "oidc",
    provider: FakeOidcProvider | None = None,
    single_tenant_org_id: str = "",
) -> FastAPI:
    cfg: Settings = replace(
        real_settings,
        mcp_enabled=True,
        mcp_apps_enabled=True,
        mcp_citation_card=True,
        mcp_allowed_hosts=["testserver", "studio.test"],
        mcp_auth_mode=mcp_auth_mode,
        mcp_resource_url=RESOURCE if mcp_auth_mode == "oidc" else "",
        mcp_oidc_issuer_url=ISSUER if mcp_auth_mode == "oidc" else "",
        mcp_oidc_audience=AUDIENCE if mcp_auth_mode == "oidc" else "",
        mcp_single_tenant_org_id=single_tenant_org_id,
        oidc_org_id_claim="org_id",
        oidc_roles_claim="roles",
        auth_mode="disabled",
    )
    verifier = None
    idp_client = None
    if mcp_auth_mode == "oidc":
        assert provider is not None
        verifier = OidcJwksTokenVerifier(
            issuer_url=ISSUER,
            claim_mapper=McpClaimMapper(
                org_id_claim="org_id",
                roles_claim="roles",
                single_tenant_org_id=single_tenant_org_id or None,
            ),
            audience=AUDIENCE,
            http_client=_idp_client(provider),
        )
        idp_client = _idp_client(provider)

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
            idp_http_client=idp_client,
            active_settings=cfg,
        )
    assert mounted is not None
    session = mounted.session
    wire_state(app, document_tools=tools, mcp_serving=True)
    return app


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "mcp-tenant.db"))
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)
    yield


class TestMcpOidcTenantIsolation:
    """Full 8-tool cross-tenant isolation over HTTP `/mcp` with `MCP_AUTH_MODE=oidc`."""

    async def test_org_b_cannot_discover_or_access_org_a_documents_or_anchors(self, tmp_path: Path):
        await database.init_db()
        tools, docs, analyses = _build_real_tools()
        org_a_uri = await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-alpha",
            doc_id="doc-alpha",
            job_id="an-alpha",
            filename="alpha-secret.pdf",
        )
        org_b_uri = await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-beta",
            doc_id="doc-beta",
            job_id="an-beta",
            filename="beta-report.pdf",
        )
        provider = _provider()
        token_a = _token(provider, "alice")  # org-alpha
        token_b = _token(provider, "charlie")  # org-beta
        app = _mount_app(tools=tools, mcp_auth_mode="oidc", provider=provider)

        def call(client: TestClient, token: str, tool_name: str, args: dict[str, Any]):
            resp = client.post(
                "/mcp",
                json=_tool_call_body(tool_name, args),
                headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
            )
            return _parse_mcp_response(resp)["result"]

        with unbind_access_scope():
            with TestClient(app) as client:
                # 1. Org A sees only its own document and warms ParseLoader._cache.
                res_a = call(client, token_a, "find_documents", {})
                assert res_a["isError"] is False
                assert [d["document_id"] for d in res_a["structuredContent"]["documents"]] == [
                    "doc-alpha"
                ]

                outline_a = call(client, token_a, "get_outline", {"document_id": "doc-alpha"})
                assert outline_a["isError"] is False
                assert ("org-alpha", "an-alpha") in tools.navigation._parses._cache

                read_a = call(
                    client,
                    token_a,
                    "read_element",
                    {"document_id": "doc-alpha", "ref": PREAVIS_REF},
                )
                assert read_a["isError"] is False
                assert PREAVIS_TEXT in read_a["structuredContent"]["content"]

                verify_a = call(
                    client, token_a, "verify_citation", {"uri": org_a_uri, "quote": PREAVIS_TEXT}
                )
                assert verify_a["isError"] is False
                assert verify_a["structuredContent"]["valid"] is True

                sources_a = call(
                    client,
                    token_a,
                    "show_sources",
                    {
                        "question": "Quel est le préavis ?",
                        "read": [{"uri": org_a_uri, "why": "check", "found": "3 mois"}],
                        "cited": [{"uri": org_a_uri, "quote": PREAVIS_TEXT}],
                    },
                )
                assert sources_a["isError"] is False

                src_page_a = call(client, token_a, "get_source_page", {"uri": org_a_uri})
                assert src_page_a["isError"] is False

                show_cit_a = call(client, token_a, "show_citation", {"uri": org_a_uri})
                assert show_cit_a["isError"] is False

                cit_img_a = call(client, token_a, "get_citation_image", {"uri": org_a_uri})
                assert cit_img_a["isError"] is False

                # 2. Org B sees zero Org A documents in find_documents.
                res_b = call(client, token_b, "find_documents", {})
                assert res_b["isError"] is False
                assert [d["document_id"] for d in res_b["structuredContent"]["documents"]] == [
                    "doc-beta"
                ]

                # Org B can read its own document.
                assert (
                    call(client, token_b, "get_outline", {"document_id": "doc-beta"})["isError"]
                    is False
                )
                assert (
                    call(
                        client,
                        token_b,
                        "verify_citation",
                        {"uri": org_b_uri, "quote": PREAVIS_TEXT},
                    )["structuredContent"]["valid"]
                    is True
                )

                # 3. Org B gets not-found on Org A document_id and dstudio:// anchors across every tool.
                outline_b = call(client, token_b, "get_outline", {"document_id": "doc-alpha"})
                assert outline_b["isError"] is True
                assert "Document not found" in outline_b["content"][0]["text"]

                read_b = call(
                    client,
                    token_b,
                    "read_element",
                    {"document_id": "doc-alpha", "ref": PREAVIS_REF},
                )
                assert read_b["isError"] is True
                assert "Document not found" in read_b["content"][0]["text"]

                verify_b = call(
                    client, token_b, "verify_citation", {"uri": org_a_uri, "quote": PREAVIS_TEXT}
                )
                assert verify_b["isError"] is False
                assert verify_b["structuredContent"]["valid"] is False
                assert verify_b["structuredContent"]["status"] == "unknown_version"
                assert "Document not found" in verify_b["structuredContent"]["detail"]
                assert PREAVIS_TEXT not in json.dumps(verify_b)

                sources_b = call(
                    client,
                    token_b,
                    "show_sources",
                    {
                        "question": "Quel est le préavis ?",
                        "read": [{"uri": org_a_uri, "why": "steal", "found": "none"}],
                        "cited": [{"uri": org_a_uri, "quote": PREAVIS_TEXT}],
                    },
                )
                assert sources_b["isError"] is True
                assert "Document not found" in sources_b["content"][0]["text"]

                src_page_b = call(client, token_b, "get_source_page", {"uri": org_a_uri})
                assert src_page_b["isError"] is True
                assert "Document not found" in src_page_b["content"][0]["text"]

                show_cit_b = call(client, token_b, "show_citation", {"uri": org_a_uri})
                assert show_cit_b["isError"] is True
                assert "Document not found" in show_cit_b["content"][0]["text"]

                cit_img_b = call(client, token_b, "get_citation_image", {"uri": org_a_uri})
                assert cit_img_b["isError"] is True
                assert "Document not found" in cit_img_b["content"][0]["text"]

                # Cache never acquired an org-beta entry for org-alpha's parse.
                assert ("org-beta", "an-alpha") not in tools.navigation._parses._cache

            # ContextVar is clean outside requests.
            assert current_access_scope() is None

    async def test_concurrent_org_a_and_org_b_requests_stay_isolated(self, tmp_path: Path):
        await database.init_db()
        tools, docs, analyses = _build_real_tools()
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-alpha",
            doc_id="doc-alpha",
            job_id="an-alpha",
            filename="alpha.pdf",
        )
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-beta",
            doc_id="doc-beta",
            job_id="an-beta",
            filename="beta.pdf",
        )
        provider = _provider()
        token_a = _token(provider, "alice")
        token_b = _token(provider, "charlie")
        app = _mount_app(tools=tools, mcp_auth_mode="oidc", provider=provider)

        with unbind_access_scope():
            async with app.router.lifespan_context(app):
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://testserver"
                ) as client:

                    async def fetch(token: str, req_id: int) -> list[str]:
                        resp = await client.post(
                            "/mcp",
                            json=_tool_call_body("find_documents", {}, req_id=req_id),
                            headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
                        )
                        payload = _parse_mcp_response(resp)["result"]
                        return [d["document_id"] for d in payload["structuredContent"]["documents"]]

                    results = await asyncio.gather(
                        fetch(token_a, 1),
                        fetch(token_b, 2),
                        fetch(token_a, 3),
                        fetch(token_b, 4),
                    )
            assert results == [["doc-alpha"], ["doc-beta"], ["doc-alpha"], ["doc-beta"]]
            assert current_access_scope() is None

    async def test_missing_org_token_fails_closed_unless_override_or_role_grant_org(
        self, tmp_path: Path
    ):
        await database.init_db()
        tools, docs, analyses = _build_real_tools()
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-alpha",
            doc_id="doc-alpha",
            job_id="an-alpha",
            filename="alpha.pdf",
        )
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-beta",
            doc_id="doc-beta",
            job_id="an-beta",
            filename="beta.pdf",
        )
        provider = _provider()
        claims = provider.build_persona_claims(provider.get_persona("bob"), audience=AUDIENCE)
        del claims["org_id"]
        del claims["roles"]
        orgless_token = provider.sign_claims(claims)

        # Default: fail closed with 403.
        strict_app = _mount_app(tools=tools, mcp_auth_mode="oidc", provider=provider)
        with unbind_access_scope(), TestClient(strict_app) as client:
            resp = client.post(
                "/mcp",
                json=_tool_call_body("find_documents", {}),
                headers={**MCP_HEADERS, "Authorization": f"Bearer {orgless_token}"},
            )
            assert resp.status_code == 403
            assert resp.json()["error"] == "insufficient_scope"
            assert current_access_scope() is None

        # Explicit single-tenant override scopes the token strictly to that org.
        override_app = _mount_app(
            tools=tools,
            mcp_auth_mode="oidc",
            provider=provider,
            single_tenant_org_id="org-alpha",
        )
        with unbind_access_scope(), TestClient(override_app) as client:
            resp = client.post(
                "/mcp",
                json=_tool_call_body("find_documents", {}),
                headers={**MCP_HEADERS, "Authorization": f"Bearer {orgless_token}"},
            )
            payload = _parse_mcp_response(resp)["result"]
            assert [d["document_id"] for d in payload["structuredContent"]["documents"]] == [
                "doc-alpha"
            ]
            assert current_access_scope() is None

        # Unambiguous role-grant org in roles map resolves tenant without org_id claim.
        role_map_provider = _provider(roles_as_org_map=True)
        role_claims = role_map_provider.build_persona_claims(
            role_map_provider.get_persona("bob"), audience=AUDIENCE
        )
        del role_claims["org_id"]
        role_grant_token = role_map_provider.sign_claims(role_claims)
        role_map_app = _mount_app(tools=tools, mcp_auth_mode="oidc", provider=role_map_provider)
        with unbind_access_scope(), TestClient(role_map_app) as client:
            resp = client.post(
                "/mcp",
                json=_tool_call_body("find_documents", {}),
                headers={**MCP_HEADERS, "Authorization": f"Bearer {role_grant_token}"},
            )
            payload = _parse_mcp_response(resp)["result"]
            assert [d["document_id"] for d in payload["structuredContent"]["documents"]] == [
                "doc-alpha"
            ]
            assert current_access_scope() is None


class TestMcpNoneModeAndFailClosedScope:
    """`MCP_AUTH_MODE=none` binds `default` scope; unbound direct invocation fails closed."""

    async def test_none_mode_reads_default_org_and_excludes_other_orgs(self, tmp_path: Path):
        await database.init_db()
        tools, docs, analyses = _build_real_tools()
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="default",
            doc_id="doc-default",
            job_id="an-default",
            filename="local.pdf",
        )
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="org-alpha",
            doc_id="doc-alpha",
            job_id="an-alpha",
            filename="tenant-a.pdf",
        )
        app = _mount_app(tools=tools, mcp_auth_mode="none")
        with unbind_access_scope():
            with TestClient(app) as client:
                resp = client.post(
                    "/mcp",
                    json=_tool_call_body("find_documents", {}),
                    headers=MCP_HEADERS,
                )
                payload = _parse_mcp_response(resp)["result"]
                assert payload["isError"] is False
                assert [d["document_id"] for d in payload["structuredContent"]["documents"]] == [
                    "doc-default"
                ]

                foreign = client.post(
                    "/mcp",
                    json=_tool_call_body("get_outline", {"document_id": "doc-alpha"}),
                    headers=MCP_HEADERS,
                )
                foreign_res = _parse_mcp_response(foreign)["result"]
                assert foreign_res["isError"] is True
                assert "Document not found" in foreign_res["content"][0]["text"]
            assert current_access_scope() is None

    async def test_direct_tool_invocation_fails_closed_when_scope_is_unbound(self, tmp_path: Path):
        await database.init_db()
        tools, docs, analyses = _build_real_tools()
        await _seed_org_doc(
            docs,
            analyses,
            tmp_path=tmp_path,
            org_id="default",
            doc_id="doc-default",
            job_id="an-default",
            filename="local.pdf",
        )
        server = build_mcp_server(
            lambda: tools,
            surface=McpSurface(version="test", apps=True, citation_card=True),
        )
        with unbind_access_scope():
            with pytest.raises(UnboundAccessScopeError):
                await tools.navigation.find_documents()

            async with Client(server) as client:
                res = await client.call_tool("find_documents", {})
                assert res.is_error is True
                assert "doc-default" not in json.dumps([c.model_dump() for c in res.content])
