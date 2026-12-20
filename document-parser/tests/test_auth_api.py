"""Integration and unit tests for `/api/auth/*`, `/api/fake-oidc/*`, and auth `deps`."""

from __future__ import annotations

import base64
import hashlib
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import router as auth_router
from api.deps import is_authenticated_only_endpoint
from api.errors import install_error_handlers
from domain.authorization import (
    ADMIN_WRITE_PERMISSIONS,
    ALL_PERMISSIONS,
    EDITOR_PERMISSIONS,
    VIEWER_PERMISSIONS,
    Action,
    Permission,
    Resource,
)
from domain.identity import (
    AuthenticationError,
    MissingOrganizationError,
    Principal,
    RequestCredentials,
)
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.settings import Settings
from main import create_app
from tests.app_state import wire_state

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def isolated_db_path(tmp_path: Path) -> str:
    return str(tmp_path / "auth_test.db")


def _pkce_pair(verifier: str = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") -> tuple[str, str]:
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def _boot_settings(db_path: str, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
        "db_path": db_path,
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


class _StubHeaderAuthenticator:
    def __init__(self) -> None:
        self.received_credentials: list[RequestCredentials] = []

    async def authenticate(self, credentials: RequestCredentials) -> Principal:
        self.received_credentials.append(credentials)
        user = credentials.header("x-forwarded-user")
        org = credentials.header("x-forwarded-org")
        if not user:
            raise AuthenticationError("Missing X-Forwarded-User header")
        if not org:
            raise MissingOrganizationError("Missing X-Forwarded-Org header")
        return Principal(user_id=user, org_id=org, roles=frozenset({"reader"}))


class TestDisabledAuthMode:
    def test_config_me_health_and_fake_oidc_not_mounted(self, isolated_db_path: str) -> None:
        app = create_app(_boot_settings(isolated_db_path, auth_mode="disabled"))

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
                "permissions": sorted(p.key for p in ALL_PERMISSIONS),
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
        install_error_handlers(app)
        app.include_router(auth_router)
        wire_state(app)

        with TestClient(app, base_url="http://localhost") as client:
            assert client.get("/api/auth/config").json()["mode"] == "disabled"
            assert client.get("/api/auth/me").json() == {
                "userId": "system",
                "orgId": "default",
                "roles": [],
                "permissions": sorted(p.key for p in ALL_PERMISSIONS),
                "email": None,
                "displayName": None,
                "issuer": None,
            }


class TestFakeOidcEndToEnd:
    @pytest.mark.parametrize(
        ("org_id_claim", "roles_claim"),
        [
            ("", ""),
            ("urn:example:org:id", "urn:example:project:roles"),
        ],
    )
    def test_dev_persona_grant_verifies_via_shared_jwks_keypair(
        self, isolated_db_path: str, org_id_claim: str, roles_claim: str
    ) -> None:
        app = create_app(
            _boot_settings(
                isolated_db_path,
                auth_mode="fake-oidc",
                oidc_org_id_claim=org_id_claim,
                oidc_roles_claim=roles_claim,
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
            expected_admin_perms = sorted(
                p.key
                for p in (
                    EDITOR_PERMISSIONS
                    | {
                        Permission(Resource.ORG, Action.MANAGE),
                        Permission(Resource.SETTINGS, Action.MANAGE),
                        Permission(Resource.STORE, Action.MANAGE),
                    }
                )
            )
            assert me_resp.status_code == 200
            assert me_resp.json() == {
                "userId": "usr_alice",
                "orgId": "org-alpha",
                "roles": ["admin", "editor"],
                "permissions": expected_admin_perms,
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

    def test_pkce_authorization_code_and_cross_port_token_verification(
        self, isolated_db_path: str
    ) -> None:
        app = create_app(_boot_settings(isolated_db_path, auth_mode="fake-oidc"))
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
            assert me_resp.json()["permissions"] == sorted(p.key for p in VIEWER_PERMISSIONS)


class TestExternalOidcModeAndErrorMapping:
    def test_oidc_mode_exposes_config_and_does_not_mount_fake_oidc(
        self, isolated_db_path: str
    ) -> None:
        app = create_app(
            _boot_settings(
                isolated_db_path,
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

    def test_oidc_mode_advertises_configured_custom_scopes(self, isolated_db_path: str) -> None:
        app_with_custom = create_app(
            _boot_settings(
                isolated_db_path,
                auth_mode="oidc",
                oidc_issuer_url="https://sso.acme.example/oauth2",
                oidc_client_id="acme-studio",
                oidc_scopes=[
                    "openid",
                    "profile",
                    "email",
                    "urn:example:roles",
                    "urn:example:org",
                    "api://acme-studio/read",
                ],
            )
        )
        with TestClient(app_with_custom, base_url="http://localhost") as client:
            cfg = client.get("/api/auth/config")
            assert cfg.status_code == 200
            assert cfg.json()["scopes"] == [
                "openid",
                "profile",
                "email",
                "urn:example:roles",
                "urn:example:org",
                "api://acme-studio/read",
            ]

        app_empty_scopes = create_app(
            _boot_settings(
                isolated_db_path,
                auth_mode="oidc",
                oidc_issuer_url="https://sso.acme.example/oauth2",
                oidc_client_id="acme-studio",
                oidc_scopes=[],
            )
        )
        with TestClient(app_empty_scopes, base_url="http://localhost") as client:
            cfg = client.get("/api/auth/config")
            assert cfg.status_code == 200
            assert cfg.json()["scopes"] == ["openid", "profile", "email"]

    def test_deps_translates_authentication_and_missing_org_errors(self) -> None:
        app = FastAPI()
        install_error_handlers(app)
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

    def test_deps_supports_custom_request_authenticator_without_bearer_token(self) -> None:
        app = FastAPI()
        install_error_handlers(app)
        app.include_router(auth_router)

        authenticator = _StubHeaderAuthenticator()
        wire_state(app, request_authenticator=authenticator)
        with TestClient(app, base_url="http://localhost") as client:
            assert client.get("/api/auth/me").status_code == 401
            assert (
                client.get("/api/auth/me", headers={"X-Forwarded-User": "alice"}).status_code == 403
            )
            ok = client.get(
                "/api/auth/me",
                headers={"X-Forwarded-User": "alice", "X-Forwarded-Org": "org-proxy"},
            )
            assert ok.status_code == 200
            assert ok.json() == {
                "userId": "alice",
                "orgId": "org-proxy",
                "roles": ["reader"],
                "permissions": sorted(p.key for p in ALL_PERMISSIONS),
                "email": None,
                "displayName": None,
                "issuer": None,
            }


class TestAuthMePermissionsAndAdminPolicyUnification:
    def test_auth_me_endpoint_is_marked_authenticated_only(self) -> None:
        me_route = next(route for route in auth_router.routes if route.path == "/api/auth/me")
        assert is_authenticated_only_endpoint(me_route.endpoint)  # type: ignore[attr-defined]

    def test_disabled_mode_admin_token_and_read_only_intersect_me_permissions(
        self, isolated_db_path: str
    ) -> None:
        token = "super-secret-admin-token"
        app = create_app(_boot_settings(isolated_db_path, auth_mode="disabled", admin_token=token))
        with TestClient(app, base_url="http://localhost") as client:
            health = client.get("/api/health").json()
            assert health["settingsProtected"] is True

            locked_me = client.get("/api/auth/me")
            assert locked_me.status_code == 200
            assert locked_me.json()["permissions"] == sorted(
                p.key for p in (ALL_PERMISSIONS - ADMIN_WRITE_PERMISSIONS)
            )

            unlocked_me = client.get("/api/auth/me", headers={"X-Admin-Token": token})
            assert unlocked_me.status_code == 200
            assert unlocked_me.json()["permissions"] == sorted(p.key for p in ALL_PERMISSIONS)

            denied = client.post("/api/config/unlock")
            assert denied.status_code == 401
            assert "www-authenticate" not in denied.headers
            assert "locked" in denied.json()["detail"].lower()

            ok = client.post("/api/config/unlock", headers={"X-Admin-Token": token})
            assert ok.status_code == 204

    def test_fake_oidc_ignores_admin_token_and_enforces_rbac_roles(
        self, isolated_db_path: str
    ) -> None:
        token = "ignored-in-oidc-mode"
        app = create_app(_boot_settings(isolated_db_path, auth_mode="fake-oidc", admin_token=token))
        with TestClient(app, base_url="http://localhost") as client:
            health = client.get("/api/health").json()
            assert health["settingsProtected"] is False

            alice_jwt = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "alice"},
            ).json()["access_token"]
            bob_jwt = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "bob"},
            ).json()["access_token"]

            # OIDC admin unlocks settings and manages stores without X-Admin-Token.
            assert (
                client.post(
                    "/api/config/unlock",
                    headers={"Authorization": f"Bearer {alice_jwt}"},
                ).status_code
                == 204
            )
            assert (
                client.get(
                    "/api/config/ask",
                    headers={"Authorization": f"Bearer {alice_jwt}"},
                ).json()["locked"]
                is False
            )

            # OIDC viewer is denied with 403 even when supplying X-Admin-Token.
            bob_headers = {"Authorization": f"Bearer {bob_jwt}", "X-Admin-Token": token}
            bob_unlock = client.post("/api/config/unlock", headers=bob_headers)
            assert bob_unlock.status_code == 403
            bob_ask = client.get("/api/config/ask", headers=bob_headers)
            assert bob_ask.status_code == 200
            assert bob_ask.json()["locked"] is True
            bob_store = client.post(
                "/api/stores",
                headers=bob_headers,
                json={
                    "name": "blocked",
                    "slug": "blocked",
                    "kind": "opensearch",
                    "embedder": "bge-m3",
                    "config": {"indexName": "blocked"},
                },
            )
            assert bob_store.status_code == 403

    def test_fake_oidc_settings_require_superadmin_and_read_only(
        self, isolated_db_path: str
    ) -> None:
        app = create_app(
            _boot_settings(
                isolated_db_path,
                auth_mode="fake-oidc",
                oidc_settings_require_superadmin=True,
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            alice_jwt = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "alice"},
            ).json()["access_token"]
            dana_jwt = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "dana"},
            ).json()["access_token"]

            alice_me = client.get(
                "/api/auth/me", headers={"Authorization": f"Bearer {alice_jwt}"}
            ).json()
            assert Permission(Resource.SETTINGS, Action.MANAGE).key not in alice_me["permissions"]
            assert Permission(Resource.STORE, Action.MANAGE).key not in alice_me["permissions"]
            assert Permission(Resource.ORG, Action.MANAGE).key in alice_me["permissions"]
            assert (
                client.post(
                    "/api/config/unlock",
                    headers={"Authorization": f"Bearer {alice_jwt}"},
                ).status_code
                == 403
            )

            dana_me = client.get(
                "/api/auth/me", headers={"Authorization": f"Bearer {dana_jwt}"}
            ).json()
            assert Permission(Resource.SETTINGS, Action.MANAGE).key in dana_me["permissions"]
            assert Permission(Resource.PLATFORM, Action.MANAGE).key in dana_me["permissions"]
            assert (
                client.post(
                    "/api/config/unlock",
                    headers={"Authorization": f"Bearer {dana_jwt}"},
                ).status_code
                == 204
            )

        ro_app = create_app(
            _boot_settings(
                isolated_db_path,
                auth_mode="fake-oidc",
                deployment_mode="huggingface",
            )
        )
        with TestClient(ro_app, base_url="http://localhost") as client:
            dana_jwt = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "dana"},
            ).json()["access_token"]
            dana_me = client.get(
                "/api/auth/me", headers={"Authorization": f"Bearer {dana_jwt}"}
            ).json()
            for perm in ADMIN_WRITE_PERMISSIONS:
                assert perm.key not in dana_me["permissions"]
            store_resp = client.post(
                "/api/stores",
                headers={"Authorization": f"Bearer {dana_jwt}"},
                json={
                    "name": "ro",
                    "slug": "ro",
                    "kind": "opensearch",
                    "embedder": "bge-m3",
                    "config": {"indexName": "ro"},
                },
            )
            assert store_resp.status_code == 403
            assert store_resp.json()["detail"] == "Stores are read-only on this deployment."

    def test_fake_oidc_applies_oidc_role_map_end_to_end(self, isolated_db_path: str) -> None:
        app = create_app(
            _boot_settings(
                isolated_db_path,
                auth_mode="fake-oidc",
                oidc_role_map={"viewer": "editor"},
            )
        )
        with TestClient(app, base_url="http://localhost") as client:
            bob_jwt = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "bob"},
            ).json()["access_token"]
            bob_me = client.get(
                "/api/auth/me", headers={"Authorization": f"Bearer {bob_jwt}"}
            ).json()
            assert bob_me["roles"] == ["editor"]
            assert bob_me["permissions"] == sorted(p.key for p in EDITOR_PERMISSIONS)
