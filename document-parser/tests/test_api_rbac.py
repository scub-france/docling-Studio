"""Route-coverage contract and end-to-end RBAC matrix tests for all `/api/*` routers.

Verifies four invariants:
1. Every live FastAPI `APIRoute` mounted by `main.create_app(...)` (including the
   conditionally mounted `ingestion_router` and `fake-oidc` router) is registered
   1-to-1 in `api.access_policy.API_ROUTE_POLICIES` (no missing routes, no stale
   policy keys), `@public_endpoint` routes match `PUBLIC_API_ROUTES`, and
   `@authenticated_only_endpoint` routes match `AUTHENTICATED_ONLY_API_ROUTES`.
2. `AccessPolicyMiddleware` fails closed with HTTP `403` on unmapped routes (and
   `401` for unauthenticated callers), unbinds `AccessScope` on public routes,
   preserves CORS headers on `401`/`403` responses, and passes `OPTIONS` preflight.
3. In `AUTH_MODE=fake-oidc`, `bob` (`viewer`), `alice` (`admin`, `editor`), and
   `dana` (`superadmin`) receive exact RBAC allow/deny responses across the full
   route surface, including `OIDC_SETTINGS_REQUIRE_SUPERADMIN=true` and role maps.
4. `AUTH_MODE=disabled` (with and without `ADMIN_TOKEN`) and
   `DEPLOYMENT_MODE=huggingface` preserve exact existing HTTP status codes and
   `locked`/`readOnly` semantics.
"""

from __future__ import annotations

import dataclasses
import re
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

import bootstrap.factories as factories_module
import persistence.database as db_module
from api.access_policy import (
    API_ROUTE_POLICIES,
    AUTHENTICATED_ONLY_API_ROUTES,
    DEFERRED_RESOURCE_CHECK_ROUTES,
    PERMISSION_API_ROUTES,
    PUBLIC_API_ROUTES,
    AuthenticatedOnlyRoutePolicy,
    PermissionRoutePolicy,
    PublicRoutePolicy,
)
from api.deps import (
    is_authenticated_only_endpoint,
    is_public_endpoint,
    public_endpoint,
)
from domain.access_context import current_access_scope
from domain.authorization import (
    ADMIN_WRITE_PERMISSIONS,
    SETTINGS_READ_ONLY_MESSAGE,
    STORES_READ_ONLY_MESSAGE,
    VIEWER_PERMISSIONS,
    Action,
    Permission,
    Resource,
)
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "rbac.db"))
    yield


def _settings(tmp_path: Path, auth_mode: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
        "auth_mode": auth_mode,
        "rate_limit_rpm": 0,
        "db_path": str(tmp_path / "rbac.db"),
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


_PARAM = re.compile(r"{([^}:]+)(?::[^}]+)?}")


def _concrete(path: str) -> str:
    """Substitute every path parameter with a converter-compatible placeholder."""
    return _PARAM.sub("1", path)


def _token(client: TestClient, persona: str) -> str:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth_headers(client: TestClient, persona: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(client, persona)}", **extra}


def _iter_api_routes(app: FastAPI) -> list[tuple[str, str, APIRoute]]:
    routes: list[tuple[str, str, APIRoute]] = []
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(ctx.original_route, APIRoute):
            continue
        for method in sorted((ctx.methods or set()) - {"HEAD", "OPTIONS"}):
            routes.append((method, ctx.path, ctx.original_route))
    return routes


EXPECTED_PUBLIC_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/health"),
    ("GET", "/api/auth/config"),
    ("GET", "/api/fake-oidc/.well-known/openid-configuration"),
    ("GET", "/api/fake-oidc/jwks"),
    ("GET", "/api/fake-oidc/personas"),
    ("GET", "/api/fake-oidc/authorize"),
    ("POST", "/api/fake-oidc/token"),
    ("GET", "/api/fake-oidc/userinfo"),
    ("GET", "/api/fake-oidc/logout"),
}

EXPECTED_AUTHENTICATED_ONLY_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/auth/me"),
}

