"""`MCP_AUTH_MODE=oidc` — `/mcp` as an OAuth 2.1 protected resource.

A local RSA key (the dev `FakeOidcProvider`) signs the tokens, and a tiny
ASGI identity provider serves its discovery document and JWKS to the real
`OidcJwksTokenVerifier`. Nothing leaves the process.
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from dataclasses import replace
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from starlette.routing import Route

from bootstrap.mcp_mount import build_mcp_resource_auth, describe_mcp_server, mount_mcp_server
from domain.mcp_config import validate_resource_url
from infra.auth import FakeOidcProvider, OidcJwksTokenVerifier
from infra.auth.mcp_resource import McpClaimMapper, resolve_mcp_scopes
from infra.settings import Settings
from infra.settings import settings as real_settings
from tests.app_state import wire_state

ISSUER = "https://idp.test"
RESOURCE = "https://studio.test/mcp"
AUDIENCE = "project-123"
METADATA_URL = "https://studio.test/.well-known/oauth-protected-resource"

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _idp_client(provider: FakeOidcProvider) -> httpx.AsyncClient:
    async def discovery(_request):
        return JSONResponse(provider.discovery_document(ISSUER))

    async def jwks(_request):
        return JSONResponse(provider.jwks())

    from starlette.applications import Starlette

    idp = Starlette(
        routes=[
            Route("/.well-known/openid-configuration", discovery),
            Route("/jwks", jwks),
        ]
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=idp), base_url=ISSUER)


CUSTOM_ORG_ID_CLAIM = "urn:example:org:id"
CUSTOM_ROLES_CLAIM = "urn:example:project:roles"
CUSTOM_ROLE_SCOPE = "urn:example:scope:roles"
CUSTOM_AUD_SCOPE = f"api://{AUDIENCE}/access"


@pytest.fixture
def provider() -> FakeOidcProvider:
    return FakeOidcProvider(
        issuer_url=ISSUER,
        default_audience=AUDIENCE,
        org_id_claim=CUSTOM_ORG_ID_CLAIM,
        roles_claim=CUSTOM_ROLES_CLAIM,
        roles_as_org_map=True,
    )


def _oidc_settings(**overrides) -> Settings:
    values = {
        "mcp_enabled": True,
        "mcp_allowed_hosts": ["testserver", "studio.test"],
        "mcp_auth_mode": "oidc",
        "mcp_resource_url": RESOURCE,
        "mcp_oidc_issuer_url": ISSUER,
        "mcp_oidc_audience": AUDIENCE,
        "oidc_org_id_claim": CUSTOM_ORG_ID_CLAIM,
        "oidc_roles_claim": CUSTOM_ROLES_CLAIM,
        "oidc_scopes": ["openid", "profile", "email", CUSTOM_ROLE_SCOPE, CUSTOM_AUD_SCOPE],
        "auth_mode": "disabled",
    }
    values.update(overrides)
    return replace(real_settings, **values)


def _app(provider: FakeOidcProvider, **overrides) -> FastAPI:
    settings = _oidc_settings(**overrides)
    verifier = OidcJwksTokenVerifier(
        issuer_url=settings.mcp_effective_issuer_url,
        claim_mapper=McpClaimMapper(
            org_id_claim=settings.oidc_org_id_claim,
            roles_claim=settings.oidc_roles_claim,
            role_map=settings.oidc_role_map,
            single_tenant_org_id=settings.mcp_single_tenant_org_id or None,
        ),
        audience=settings.mcp_oidc_audience or None,
        http_client=_idp_client(provider),
    )
    session = None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        assert session is not None
        async with session:
            yield

    app = FastAPI(lifespan=lifespan)
    with patch("bootstrap.mcp_mount.settings", settings):
        mounted = mount_mcp_server(
            app, token_verifier=verifier, idp_http_client=_idp_client(provider)
        )
    assert mounted is not None
    session = mounted.session
    return app


def _token(provider: FakeOidcProvider, persona: str = "alice", **claims) -> str:
    base = provider.build_persona_claims(provider.get_persona(persona), audience=AUDIENCE)
    base.update(claims)
    return provider.sign_claims(base)


def _auth(token: str) -> dict[str, str]:
    return {**HEADERS, "Authorization": f"Bearer {token}"}


def _challenge_params(response) -> str:
    header = response.headers["www-authenticate"]
    assert header.startswith("Bearer ")
    assert f'resource_metadata="{METADATA_URL}"' in header
    return header


class TestProtectedResourceMetadata:
    @pytest.mark.parametrize(
        "path",
        ["/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"],
    )
    def test_metadata_shape_without_a_token(self, provider, path):
        with TestClient(_app(provider)) as client:
            response = client.get(path)
        assert response.status_code == 200
        body = response.json()
        assert body["resource"] == RESOURCE
        assert body["authorization_servers"] == [ISSUER]
        assert body["bearer_methods_supported"] == ["header"]
        assert body["scopes_supported"][:4] == ["openid", "profile", "email", "offline_access"]
        assert CUSTOM_ROLE_SCOPE in body["scopes_supported"]
        assert CUSTOM_AUD_SCOPE in body["scopes_supported"]

    def test_resolve_mcp_scopes_defaults_inheritance_and_override(self):
        assert resolve_mcp_scopes() == ("openid", "profile", "email", "offline_access")
        assert resolve_mcp_scopes(["openid", "profile", "email", "custom:read"]) == (
            "openid",
            "profile",
            "email",
            "offline_access",
            "custom:read",
        )
        assert resolve_mcp_scopes(
            ["openid", "ignored:scope"],
            ["openid", "explicit:mcp", "explicit:mcp"],
        ) == ("openid", "explicit:mcp")

    def test_issuer_metadata_is_served_on_the_mcp_host(self, provider):
        with TestClient(_app(provider)) as client:
            response = client.get("/.well-known/oauth-authorization-server")
        assert response.status_code == 200
        body = response.json()
        assert body["issuer"] == ISSUER
        assert body["jwks_uri"].startswith(ISSUER)

    def test_unreachable_issuer_metadata_is_502(self, provider):
        def broken(_request):
            raise httpx.ConnectError("down")

        settings = _oidc_settings()
        app = FastAPI()
        down = httpx.AsyncClient(transport=httpx.MockTransport(broken))
        with patch("bootstrap.mcp_mount.settings", settings):
            mount_mcp_server(app, token_verifier=object(), idp_http_client=down)
        with TestClient(app) as client:
            assert client.get("/.well-known/oauth-authorization-server").status_code == 502


class TestChallenge:
    def test_no_token_is_401_with_resource_metadata(self, provider):
        with TestClient(_app(provider)) as client:
            response = client.post("/mcp", json=INITIALIZE, headers=HEADERS)
        assert response.status_code == 401
        header = _challenge_params(response)
        assert "error=" not in header
        assert 'scope="openid profile email' in header

    def test_challenge_ignores_the_request_host(self, provider):
        with TestClient(_app(provider), base_url="http://evil.example") as client:
            response = client.post("/mcp", json=INITIALIZE, headers=HEADERS)
        assert response.status_code == 401
        assert "evil.example" not in response.headers["www-authenticate"]
        _challenge_params(response)

    @pytest.mark.parametrize("method", ["get", "delete"])
    def test_every_method_is_guarded(self, provider, method):
        with TestClient(_app(provider)) as client:
            response = client.request(method.upper(), "/mcp", headers=HEADERS)
        assert response.status_code == 401

    def test_non_bearer_scheme_is_401(self, provider):
        with TestClient(_app(provider)) as client:
            response = client.post(
                "/mcp", json=INITIALIZE, headers={**HEADERS, "Authorization": "Basic Zm9vOmJhcg=="}
            )
        assert response.status_code == 401


class TestInvalidTokens:
    def _post(self, provider, token):
        with TestClient(_app(provider)) as client:
            return client.post("/mcp", json=INITIALIZE, headers=_auth(token))

    def _assert_invalid(self, response):
        assert response.status_code == 401
        assert 'error="invalid_token"' in _challenge_params(response)
        assert response.json()["error"] == "invalid_token"

    def test_bad_signature(self, provider):
        other = FakeOidcProvider(
            issuer_url=ISSUER,
            org_id_claim=CUSTOM_ORG_ID_CLAIM,
            roles_claim=CUSTOM_ROLES_CLAIM,
            roles_as_org_map=True,
        )  # same kid, other key
        self._assert_invalid(self._post(provider, _token(other)))

    def test_expired(self, provider):
        now = int(time.time())
        self._assert_invalid(self._post(provider, _token(provider, iat=now - 7200, exp=now - 3600)))

    def test_wrong_issuer(self, provider):
        self._assert_invalid(self._post(provider, _token(provider, iss="https://other-idp.test")))

    def test_audience_array_containing_the_expected_value_passes(self, provider):
        # Multi-audience token: `aud` is [other-client, expected audience, ...].
        token = _token(provider, aud=["client-1@project", AUDIENCE, "client-2"])
        with TestClient(_app(provider)) as client:
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(token))
        assert response.status_code == 200

    def test_audience_array_without_the_expected_value_fails(self, provider):
        self._assert_invalid(self._post(provider, _token(provider, aud=["client-1", "other"])))

    def test_wrong_audience(self, provider):
        self._assert_invalid(self._post(provider, _token(provider, aud="someone-else")))

    def test_opaque_token_is_rejected_with_a_clear_log(self, provider, caplog):
        with caplog.at_level("WARNING", logger="infra.auth.mcp_resource"):
            self._assert_invalid(self._post(provider, "opaque-access-token-abc123"))
        assert "Access Token Type: JWT" in caplog.text


class TestRoles:
    def test_missing_role_is_403_insufficient_scope(self, provider):
        app = _app(provider, mcp_required_role="admin")
        with TestClient(app) as client:
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(_token(provider, "bob")))
        assert response.status_code == 403
        assert 'error="insufficient_scope"' in _challenge_params(response)

    def test_holding_the_role_passes(self, provider):
        app = _app(provider, mcp_required_role="admin")
        with TestClient(app) as client:
            response = client.post(
                "/mcp", json=INITIALIZE, headers=_auth(_token(provider, "alice"))
            )
        assert response.status_code == 200

    def test_no_org_claim_reads_the_org_from_the_roles_claim(self, provider):
        claims = provider.build_persona_claims(provider.get_persona("bob"), audience=AUDIENCE)
        del claims[CUSTOM_ORG_ID_CLAIM]
        token = provider.sign_claims(claims)
        with TestClient(_app(provider, mcp_required_role="viewer")) as client:
            assert client.post("/mcp", json=INITIALIZE, headers=_auth(token)).status_code == 200

    def test_no_org_and_no_roles_fails_closed_with_403(self, provider):
        claims = provider.build_persona_claims(provider.get_persona("bob"), audience=AUDIENCE)
        del claims[CUSTOM_ORG_ID_CLAIM]
        del claims[CUSTOM_ROLES_CLAIM]
        token = provider.sign_claims(claims)
        with TestClient(_app(provider)) as client:
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(token))
        assert response.status_code == 403
        assert 'error="insufficient_scope"' in _challenge_params(response)
        with TestClient(_app(provider, mcp_required_role="viewer")) as client:
            assert client.post("/mcp", json=INITIALIZE, headers=_auth(token)).status_code == 403

    def test_explicit_single_tenant_override_allows_missing_org_claim(self, provider):
        claims = provider.build_persona_claims(provider.get_persona("bob"), audience=AUDIENCE)
        del claims[CUSTOM_ORG_ID_CLAIM]
        del claims[CUSTOM_ROLES_CLAIM]
        token = provider.sign_claims(claims)
        with TestClient(_app(provider, mcp_single_tenant_org_id="default")) as client:
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(token))
        assert response.status_code == 200


class TestValidToken:
    def test_initialize_reaches_the_mcp_server(self, provider):
        with TestClient(_app(provider)) as client:
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(_token(provider)))
        assert response.status_code == 200
        assert "docling-studio" in response.text

    def test_the_dns_rebinding_guard_still_applies(self, provider):
        app = _app(provider, mcp_allowed_hosts=["studio.test"])
        with TestClient(app) as client:  # Host: testserver
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(_token(provider)))
        assert response.status_code == 421

    def test_serving_gate_answers_only_after_auth(self, provider):
        app = _app(provider)
        wire_state(app, mcp_serving=False)
        with TestClient(app) as client:
            assert client.post("/mcp", json=INITIALIZE, headers=HEADERS).status_code == 401
            response = client.post("/mcp", json=INITIALIZE, headers=_auth(_token(provider)))
        assert response.status_code == 503


class TestNoneModeUnchanged:
    def test_no_auth_and_no_metadata_routes(self):
        settings = replace(
            real_settings, mcp_enabled=True, mcp_allowed_hosts=["testserver"], mcp_auth_mode="none"
        )
        session = None

        @asynccontextmanager
        async def lifespan(_app: FastAPI):
            async with session:
                yield

        app = FastAPI(lifespan=lifespan)
        with patch("bootstrap.mcp_mount.settings", settings):
            session = mount_mcp_server(app).session
        with TestClient(app) as client:
            assert client.post("/mcp", json=INITIALIZE, headers=HEADERS).status_code == 200
            assert client.get("/.well-known/oauth-protected-resource").status_code == 404

    async def test_status_reports_the_auth_mode(self):
        with patch("bootstrap.mcp_mount.settings", replace(real_settings, mcp_auth_mode="none")):
            status = await describe_mcp_server(None)
        assert status.auth_mode == "none" and status.resource_url == ""
        with patch("bootstrap.mcp_mount.settings", _oidc_settings()):
            status = await describe_mcp_server(None)
        assert status.auth_mode == "oidc" and status.resource_url == RESOURCE


class TestSettings:
    def test_oidc_requires_a_resource_url(self):
        with pytest.raises(ValueError, match="MCP_RESOURCE_URL must be set"):
            _oidc_settings(mcp_resource_url="")

    def test_oidc_requires_an_issuer(self):
        with pytest.raises(ValueError, match="MCP_OIDC_ISSUER_URL"):
            _oidc_settings(mcp_oidc_issuer_url="", oidc_issuer_url="")

    def test_issuer_falls_back_to_the_app_issuer(self):
        settings = _oidc_settings(mcp_oidc_issuer_url="", oidc_issuer_url="https://app-idp.test/")
        assert settings.mcp_effective_issuer_url == "https://app-idp.test/"
        with patch("bootstrap.mcp_mount.settings", settings):
            auth = build_mcp_resource_auth()
        assert auth.issuer_url == "https://app-idp.test"

    def test_unknown_mode_is_rejected(self):
        with pytest.raises(ValueError, match="mcp_auth_mode"):
            replace(real_settings, mcp_auth_mode="basic")

    @pytest.mark.parametrize(
        "url",
        [
            "http://studio.example.com/mcp",
            "https://studio.example.com/mcp?x=1",
            "https://studio.example.com/mcp#frag",
            "https://user:pw@studio.example.com/mcp",
            "studio.example.com/mcp",
        ],
    )
    def test_bad_resource_urls(self, url):
        assert validate_resource_url(url) is not None

    @pytest.mark.parametrize("url", ["https://studio.example.com/mcp", "http://localhost:3000/mcp"])
    def test_good_resource_urls(self, url):
        assert validate_resource_url(url) is None

    def test_env_names(self, monkeypatch):
        monkeypatch.setenv("MCP_AUTH_MODE", "OIDC")
        monkeypatch.setenv("MCP_RESOURCE_URL", RESOURCE)
        monkeypatch.setenv("MCP_OIDC_ISSUER_URL", ISSUER)
        monkeypatch.setenv("MCP_OIDC_AUDIENCE", AUDIENCE)
        monkeypatch.setenv("MCP_REQUIRED_ROLE", "mcp")
        monkeypatch.setenv("MCP_SINGLE_TENANT_ORG_ID", "  org-solo  ")
        s = Settings.from_env()
        assert (s.mcp_auth_mode, s.mcp_resource_url, s.mcp_oidc_issuer_url) == (
            "oidc",
            RESOURCE,
            ISSUER,
        )
        assert (s.mcp_oidc_audience, s.mcp_required_role, s.mcp_single_tenant_org_id) == (
            AUDIENCE,
            "mcp",
            "org-solo",
        )
