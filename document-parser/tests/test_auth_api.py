"""Integration and unit tests for `/api/auth/*`, `/api/fake-oidc/*`, and auth `deps`."""

from __future__ import annotations

import base64
import hashlib
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import jwt
import openfeature.api
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

import persistence.database as db_module
from api.auth import router as auth_router
from domain.identity import AuthenticationError, MissingOrganizationError, Principal
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app
from tests.app_state import wire_state

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def _isolated_db_and_openfeature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "auth_test.db"))
    openfeature.api.shutdown()
    yield
    openfeature.api.shutdown()


def _pkce_pair(verifier: str = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") -> tuple[str, str]:
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def _boot_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


class _StubVerifier:
    def __init__(self, outcome: Principal | Exception) -> None:
        self._outcome = outcome
        self.received_tokens: list[str | None] = []

    async def verify_token(self, token: str | None) -> Principal:
        self.received_tokens.append(token)
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


class TestDisabledAuthMode:
    def test_config_me_health_and_fake_oidc_not_mounted(self) -> None:
        app = create_app(_boot_settings(auth_mode="disabled"))

        with TestClient(app, base_url="http://localhost") as client:
            cfg = client.get("/api/auth/config")
            assert cfg.status_code == 200
            assert cfg.json() == {
                "mode": "disabled",
                "issuerUrl": None,
                "clientId": None,
                "scopes": [],
                "personas": [],
            }

            me = client.get("/api/auth/me")
            assert me.status_code == 200
            assert me.json() == {
                "userId": "system",
                "orgId": "default",
                "roles": [],
                "email": None,
                "displayName": None,
                "issuer": None,
            }

            fake_disc = client.get("/api/fake-oidc/.well-known/openid-configuration")
            assert fake_disc.status_code == 404

            health = client.get("/api/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"

    def test_unwired_bare_app_state_falls_back_to_system_default(self) -> None:
        app = FastAPI()
        app.include_router(auth_router)
        wire_state(app)

        with TestClient(app, base_url="http://localhost") as client:
            assert client.get("/api/auth/config").json()["mode"] == "disabled"
            assert client.get("/api/auth/me").json() == {
                "userId": "system",
                "orgId": "default",
                "roles": [],
                "email": None,
                "displayName": None,
                "issuer": None,
            }


class TestFakeOidcEndToEnd:
    @pytest.mark.parametrize("preset", ["standard", "zitadel"])
    def test_dev_persona_grant_verifies_via_shared_jwks_keypair(self, preset: str) -> None:
        app = create_app(
            _boot_settings(
                auth_mode="fake-oidc",
                oidc_claim_preset=preset,
                oidc_client_id="docling-studio",
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            cfg_resp = client.get("/api/auth/config")
            assert cfg_resp.status_code == 200
            cfg = cfg_resp.json()
            assert cfg["mode"] == "fake-oidc"
            assert cfg["issuerUrl"] == "/api/fake-oidc"
            assert cfg["clientId"] == "docling-studio"
            assert cfg["scopes"] == ["openid", "profile", "email"]
            assert [p["id"] for p in cfg["personas"]] == ["alice", "bob", "charlie", "dana"]

            # Missing or non-Bearer credentials -> 401 with WWW-Authenticate: Bearer
            unauth = client.get("/api/auth/me")
            assert unauth.status_code == 401
            assert unauth.headers.get("www-authenticate") == "Bearer"

            basic_auth = client.get("/api/auth/me", headers={"Authorization": "Basic dXNlcjpwYXNz"})
            assert basic_auth.status_code == 401

            # Rogue RS256 token signed by a different RSA key -> 401
            rogue_token = jwt.encode(
                {"sub": "usr_alice", "org_id": "org-alpha"},
                rsa.generate_private_key(public_exponent=65537, key_size=2048),
                algorithm="RS256",
                headers={"kid": "fake-oidc-dev-key-1"},
            )
            rogue_resp = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {rogue_token}"},
            )
            assert rogue_resp.status_code == 401

            # Mint token via mounted `/api/fake-oidc/token` -> verify on `/api/auth/me`
            tok_resp = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "alice"},
            )
            assert tok_resp.status_code == 200
            access_token = tok_resp.json()["access_token"]

            me_resp = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            assert me_resp.status_code == 200
            assert me_resp.json() == {
                "userId": "usr_alice",
                "orgId": "org-alpha",
                "roles": ["admin", "editor"],
                "email": "alice@alpha.example",
                "displayName": "Alice Admin",
                "issuer": "http://localhost/api/fake-oidc",
            }

            # Second tenant persona (`charlie` -> `org-beta`)
            charlie_tok = client.post(
                "/api/fake-oidc/token",
                data={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "charlie"},
            ).json()["access_token"]
            charlie_me = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {charlie_tok}"},
            )
            assert charlie_me.status_code == 200
            assert charlie_me.json()["orgId"] == "org-beta"
            assert charlie_me.json()["userId"] == "usr_charlie"
            assert charlie_me.json()["roles"] == ["admin"]

    def test_pkce_authorization_code_and_cross_port_token_verification(self) -> None:
        app = create_app(_boot_settings(auth_mode="fake-oidc"))
        verifier, challenge = _pkce_pair()

        with TestClient(app, base_url="http://localhost:3000") as browser_client:
            auth_resp = browser_client.get(
                "/api/fake-oidc/authorize",
                params={
                    "response_type": "code",
                    "client_id": "docling-studio",
                    "redirect_uri": "http://localhost:3000/auth/callback",
                    "state": "st-42",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "persona": "bob",
                },
                follow_redirects=False,
            )
            assert auth_resp.status_code == 302
            code = parse_qs(urlsplit(auth_resp.headers["location"]).query)["code"][0]

            tok_resp = browser_client.post(
                "/api/fake-oidc/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": "http://localhost:3000/auth/callback",
                    "client_id": "docling-studio",
                    "code_verifier": verifier,
                },
            )
            assert tok_resp.status_code == 200
            token = tok_resp.json()["access_token"]

            # Verify token minted on port 3000 against backend accessed on port 8000
            me_resp = browser_client.get(
                "http://localhost:8000/api/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert me_resp.status_code == 200
            assert me_resp.json()["userId"] == "usr_bob"
            assert me_resp.json()["orgId"] == "org-alpha"
            assert me_resp.json()["roles"] == ["viewer"]


class TestExternalOidcModeAndErrorMapping:
    def test_oidc_mode_exposes_config_and_does_not_mount_fake_oidc(self) -> None:
        app = create_app(
            _boot_settings(
                auth_mode="oidc",
                oidc_issuer_url="https://sso.acme.example/oauth2",
                oidc_client_id="acme-studio",
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            cfg = client.get("/api/auth/config")
            assert cfg.status_code == 200
            assert cfg.json() == {
                "mode": "oidc",
                "issuerUrl": "https://sso.acme.example/oauth2",
                "clientId": "acme-studio",
                "scopes": ["openid", "profile", "email"],
                "personas": [],
            }
            assert client.get("/api/fake-oidc/jwks").status_code == 404

    def test_deps_translates_authentication_and_missing_org_errors(self) -> None:
        app = FastAPI()
        app.include_router(auth_router)

        missing_org = _StubVerifier(MissingOrganizationError("Token has no org_id claim"))
        wire_state(app, token_verifier=missing_org)
        with TestClient(app, base_url="http://localhost") as client:
            resp_403 = client.get(
                "/api/auth/me",
                headers={"Authorization": "Bearer valid-jwt-without-org"},
            )
            assert resp_403.status_code == 403
            assert "org_id" in resp_403.json()["detail"]
            assert missing_org.received_tokens == ["valid-jwt-without-org"]

        bad_token = _StubVerifier(AuthenticationError("Signature verification failed"))
        wire_state(app, token_verifier=bad_token)
        with TestClient(app, base_url="http://localhost") as client:
            resp_401 = client.get(
                "/api/auth/me",
                headers={"Authorization": "Bearer tampered-jwt"},
            )
            assert resp_401.status_code == 401
            assert resp_401.headers.get("www-authenticate") == "Bearer"
            assert "Signature verification failed" in resp_401.json()["detail"]