EXPECTED_ROUTE_PERMISSIONS: dict[tuple[str, str], Permission] = {
    # api/auth.py
    ("POST", "/api/auth/tokens"): Permission(Resource.ORG, Action.MANAGE),
    ("GET", "/api/auth/tokens"): Permission(Resource.ORG, Action.MANAGE),
    ("DELETE", "/api/auth/tokens/{token_id}"): Permission(Resource.ORG, Action.MANAGE),
    # api/org.py
    ("GET", "/api/org/members"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/org/groups"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/org/groups"): Permission(Resource.ORG, Action.MANAGE),
    ("GET", "/api/org/groups/{group_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("PATCH", "/api/org/groups/{group_id}"): Permission(Resource.ORG, Action.MANAGE),
    ("DELETE", "/api/org/groups/{group_id}"): Permission(Resource.ORG, Action.MANAGE),
    ("GET", "/api/org/groups/{group_id}/members"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/org/groups/{group_id}/members"): Permission(Resource.ORG, Action.MANAGE),
    ("DELETE", "/api/org/groups/{group_id}/members/{user_id}"): Permission(
        Resource.ORG, Action.MANAGE
    ),
    # api/workspaces.py
    ("GET", "/api/workspaces"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/workspaces"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/workspaces/{workspace_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("PATCH", "/api/workspaces/{workspace_id}"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("PATCH", "/api/workspaces/{workspace_id}/owner"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/workspaces/{workspace_id}"): Permission(Resource.DOCUMENT, Action.DELETE),
    ("GET", "/api/workspaces/{workspace_id}/members"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/workspaces/{workspace_id}/members"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/workspaces/{workspace_id}/members/{member_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/document_shares.py
    ("GET", "/api/documents/{doc_id}/shares"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/shares"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/documents/{doc_id}/shares/{share_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/share_links.py
    ("GET", "/api/documents/{doc_id}/share-links"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/share-links"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/documents/{doc_id}/share-links/{link_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("POST", "/api/share-links/redeem"): Permission(Resource.DOCUMENT, Action.READ),
    # api/access_requests.py
    ("GET", "/api/access-requests/documents/{requested_doc_id}/status"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    ("POST", "/api/access-requests"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/access-requests/mine"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/access-requests/inbox"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/access-requests/{request_id}/approve"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    ("POST", "/api/access-requests/{request_id}/deny"): Permission(Resource.DOCUMENT, Action.READ),
    # api/documents.py
    ("POST", "/api/documents/upload"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/documents"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/trash"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("PATCH", "/api/documents/{doc_id}"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/documents/{doc_id}/restore"): Permission(Resource.DOCUMENT, Action.DELETE),
    ("PATCH", "/api/documents/{doc_id}/owner"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/documents/{doc_id}"): Permission(Resource.DOCUMENT, Action.DELETE),
    ("GET", "/api/documents/{doc_id}/export"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}/preview"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}/pages"): Permission(Resource.DOCUMENT, Action.READ),
    # api/library.py
    ("GET", "/api/documents/analysis-overview"): Permission(Resource.DOCUMENT, Action.READ),
    ("PUT", "/api/documents/{doc_id}/current-analysis"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/sample_document.py
    ("GET", "/api/sample-document"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/sample-document/thumbnail"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/sample-document"): Permission(Resource.DOCUMENT, Action.WRITE),
    # api/analyses.py
    ("POST", "/api/analyses"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/analyses/import"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/analyses"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/analyses/summaries"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/analyses/{analysis_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/analyses/{analysis_id}/reproduce"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/analyses/{analysis_id}/rechunk"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("PATCH", "/api/analyses/{analysis_id}/chunks/{chunk_index}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("DELETE", "/api/analyses/{analysis_id}/chunks/{chunk_index}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("DELETE", "/api/analyses/{analysis_id}"): Permission(Resource.DOCUMENT, Action.DELETE),
    # api/analysis_edits.py
    ("GET", "/api/documents/{doc_id}/analysis-editor"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/analysis-edits/preview"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("GET", "/api/documents/{doc_id}/analysis-edits/history"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    (
        "PATCH",
        "/api/documents/{doc_id}/analysis-edits/history/{sequence}",
    ): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/documents/{doc_id}/analysis-edits"): Permission(Resource.DOCUMENT, Action.WRITE),
    # api/page_reviews.py
    ("GET", "/api/analyses/{analysis_id}/page-reviews"): Permission(Resource.DOCUMENT, Action.READ),
    ("PUT", "/api/analyses/{analysis_id}/page-reviews/{page_number}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    (
        "DELETE",
        "/api/analyses/{analysis_id}/page-reviews/{page_number}",
    ): Permission(Resource.DOCUMENT, Action.WRITE),
    # api/ask.py
    ("POST", "/api/analyses/{analysis_id}/ask"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/analyses/{analysis_id}/ask/thread"): Permission(Resource.DOCUMENT, Action.READ),
    ("DELETE", "/api/analyses/{analysis_id}/ask/thread"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    ("POST", "/api/documents/{document_id}/reasoning"): Permission(Resource.DOCUMENT, Action.READ),
    # api/document_versions.py
    ("GET", "/api/documents/{doc_id}/versions"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/versions/{version_id}/restore"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/document_chunks.py
    ("GET", "/api/documents/{doc_id}/chunks"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/chunks"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("PATCH", "/api/documents/{doc_id}/chunks/{chunk_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("DELETE", "/api/documents/{doc_id}/chunks/{chunk_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("POST", "/api/documents/{doc_id}/chunks/{chunk_id}/split"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("POST", "/api/documents/{doc_id}/chunks/merge"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/documents/{doc_id}/rechunk"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/documents/{doc_id}/tree"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}/diff"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/chunks/push"): Permission(Resource.STORE, Action.WRITE),
    ("GET", "/api/documents/{doc_id}/chunks/pushes"): Permission(Resource.DOCUMENT, Action.READ),
    # api/graph.py
    ("GET", "/api/documents/{doc_id}/graph"): Permission(Resource.DOCUMENT, Action.READ),
    # api/ingestion.py
    ("POST", "/api/ingestion/{analysis_id}"): Permission(Resource.STORE, Action.WRITE),
    ("DELETE", "/api/ingestion/{doc_id}"): Permission(Resource.STORE, Action.WRITE),
    ("GET", "/api/ingestion/status"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/ingestion/search"): Permission(Resource.DOCUMENT, Action.READ),
    # api/stores.py
    ("GET", "/api/stores"): Permission(Resource.STORE, Action.READ),
    ("POST", "/api/stores"): Permission(Resource.STORE, Action.MANAGE),
    ("GET", "/api/stores/{slug}"): Permission(Resource.STORE, Action.READ),
    ("PATCH", "/api/stores/{slug}"): Permission(Resource.STORE, Action.MANAGE),
    ("POST", "/api/stores/{slug}/test-connection"): Permission(Resource.STORE, Action.MANAGE),
    ("DELETE", "/api/stores/{slug}"): Permission(Resource.STORE, Action.MANAGE),
    ("GET", "/api/stores/{slug}/documents"): Permission(Resource.STORE, Action.READ),
    ("DELETE", "/api/stores/{slug}/documents/{doc_id}"): Permission(Resource.STORE, Action.MANAGE),
    # api/config.py
    ("POST", "/api/config/unlock"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("GET", "/api/config/ask"): Permission(Resource.SETTINGS, Action.READ),
    ("PUT", "/api/config/ask"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("DELETE", "/api/config/ask"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("POST", "/api/config/ask/test"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("POST", "/api/config/ask/test-key"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("POST", "/api/config/ask/pull"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("GET", "/api/config/mcp"): Permission(Resource.SETTINGS, Action.READ),
    ("PUT", "/api/config/mcp"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("DELETE", "/api/config/mcp"): Permission(Resource.SETTINGS, Action.MANAGE),
    # api/mcp.py
    ("GET", "/api/mcp/server"): Permission(Resource.SETTINGS, Action.READ),
}

_VALID_STORE_BODY = {
    "name": "RBAC Test Store",
    "slug": "rbac-test-store",
    "kind": "opensearch",
    "embedder": "bge-m3",
    "config": {"indexName": "rbac-test"},
}


def _full_surface_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auth_mode: str,
    **overrides: object,
) -> FastAPI:
    cfg = _settings(
        tmp_path,
        auth_mode,
        embedding_url="http://embedding.example.test",
        opensearch_url="http://opensearch.example.test",
        **overrides,
    )
    monkeypatch.setattr(factories_module, "settings", cfg)
    return create_app(cfg)


def _stub_ingestion_service(app: FastAPI) -> None:
    """Replace the live network ingestion service with a fast in-memory mock after lifespan boot."""
    stub = AsyncMock()
    stub.ping.return_value = False
    stub.delete_document.return_value = 0
    stub.search_fulltext.return_value = []
    app.state.container = dataclasses.replace(app.state.container, ingestion_service=stub)


_MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Count 1/Kids[3 0 R]>>endobj\n"
    b"3 0 obj<</Type/Page/MediaBox[0 0 72 72]/Parent 2 0 R>>endobj\n"
    b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
    b"0000000052 00000 n \n0000000101 00000 n \n"
    b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n162\n%%EOF\n"
)


class TestRoutePermissionContract:
    def test_every_live_api_route_matches_policy_table_one_to_one(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = _full_surface_app(tmp_path, monkeypatch, "fake-oidc")
        with TestClient(app, base_url="http://localhost"):
            live_routes = _iter_api_routes(app)
            live_keys = {(method, path) for method, path, _ in live_routes}
            policy_keys = set(API_ROUTE_POLICIES.keys())

            missing = sorted(live_keys - policy_keys)
            stale = sorted(policy_keys - live_keys)
            assert missing == [], f"Live /api/* routes missing from API_ROUTE_POLICIES: {missing}"
            assert stale == [], f"Stale keys in API_ROUTE_POLICIES: {stale}"

            decorated_public = {
                (method, path)
                for method, path, route in live_routes
                if is_public_endpoint(route.endpoint)
            }
            decorated_auth_only = {
                (method, path)
                for method, path, route in live_routes
                if is_authenticated_only_endpoint(route.endpoint)
            }

            assert decorated_public == PUBLIC_API_ROUTES == EXPECTED_PUBLIC_ROUTES
            assert (
                decorated_auth_only
                == AUTHENTICATED_ONLY_API_ROUTES
                == EXPECTED_AUTHENTICATED_ONLY_ROUTES
            )
            assert PERMISSION_API_ROUTES == EXPECTED_ROUTE_PERMISSIONS

            for key, policy in API_ROUTE_POLICIES.items():
                if key in PUBLIC_API_ROUTES:
                    assert policy == PublicRoutePolicy()
                elif key in AUTHENTICATED_ONLY_API_ROUTES:
                    assert policy == AuthenticatedOnlyRoutePolicy()
                else:
                    assert policy == PermissionRoutePolicy(
                        EXPECTED_ROUTE_PERMISSIONS[key],
                        deferred_resource_check=key in DEFERRED_RESOURCE_CHECK_ROUTES,
                    )

    def test_unmapped_api_route_fails_closed_with_403(
        self,
        tmp_path: Path,
    ) -> None:
        app = create_app(_settings(tmp_path, "fake-oidc"))

        @app.get("/api/unmapped-probe")
        async def unmapped_probe() -> dict[str, bool]:
            return {"reached": True}

        with TestClient(app, base_url="http://localhost") as client:
            unauth = client.get("/api/unmapped-probe")
            assert unauth.status_code == 401
            assert unauth.headers.get("www-authenticate") == "Bearer"

            alice = _auth_headers(client, "alice")
            denied = client.get("/api/unmapped-probe", headers=alice)
            assert denied.status_code == 403
            assert "No access policy registered" in denied.json()["detail"]

    def test_public_endpoint_observes_unbound_access_scope(
        self,
        tmp_path: Path,
    ) -> None:
        app = create_app(_settings(tmp_path, "fake-oidc"))
        observed: list[object] = []

        @app.get("/api/public-scope-probe")
        @public_endpoint
        async def public_scope_probe() -> dict[str, bool]:
            observed.append(current_access_scope())
            return {"unbound": current_access_scope() is None}

        with TestClient(app, base_url="http://localhost") as client:
            probe_resp = client.get("/api/public-scope-probe")
            assert probe_resp.status_code == 200
            assert probe_resp.json() == {"unbound": True}
            assert observed == [None]

            # Built-in public route remains reachable without auth.
            health_resp = client.get("/api/health")
            assert health_resp.status_code == 200

    def test_cors_headers_present_on_401_and_403_from_middleware(
        self,
        tmp_path: Path,
    ) -> None:
        origin = "http://localhost:5173"
        app = create_app(
            _settings(
                tmp_path,
                "fake-oidc",
                cors_origins=[origin],
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            resp_401 = client.get("/api/documents", headers={"Origin": origin})
            assert resp_401.status_code == 401
            assert resp_401.headers.get("access-control-allow-origin") == origin
            assert resp_401.headers.get("access-control-allow-credentials") == "true"

            bob = _auth_headers(client, "bob", Origin=origin)
            resp_403 = client.post("/api/config/unlock", headers=bob)
            assert resp_403.status_code == 403
            assert resp_403.headers.get("access-control-allow-origin") == origin
            assert resp_403.headers.get("access-control-allow-credentials") == "true"

    def test_unknown_api_path_requires_auth_before_404_and_options_passes(
        self,
        tmp_path: Path,
    ) -> None:
        origin = "http://localhost:5173"
        app = create_app(_settings(tmp_path, "fake-oidc", cors_origins=[origin]))
        with TestClient(app, base_url="http://localhost") as client:
            assert client.get("/api/does-not-exist").status_code == 401

            alice = _auth_headers(client, "alice")
            assert client.get("/api/does-not-exist", headers=alice).status_code == 404

            preflight = client.options(
                "/api/documents",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Authorization",
                },
            )
            assert preflight.status_code == 200
            assert preflight.headers.get("access-control-allow-origin") == origin


class TestFakeOidcPersonaRbacMatrix:
    def test_viewer_denied_403_on_mutations_and_allowed_on_reads(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = _full_surface_app(tmp_path, monkeypatch, "fake-oidc")
        with TestClient(app, base_url="http://localhost") as client:
            _stub_ingestion_service(app)
            bob = _auth_headers(client, "bob")

            # Exhaustive sweep across every protected route in the app.
            deferred_bodies: dict[tuple[str, str], dict[str, object]] = {
                ("POST", "/api/analyses"): {"documentId": "1"},
                ("POST", "/api/analyses/import"): {"documentId": "1", "document": {}},
            }
            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                body = deferred_bodies.get((method, path))
                kwargs = {"json": body} if body is not None else {}
                resp = client.request(method, _concrete(path), headers=bob, **kwargs)
                if perm not in VIEWER_PERMISSIONS:
                    assert resp.status_code == 403, (
                        f"viewer (bob) expected 403 on {method} {path} ({perm.key}), "
                        f"got {resp.status_code}: {resp.text}"
                    )
                    assert perm.key in resp.json()["detail"]
                else:
                    assert resp.status_code not in (401, 403), (
                        f"viewer (bob) unexpectedly denied on {method} {path} ({perm.key}): "
                        f"{resp.status_code} {resp.text}"
                    )

            # Spot-check concrete read outcomes and config `locked=True` for viewer.
            assert client.get("/api/documents", headers=bob).status_code == 200
            assert client.get("/api/documents/missing", headers=bob).status_code == 404
            assert client.get("/api/documents/analysis-overview", headers=bob).status_code == 200
            assert client.get("/api/analyses", headers=bob).status_code == 200
            assert client.get("/api/analyses/summaries", headers=bob).status_code == 200
            assert client.get("/api/analyses/missing", headers=bob).status_code == 404
            assert client.get("/api/stores", headers=bob).status_code == 200
            assert client.get("/api/stores/default", headers=bob).status_code == 200
            assert client.get("/api/mcp/server", headers=bob).status_code == 200
            assert client.post("/api/documents/doc-1/reasoning", headers=bob).status_code == 410

            ask_cfg = client.get("/api/config/ask", headers=bob)
            assert ask_cfg.status_code == 200
            assert ask_cfg.json()["locked"] is True

            mcp_cfg = client.get("/api/config/mcp", headers=bob)
            assert mcp_cfg.status_code == 200
            assert mcp_cfg.json()["locked"] is True

    def test_alice_admin_editor_succeeds_across_app_when_org_admin_settings_allowed(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = _full_surface_app(tmp_path, monkeypatch, "fake-oidc")
        with TestClient(app, base_url="http://localhost") as client:
            _stub_ingestion_service(app)
            alice = _auth_headers(client, "alice")
            bob = _auth_headers(client, "bob")

            # Alice holds every API route permission (all except mcp:read and platform:manage).
            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                resp = client.request(method, _concrete(path), headers=alice)
                assert resp.status_code not in (401, 403), (
                    f"alice expected allowed on {method} {path} ({perm.key}), "
                    f"got {resp.status_code}: {resp.text}"
                )

            # End-to-end document write/read/export/delete flow: alice writes, bob reads, bob cannot delete.
            uploaded = client.post(
                "/api/documents/upload",
                headers=alice,
                files={"file": ("sample.pdf", _MINIMAL_PDF, "application/pdf")},
            )
            assert uploaded.status_code == 200, uploaded.text
            doc_id = uploaded.json()["id"]
            assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 200
            assert client.get(f"/api/documents/{doc_id}/export", headers=bob).status_code == 200
            assert client.delete(f"/api/documents/{doc_id}", headers=bob).status_code == 403
            assert client.delete(f"/api/documents/{doc_id}", headers=alice).status_code == 204

            # Settings & stores are unlocked and writable for alice.
            assert client.get("/api/config/ask", headers=alice).json()["locked"] is False
            assert client.get("/api/config/mcp", headers=alice).json()["locked"] is False
            assert client.post("/api/config/unlock", headers=alice).status_code == 204

            created = client.post("/api/stores", headers=alice, json=_VALID_STORE_BODY)
            assert created.status_code == 201, created.text
            assert client.delete("/api/stores/rbac-test-store", headers=alice).status_code == 204

    def test_settings_require_superadmin_blocks_alice_on_admin_writes_and_allows_dana(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = _full_surface_app(
            tmp_path,
            monkeypatch,
            "fake-oidc",
            oidc_settings_require_superadmin=True,
        )
        with TestClient(app, base_url="http://localhost") as client:
            _stub_ingestion_service(app)
            alice = _auth_headers(client, "alice")
            dana = _auth_headers(client, "dana")

            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                alice_resp = client.request(method, _concrete(path), headers=alice)
                if perm in (
                    Permission(Resource.SETTINGS, Action.MANAGE),
                    Permission(Resource.STORE, Action.MANAGE),
                ):
                    assert alice_resp.status_code == 403, (
                        f"alice expected 403 on {method} {path} when superadmin required, "
                        f"got {alice_resp.status_code}"
                    )
                else:
                    assert alice_resp.status_code not in (401, 403), (
                        f"alice unexpectedly denied on {method} {path} ({perm.key}): "
                        f"{alice_resp.status_code}"
                    )

                dana_resp = client.request(method, _concrete(path), headers=dana)
                assert dana_resp.status_code not in (401, 403), (
                    f"dana (superadmin) unexpectedly denied on {method} {path} ({perm.key}): "
                    f"{dana_resp.status_code}"
                )

            assert client.get("/api/config/ask", headers=alice).json()["locked"] is True
            assert client.get("/api/config/mcp", headers=alice).json()["locked"] is True

            assert client.get("/api/config/ask", headers=dana).json()["locked"] is False
            assert client.get("/api/config/mcp", headers=dana).json()["locked"] is False
            assert client.post("/api/config/unlock", headers=dana).status_code == 204

            created = client.post("/api/stores", headers=dana, json=_VALID_STORE_BODY)
            assert created.status_code == 201, created.text
            assert client.delete("/api/stores/rbac-test-store", headers=dana).status_code == 204

    def test_retired_reasoning_route_enforces_document_read_for_role_without_permission(
        self,
        tmp_path: Path,
    ) -> None:
        app = create_app(
            _settings(
                tmp_path,
                "fake-oidc",
                oidc_role_map={"viewer": "unmapped"},
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            unmapped_caller = _auth_headers(client, "bob")
            resp = client.post("/api/documents/doc-1/reasoning", headers=unmapped_caller)
            assert resp.status_code == 403
            assert Permission(Resource.DOCUMENT, Action.READ).key in resp.json()["detail"]


class TestDisabledAndHuggingFaceRegressions:
    def test_disabled_mode_without_admin_token_stays_completely_open(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = _full_surface_app(tmp_path, monkeypatch, "disabled")
        with TestClient(app, base_url="http://localhost") as client:
            _stub_ingestion_service(app)
            for method, path in EXPECTED_ROUTE_PERMISSIONS:
                resp = client.request(method, _concrete(path))
                assert resp.status_code not in (401, 403), (
                    f"disabled mode unexpectedly denied {method} {path}: {resp.status_code}"
                )

            assert client.get("/api/config/ask").json()["locked"] is False
            assert client.get("/api/config/mcp").json()["locked"] is False
            assert client.post("/api/config/unlock").status_code == 204
            assert client.post("/api/documents/doc-1/reasoning").status_code == 410

            created = client.post("/api/stores", json=_VALID_STORE_BODY)
            assert created.status_code == 201
            assert client.delete("/api/stores/rbac-test-store").status_code == 204

    def test_disabled_mode_with_admin_token_locks_only_admin_writes_with_401(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        token = "local-admin-secret"
        app = _full_surface_app(tmp_path, monkeypatch, "disabled", admin_token=token)
        with TestClient(app, base_url="http://localhost") as client:
            _stub_ingestion_service(app)
            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                resp = client.request(method, _concrete(path))
                if perm in ADMIN_WRITE_PERMISSIONS:
                    assert resp.status_code == 401, (
                        f"expected 401 on {method} {path} without admin token, got {resp.status_code}"
                    )
                    assert "www-authenticate" not in resp.headers
                else:
                    assert resp.status_code not in (401, 403), (
                        f"non-admin route {method} {path} unexpectedly denied: {resp.status_code}"
                    )

            assert client.post("/api/documents/doc-1/reasoning").status_code == 410

            locked_ask = client.get("/api/config/ask").json()
            locked_mcp = client.get("/api/config/mcp").json()
            assert (locked_ask["locked"], locked_ask["readOnly"]) == (True, True)
            assert (locked_mcp["locked"], locked_mcp["readOnly"]) == (True, True)

            admin_headers = {"X-Admin-Token": token}
            unlocked_ask = client.get("/api/config/ask", headers=admin_headers).json()
            unlocked_mcp = client.get("/api/config/mcp", headers=admin_headers).json()
            assert (unlocked_ask["locked"], unlocked_ask["readOnly"]) == (False, False)
            assert (unlocked_mcp["locked"], unlocked_mcp["readOnly"]) == (False, False)
            assert client.post("/api/config/unlock", headers=admin_headers).status_code == 204

            created = client.post("/api/stores", headers=admin_headers, json=_VALID_STORE_BODY)
            assert created.status_code == 201
            assert (
                client.delete("/api/stores/rbac-test-store", headers=admin_headers).status_code
                == 204
            )

    def test_huggingface_read_only_blocks_admin_writes_with_403_in_disabled_and_oidc_modes(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        token = "hf-ignored-admin-token"
        disabled_hf = _full_surface_app(
            tmp_path,
            monkeypatch,
            "disabled",
            deployment_mode="huggingface",
            admin_token=token,
        )
        with TestClient(disabled_hf, base_url="http://localhost") as client:
            _stub_ingestion_service(disabled_hf)
            headers = {"X-Admin-Token": token}
            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                resp = client.request(method, _concrete(path), headers=headers)
                if perm == Permission(Resource.SETTINGS, Action.MANAGE):
                    assert resp.status_code == 403, f"{method} {path} -> {resp.status_code}"
                    assert resp.json()["detail"] == SETTINGS_READ_ONLY_MESSAGE
                elif perm == Permission(Resource.STORE, Action.MANAGE):
                    assert resp.status_code == 403, f"{method} {path} -> {resp.status_code}"
                    assert resp.json()["detail"] == STORES_READ_ONLY_MESSAGE
                else:
                    assert resp.status_code not in (401, 403), (
                        f"non-admin route {method} {path} denied in huggingface mode: "
                        f"{resp.status_code}"
                    )

            assert client.get("/api/config/ask", headers=headers).json()["readOnly"] is True
            assert client.get("/api/config/mcp", headers=headers).json()["readOnly"] is True
            assert client.post("/api/documents/doc-1/reasoning").status_code == 410

        oidc_hf = _full_surface_app(
            tmp_path,
            monkeypatch,
            "fake-oidc",
            deployment_mode="huggingface",
        )
        with TestClient(oidc_hf, base_url="http://localhost") as client:
            dana = _auth_headers(client, "dana")
            assert client.post("/api/config/unlock", headers=dana).status_code == 403
            store_resp = client.post("/api/stores", headers=dana, json=_VALID_STORE_BODY)
            assert store_resp.status_code == 403
            assert store_resp.json()["detail"] == STORES_READ_ONLY_MESSAGE
            assert client.get("/api/documents", headers=dana).status_code == 200
            assert client.post("/api/documents/doc-1/reasoning", headers=dana).status_code == 410
