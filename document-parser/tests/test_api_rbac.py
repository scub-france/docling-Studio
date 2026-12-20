"""Route-coverage contract and end-to-end RBAC matrix tests for all `/api/*` routers.

Verifies three invariants:
1. Every live FastAPI `APIRoute` mounted by `main.create_app(...)` (including the
   conditionally mounted `ingestion_router` and `fake-oidc` router) is classified
   as `@public_endpoint`, `@authenticated_only_endpoint`, or declares an explicit
   `RequirePermission(Permission.<...>)` dependency matching the canonical mapping.
2. In `AUTH_MODE=fake-oidc`, `bob` (`viewer`), `alice` (`admin`, `editor`), and
   `dana` (`superadmin`) receive exact RBAC allow/deny responses across the full
   route surface, including `OIDC_SETTINGS_REQUIRE_SUPERADMIN=true` and role maps.
3. `AUTH_MODE=disabled` (with and without `ADMIN_TOKEN`) and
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
from api.deps import (
    get_required_permission,
    is_authenticated_only_endpoint,
    is_public_endpoint,
)
from domain.authorization import (
    ADMIN_WRITE_PERMISSIONS,
    SETTINGS_READ_ONLY_MESSAGE,
    STORES_READ_ONLY_MESSAGE,
    VIEWER_PERMISSIONS,
    Permission,
)
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI
    from fastapi.dependencies.models import Dependant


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


def _collect_route_permissions(route: APIRoute) -> list[Permission]:
    """Walk `route.dependant` and `route.dependencies` collecting required permissions."""
    found: list[Permission] = []
    seen: set[int] = set()

    def _walk(dependant: Dependant) -> None:
        if id(dependant) in seen:
            return
        seen.add(id(dependant))
        perm = get_required_permission(dependant.call)
        if perm is not None and perm not in found:
            found.append(perm)
        for sub in dependant.dependencies:
            _walk(sub)

    _walk(route.dependant)
    for dep in route.dependencies:
        perm = get_required_permission(dep)
        if perm is not None and perm not in found:
            found.append(perm)
    return found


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
    # api/documents.py
    ("POST", "/api/documents/upload"): Permission.DOCUMENT_WRITE,
    ("GET", "/api/documents"): Permission.DOCUMENT_READ,
    ("GET", "/api/documents/{doc_id}"): Permission.DOCUMENT_READ,
    ("DELETE", "/api/documents/{doc_id}"): Permission.DOCUMENT_DELETE,
    ("GET", "/api/documents/{doc_id}/export"): Permission.DOCUMENT_EXPORT,
    ("GET", "/api/documents/{doc_id}/preview"): Permission.DOCUMENT_READ,
    ("GET", "/api/documents/{doc_id}/pages"): Permission.DOCUMENT_READ,
    # api/library.py
    ("GET", "/api/documents/analysis-overview"): Permission.DOCUMENT_READ,
    ("PUT", "/api/documents/{doc_id}/current-analysis"): Permission.DOCUMENT_WRITE,
    # api/sample_document.py
    ("GET", "/api/sample-document"): Permission.DOCUMENT_READ,
    ("GET", "/api/sample-document/thumbnail"): Permission.DOCUMENT_READ,
    ("POST", "/api/sample-document"): Permission.DOCUMENT_WRITE,
    # api/analyses.py
    ("POST", "/api/analyses"): Permission.ANALYSIS_RUN,
    ("POST", "/api/analyses/import"): Permission.ANALYSIS_IMPORT,
    ("GET", "/api/analyses"): Permission.ANALYSIS_READ,
    ("GET", "/api/analyses/summaries"): Permission.ANALYSIS_READ,
    ("GET", "/api/analyses/{analysis_id}"): Permission.ANALYSIS_READ,
    ("POST", "/api/analyses/{analysis_id}/reproduce"): Permission.ANALYSIS_RUN,
    ("POST", "/api/analyses/{analysis_id}/rechunk"): Permission.CHUNK_WRITE,
    ("PATCH", "/api/analyses/{analysis_id}/chunks/{chunk_index}"): Permission.CHUNK_WRITE,
    ("DELETE", "/api/analyses/{analysis_id}/chunks/{chunk_index}"): Permission.CHUNK_WRITE,
    ("DELETE", "/api/analyses/{analysis_id}"): Permission.ANALYSIS_DELETE,
    # api/analysis_edits.py
    ("GET", "/api/documents/{doc_id}/analysis-editor"): Permission.ANALYSIS_READ,
    ("POST", "/api/documents/{doc_id}/analysis-edits/preview"): Permission.ANALYSIS_EDIT,
    ("GET", "/api/documents/{doc_id}/analysis-edits/history"): Permission.ANALYSIS_READ,
    (
        "PATCH",
        "/api/documents/{doc_id}/analysis-edits/history/{sequence}",
    ): Permission.ANALYSIS_EDIT,
    ("POST", "/api/documents/{doc_id}/analysis-edits"): Permission.ANALYSIS_EDIT,
    # api/page_reviews.py
    ("GET", "/api/analyses/{analysis_id}/page-reviews"): Permission.ANALYSIS_READ,
    ("PUT", "/api/analyses/{analysis_id}/page-reviews/{page_number}"): Permission.PAGE_REVIEW_WRITE,
    (
        "DELETE",
        "/api/analyses/{analysis_id}/page-reviews/{page_number}",
    ): Permission.PAGE_REVIEW_WRITE,
    # api/ask.py
    ("POST", "/api/analyses/{analysis_id}/ask"): Permission.ASK_USE,
    ("GET", "/api/analyses/{analysis_id}/ask/thread"): Permission.ASK_READ,
    ("DELETE", "/api/analyses/{analysis_id}/ask/thread"): Permission.ASK_CLEAR,
    ("POST", "/api/documents/{document_id}/reasoning"): Permission.ASK_USE,
    # api/document_versions.py
    ("GET", "/api/documents/{doc_id}/versions"): Permission.VERSION_READ,
    ("POST", "/api/documents/{doc_id}/versions/{version_id}/restore"): Permission.VERSION_RESTORE,
    # api/document_chunks.py
    ("GET", "/api/documents/{doc_id}/chunks"): Permission.ANALYSIS_READ,
    ("POST", "/api/documents/{doc_id}/chunks"): Permission.CHUNK_WRITE,
    ("PATCH", "/api/documents/{doc_id}/chunks/{chunk_id}"): Permission.CHUNK_WRITE,
    ("DELETE", "/api/documents/{doc_id}/chunks/{chunk_id}"): Permission.CHUNK_WRITE,
    ("POST", "/api/documents/{doc_id}/chunks/{chunk_id}/split"): Permission.CHUNK_WRITE,
    ("POST", "/api/documents/{doc_id}/chunks/merge"): Permission.CHUNK_WRITE,
    ("POST", "/api/documents/{doc_id}/rechunk"): Permission.CHUNK_WRITE,
    ("GET", "/api/documents/{doc_id}/tree"): Permission.ANALYSIS_READ,
    ("GET", "/api/documents/{doc_id}/diff"): Permission.ANALYSIS_READ,
    ("POST", "/api/documents/{doc_id}/chunks/push"): Permission.INGESTION_RUN,
    ("GET", "/api/documents/{doc_id}/chunks/pushes"): Permission.ANALYSIS_READ,
    # api/graph.py
    ("GET", "/api/documents/{doc_id}/graph"): Permission.DOCUMENT_READ,
    # api/ingestion.py
    ("POST", "/api/ingestion/{analysis_id}"): Permission.INGESTION_RUN,
    ("DELETE", "/api/ingestion/{doc_id}"): Permission.INGESTION_RUN,
    ("GET", "/api/ingestion/status"): Permission.ANALYSIS_READ,
    ("GET", "/api/ingestion/search"): Permission.SEARCH_READ,
    # api/stores.py
    ("GET", "/api/stores"): Permission.STORE_READ,
    ("POST", "/api/stores"): Permission.STORE_MANAGE,
    ("GET", "/api/stores/{slug}"): Permission.STORE_READ,
    ("PATCH", "/api/stores/{slug}"): Permission.STORE_MANAGE,
    ("POST", "/api/stores/{slug}/test-connection"): Permission.STORE_MANAGE,
    ("DELETE", "/api/stores/{slug}"): Permission.STORE_MANAGE,
    ("GET", "/api/stores/{slug}/documents"): Permission.STORE_READ,
    ("DELETE", "/api/stores/{slug}/documents/{doc_id}"): Permission.STORE_MANAGE,
    # api/config.py
    ("POST", "/api/config/unlock"): Permission.SETTINGS_WRITE,
    ("GET", "/api/config/ask"): Permission.SETTINGS_READ,
    ("PUT", "/api/config/ask"): Permission.SETTINGS_WRITE,
    ("DELETE", "/api/config/ask"): Permission.SETTINGS_WRITE,
    ("POST", "/api/config/ask/test"): Permission.SETTINGS_WRITE,
    ("POST", "/api/config/ask/test-key"): Permission.SETTINGS_WRITE,
    ("POST", "/api/config/ask/pull"): Permission.SETTINGS_WRITE,
    ("GET", "/api/config/mcp"): Permission.SETTINGS_READ,
    ("PUT", "/api/config/mcp"): Permission.SETTINGS_WRITE,
    ("DELETE", "/api/config/mcp"): Permission.SETTINGS_WRITE,
    # api/mcp.py
    ("GET", "/api/mcp/server"): Permission.SETTINGS_READ,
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
    def test_every_live_api_route_declares_public_auth_only_or_permission(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = _full_surface_app(tmp_path, monkeypatch, "fake-oidc")
        with TestClient(app, base_url="http://localhost"):
            public_routes: set[tuple[str, str]] = set()
            auth_only_routes: set[tuple[str, str]] = set()
            permission_routes: dict[tuple[str, str], Permission] = {}
            unclassified: list[str] = []
            ambiguous: list[str] = []

            for method, path, route in _iter_api_routes(app):
                key = (method, path)
                is_pub = is_public_endpoint(route.endpoint)
                is_auth_only = is_authenticated_only_endpoint(route.endpoint)
                perms = _collect_route_permissions(route)

                classifications = int(is_pub) + int(is_auth_only) + int(bool(perms))
                if classifications == 0:
                    unclassified.append(f"{method} {path}")
                elif classifications > 1 or len(perms) > 1:
                    ambiguous.append(
                        f"{method} {path} (public={is_pub}, auth_only={is_auth_only}, perms={perms})"
                    )
                elif is_pub:
                    public_routes.add(key)
                elif is_auth_only:
                    auth_only_routes.add(key)
                else:
                    permission_routes[key] = perms[0]

            assert unclassified == [], "Unclassified API routes:\n" + "\n".join(unclassified)
            assert ambiguous == [], "Ambiguously classified API routes:\n" + "\n".join(ambiguous)
            assert public_routes == EXPECTED_PUBLIC_ROUTES
            assert auth_only_routes == EXPECTED_AUTHENTICATED_ONLY_ROUTES
            assert permission_routes == EXPECTED_ROUTE_PERMISSIONS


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
            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                resp = client.request(method, _concrete(path), headers=bob)
                if perm not in VIEWER_PERMISSIONS:
                    assert resp.status_code == 403, (
                        f"viewer (bob) expected 403 on {method} {path} ({perm.value}), "
                        f"got {resp.status_code}: {resp.text}"
                    )
                    assert perm.value in resp.json()["detail"]
                else:
                    assert resp.status_code not in (401, 403), (
                        f"viewer (bob) unexpectedly denied on {method} {path} ({perm.value}): "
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

            # Alice holds every API route permission (all except MCP_USE and PLATFORM_ADMIN).
            for (method, path), perm in EXPECTED_ROUTE_PERMISSIONS.items():
                resp = client.request(method, _concrete(path), headers=alice)
                assert resp.status_code not in (401, 403), (
                    f"alice expected allowed on {method} {path} ({perm.value}), "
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
                if perm in (Permission.SETTINGS_WRITE, Permission.STORE_MANAGE):
                    assert alice_resp.status_code == 403, (
                        f"alice expected 403 on {method} {path} when superadmin required, "
                        f"got {alice_resp.status_code}"
                    )
                else:
                    assert alice_resp.status_code not in (401, 403), (
                        f"alice unexpectedly denied on {method} {path} ({perm.value}): "
                        f"{alice_resp.status_code}"
                    )

                dana_resp = client.request(method, _concrete(path), headers=dana)
                assert dana_resp.status_code not in (401, 403), (
                    f"dana (superadmin) unexpectedly denied on {method} {path} ({perm.value}): "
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

    def test_retired_reasoning_route_enforces_ask_use_for_role_without_ask_permission(
        self,
        tmp_path: Path,
    ) -> None:
        app = create_app(
            _settings(
                tmp_path,
                "fake-oidc",
                oidc_role_map={"viewer": "mcp"},
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            mcp_caller = _auth_headers(client, "bob")
            resp = client.post("/api/documents/doc-1/reasoning", headers=mcp_caller)
            assert resp.status_code == 403
            assert Permission.ASK_USE.value in resp.json()["detail"]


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
                if perm is Permission.SETTINGS_WRITE:
                    assert resp.status_code == 403, f"{method} {path} -> {resp.status_code}"
                    assert resp.json()["detail"] == SETTINGS_READ_ONLY_MESSAGE
                elif perm is Permission.STORE_MANAGE:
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
