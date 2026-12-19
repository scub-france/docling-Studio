"""Every `/api` route requires an authenticated principal unless allow-listed.

The route table is enumerated from the real app (`main.create_app`), after the
lifespan has mounted its conditional routers, so a route added tomorrow is
covered without touching this file: it must answer 401 without a token in
`fake-oidc` mode, or be marked `api.deps.public_endpoint` on purpose (and
added to `ALLOW_LIST` below).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

import bootstrap.factories as factories_module
import persistence.database as db_module
from api.deps import is_public_endpoint
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastapi import FastAPI


@pytest.fixture(autouse=True)
def _isolated_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "auth_enforcement.db"))
    yield


def _settings(tmp_path: Path, auth_mode: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
        "auth_mode": auth_mode,
        "rate_limit_rpm": 0,
        "db_path": str(tmp_path / "auth_enforcement.db"),
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


_PARAM = re.compile(r"{([^}:]+)(?::[^}]+)?}")


def _concrete(path: str) -> str:
    """Fill every path parameter with a value every converter accepts."""
    return _PARAM.sub("1", path)


ALLOW_LIST = {
    "/api/health",
    "/api/auth/config",
    "/api/fake-oidc/.well-known/openid-configuration",
    "/api/fake-oidc/jwks",
    "/api/fake-oidc/personas",
    "/api/fake-oidc/authorize",
    "/api/fake-oidc/token",
    # Self-authenticating: checks the access token it was handed (OIDC userinfo).
    "/api/fake-oidc/userinfo",
    "/api/fake-oidc/logout",
}
_SELF_AUTHENTICATING = {"/api/fake-oidc/userinfo"}


def _api_endpoints(app: FastAPI) -> list[tuple[str, str, bool]]:
    """(method, effective path, public?) for every FastAPI route, included routers flattened."""
    endpoints: list[tuple[str, str, bool]] = []
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(ctx.original_route, APIRoute):
            continue
        public = is_public_endpoint(ctx.endpoint)
        for method in sorted((ctx.methods or set()) - {"HEAD", "OPTIONS"}):
            endpoints.append((method, ctx.path, public))
    return endpoints


def _raw_route_paths(app: FastAPI) -> list[str]:
    return [
        ctx.path or ""
        for ctx in iter_route_contexts(app.routes)
        if not isinstance(ctx.original_route, APIRoute)
    ]


def _token(client: TestClient, persona: str = "alice") -> str:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


class TestOidcModeEnforcesAuthentication:
    def test_every_route_rejects_missing_token_except_allow_list(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Wire dummy ingestion URLs so the lifespan mounts the conditional
        # `ingestion_router` as well; every route in the codebase is then live.
        full_settings = _settings(
            tmp_path,
            "fake-oidc",
            embedding_url="http://embedding.example.test",
            opensearch_url="http://opensearch.example.test",
        )
        monkeypatch.setattr(factories_module, "settings", full_settings)
        app = create_app(full_settings)
        with TestClient(app, base_url="http://localhost") as client:
            endpoints = _api_endpoints(app)
            # Sanity: the enumeration sees the whole surface, lifespan routers included.
            assert len(endpoints) > 55
            paths = {path for _, path, _ in endpoints}
            assert "/api/documents/{doc_id}/preview" in paths
            assert "/api/ingestion/status" in paths
            assert "/api/ingestion/search" in paths
            assert "/api/fake-oidc/token" in paths

            unexpected: list[str] = []
            for method, path, public in endpoints:
                resp = client.request(method, _concrete(path))
                if public:
                    if path in _SELF_AUTHENTICATING:
                        continue
                    assert resp.status_code != 401, f"{method} {path} is allow-listed"
                    continue
                if resp.status_code != 401:
                    unexpected.append(f"{method} {path} -> {resp.status_code}")
                else:
                    assert resp.headers.get("www-authenticate") == "Bearer"
            assert unexpected == [], "routes reachable without a token:\n" + "\n".join(unexpected)

    def test_cors_preflight_for_bearer_and_range_succeeds_without_token(
        self, tmp_path: Path
    ) -> None:
        cfg = _settings(
            tmp_path,
            "fake-oidc",
            cors_origins=["http://localhost:5173"],
        )
        app = create_app(cfg)
        with TestClient(app, base_url="http://localhost") as client:
            resp = client.options(
                "/api/documents/doc-1/export",
                headers={
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Authorization,Range",
                },
            )
            assert resp.status_code == 200
            allowed = resp.headers.get("access-control-allow-headers", "").lower()
            assert "authorization" in allowed
            assert "range" in allowed

    def test_allow_list_is_exactly_the_documented_set(self, tmp_path: Path) -> None:
        app = create_app(_settings(tmp_path, "fake-oidc"))
        with TestClient(app, base_url="http://localhost"):
            public = {path for _, path, public in _api_endpoints(app) if public}
        assert public == ALLOW_LIST

    def test_oidc_mode_allow_list_has_no_fake_provider(self, tmp_path: Path) -> None:
        app = create_app(
            _settings(
                tmp_path,
                "oidc",
                oidc_issuer_url="https://sso.example.test/oauth2",
                oidc_client_id="studio",
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            public = {path for _, path, public in _api_endpoints(app) if public}
            assert public == {"/api/health", "/api/auth/config"}
            assert client.get("/api/documents").status_code == 401
            assert client.get("/api/health").status_code == 200

    def test_no_raw_starlette_route_under_api(self, tmp_path: Path) -> None:
        """A plain Starlette route would bypass the FastAPI-level dependency."""
        app = create_app(_settings(tmp_path, "fake-oidc"))
        with TestClient(app, base_url="http://localhost"):
            raw = _raw_route_paths(app)
        assert raw, "expected FastAPI's /docs and /openapi.json routes"
        assert not [path for path in raw if path.startswith("/api")]

    def test_invalid_token_is_rejected(self, tmp_path: Path) -> None:
        app = create_app(_settings(tmp_path, "fake-oidc"))
        with TestClient(app, base_url="http://localhost") as client:
            resp = client.get("/api/documents", headers={"Authorization": "Bearer nope"})
            assert resp.status_code == 401
            assert resp.headers.get("www-authenticate") == "Bearer"

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("GET", "/api/auth/me"),
            ("GET", "/api/documents"),
            ("GET", "/api/analyses"),
            ("GET", "/api/analyses/summaries"),
            ("GET", "/api/stores"),
            ("GET", "/api/mcp/server"),
        ],
    )
    def test_valid_fake_oidc_token_is_accepted(
        self, tmp_path: Path, method: str, path: str
    ) -> None:
        app = create_app(_settings(tmp_path, "fake-oidc"))
        with TestClient(app, base_url="http://localhost") as client:
            headers = {"Authorization": f"Bearer {_token(client)}"}
            resp = client.request(
                method, path, headers=headers, json={} if method == "POST" else None
            )
            assert resp.status_code == 200, resp.text

    def test_document_lifecycle_with_token(self, tmp_path: Path) -> None:
        app = create_app(_settings(tmp_path, "fake-oidc"))
        with TestClient(app, base_url="http://localhost") as client:
            headers = {"Authorization": f"Bearer {_token(client)}"}
            missing = client.get("/api/documents/does-not-exist", headers=headers)
            assert missing.status_code == 404
            assert client.get("/api/documents/does-not-exist").status_code == 401

    def test_lifespan_ingestion_router_requires_token(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Routers included dynamically inside `_app_lifespan` still inherit the guard."""
        import bootstrap.factories as factories

        patched = _settings(
            tmp_path,
            "fake-oidc",
            embedding_url="http://127.0.0.1:9",
            opensearch_url="http://127.0.0.1:9",
        )
        monkeypatch.setattr(factories, "settings", patched)
        app = create_app(patched)
        with TestClient(app, base_url="http://localhost") as client:
            endpoints = _api_endpoints(app)
            ingestion = [(m, p) for m, p, _ in endpoints if p.startswith("/api/ingestion")]
            assert {p for _, p in ingestion} == {
                "/api/ingestion/status",
                "/api/ingestion/search",
                "/api/ingestion/{analysis_id}",
                "/api/ingestion/{doc_id}",
            }
            for method, path in ingestion:
                resp = client.request(method, _concrete(path))
                assert resp.status_code == 401, f"{method} {path} -> {resp.status_code}"

    def test_mcp_is_independent_of_api_guard(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`/mcp` is a Starlette route outside FastAPI's `/api/*` dependency."""
        import bootstrap.mcp_mount as mcp_mount

        open_mcp = _settings(
            tmp_path,
            "fake-oidc",
            mcp_enabled=True,
            mcp_allowed_hosts=["localhost", "localhost:*"],
        )
        monkeypatch.setattr(mcp_mount, "settings", open_mcp)
        app_open_mcp = create_app(open_mcp)
        with TestClient(app_open_mcp, base_url="http://localhost") as client:
            mcp_resp = client.post(
                "/mcp",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "0"},
                    },
                },
            )
            assert mcp_resp.status_code == 200
            assert client.get("/api/documents").status_code == 401


class TestDisabledModeStaysOpen:
    def test_no_route_requires_a_token(self, tmp_path: Path) -> None:
        app = create_app(_settings(tmp_path, "disabled"))
        with TestClient(app, base_url="http://localhost") as client:
            endpoints = _api_endpoints(app)
            assert len(endpoints) > 50
            denied = [
                f"{method} {path} -> {resp.status_code}"
                for method, path, _ in endpoints
                if (resp := client.request(method, _concrete(path))).status_code in (401, 403)
            ]
            assert denied == []
            assert client.get("/api/documents").status_code == 200
            assert client.get("/api/auth/me").json()["userId"] == "system"
