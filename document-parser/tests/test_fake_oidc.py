"""Integration tests for `FakeOidcProvider` and `create_fake_oidc_router`."""

from __future__ import annotations

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from fastapi import FastAPI

from infra.auth import (
    DEFAULT_DEV_KID,
    DEV_PERSONA_GRANT_TYPE,
    FakeOidcProvider,
    create_fake_oidc_router,
)

CUSTOM_ORG_ID_CLAIM = "urn:example:org:id"
CUSTOM_ROLES_CLAIM = "urn:example:project:roles"


def _pkce_pair(verifier: str = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") -> tuple[str, str]:
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    return verifier, challenge


def _create_app(provider: FakeOidcProvider | None = None) -> tuple[FastAPI, FakeOidcProvider]:
    oidc = provider if provider is not None else FakeOidcProvider()
    app = FastAPI()
    app.include_router(create_fake_oidc_router(oidc), prefix="/api/fake-oidc")
    return app, oidc


class TestFakeOidcDiscoveryJwksAndPersonas:
    async def test_discovery_jwks_and_preseeded_personas(self) -> None:
        app, provider = _create_app()
        assert provider.kid == DEFAULT_DEV_KID

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8000",
        ) as client:
            disc_resp = await client.get("/api/fake-oidc/.well-known/openid-configuration")
            assert disc_resp.status_code == 200
            disc = disc_resp.json()
            assert disc["issuer"] == "http://localhost:8000/api/fake-oidc"
            assert disc["authorization_endpoint"] == "http://localhost:8000/api/fake-oidc/authorize"
            assert disc["token_endpoint"] == "http://localhost:8000/api/fake-oidc/token"
            assert disc["userinfo_endpoint"] == "http://localhost:8000/api/fake-oidc/userinfo"
            assert disc["jwks_uri"] == "http://localhost:8000/api/fake-oidc/jwks"
            assert disc["code_challenge_methods_supported"] == ["S256"]
            assert disc["id_token_signing_alg_values_supported"] == ["RS256"]

            jwks_resp = await client.get("/api/fake-oidc/jwks")
            assert jwks_resp.status_code == 200
            jwks = jwks_resp.json()
            assert len(jwks["keys"]) == 1
            assert jwks["keys"][0]["kid"] == "fake-oidc-dev-key-1"
            assert jwks["keys"][0]["kty"] == "RSA"
            assert jwks["keys"][0]["alg"] == "RS256"
            parsed_jwk_set = jwt.PyJWKSet.from_dict(jwks)
            assert parsed_jwk_set["fake-oidc-dev-key-1"].key_id == "fake-oidc-dev-key-1"

            personas_resp = await client.get("/api/fake-oidc/personas")
            assert personas_resp.status_code == 200
            personas = personas_resp.json()["personas"]
            assert personas == [
                {
                    "id": "alice",
                    "email": "alice@alpha.example",
                    "displayName": "Alice Admin",
                    "orgId": "org-alpha",
                    "orgName": "Alpha Corp",
                    "roles": ["admin", "editor"],
                },
                {
                    "id": "bob",
                    "email": "bob@alpha.example",
                    "displayName": "Bob Viewer",
                    "orgId": "org-alpha",
                    "orgName": "Alpha Corp",
                    "roles": ["viewer"],
                },
                {
                    "id": "charlie",
                    "email": "charlie@beta.example",
                    "displayName": "Charlie Beta",
                    "orgId": "org-beta",
                    "orgName": "Beta Labs",
                    "roles": ["admin"],
                },
                {
                    "id": "dana",
                    "email": "dana@platform.example",
                    "displayName": "Dana Superadmin",
                    "orgId": "org-platform",
                    "orgName": "Platform Ops",
                    "roles": ["superadmin", "admin"],
                },
            ]

    async def test_explicit_issuer_url_overrides_request_base_url(self) -> None:
        provider = FakeOidcProvider(issuer_url="https://studio.acme.example/api/fake-oidc/")
        app, _ = _create_app(provider)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://internal-backend:8000",
        ) as client:
            disc = (await client.get("/api/fake-oidc/.well-known/openid-configuration")).json()
            assert disc["issuer"] == "https://studio.acme.example/api/fake-oidc"
            assert disc["jwks_uri"] == "https://studio.acme.example/api/fake-oidc/jwks"


class TestFakeOidcPkceAuthorizationCodeFlow:
    async def test_authorize_renders_html_picker_when_no_persona_selected(self) -> None:
        app, _ = _create_app()
        _verifier, challenge = _pkce_pair()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8000",
        ) as client:
            resp = await client.get(
                "/api/fake-oidc/authorize",
                params={
                    "response_type": "code",
                    "client_id": "docling-studio-web",
                    "redirect_uri": "http://localhost:3000/auth/callback",
                    "state": "xyz-state",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "nonce": "n-123",
                },
            )
            assert resp.status_code == 200
            assert "text/html" in resp.headers["content-type"]
            body = resp.text
            assert "/api/fake-oidc/authorize?" in body
            assert "persona=alice" in body
            assert "persona=bob" in body
            assert "persona=charlie" in body
            assert "state=xyz-state" in body

    async def test_full_pkce_s256_flow_with_form_and_json_token_exchange(self) -> None:
        app, provider = _create_app()
        verifier, challenge = _pkce_pair()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8000",
            follow_redirects=False,
        ) as client:
            # 1. Authorize with `persona=alice` -> 302 with code & state
            auth_resp = await client.get(
                "/api/fake-oidc/authorize",
                params={
                    "response_type": "code",
                    "client_id": "docling-studio-web",
                    "redirect_uri": "http://localhost:3000/auth/callback?from=%2Fdocs",
                    "state": "state-1",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "nonce": "nonce-abc",
                    "persona": "alice",
                },
            )
            assert auth_resp.status_code == 302
            location = auth_resp.headers["location"]
            parsed_loc = urlsplit(location)
            query = parse_qs(parsed_loc.query)
            assert query["from"] == ["/docs"]
            assert query["state"] == ["state-1"]
            auth_code = query["code"][0]

            # 2. Exchange via `application/x-www-form-urlencoded`
            token_resp = await client.post(
                "/api/fake-oidc/token",
                data={
                    "grant_type": "authorization_code",
                    "code": auth_code,
                    "redirect_uri": "http://localhost:3000/auth/callback?from=%2Fdocs",
                    "client_id": "docling-studio-web",
                    "code_verifier": verifier,
                },
            )
            assert token_resp.status_code == 200
            bundle = token_resp.json()
            assert bundle["token_type"] == "Bearer"
            assert bundle["expires_in"] == 3600
            id_claims = provider.verify_bearer_claims(bundle["id_token"])
            assert id_claims["sub"] == "usr_alice"
            assert id_claims["nonce"] == "nonce-abc"
            assert id_claims["org_id"] == "org-alpha"
            assert id_claims["roles"] == ["admin", "editor"]

            # 3. Replaying single-use authorization code must fail
            replay_resp = await client.post(
                "/api/fake-oidc/token",
                json={
                    "grant_type": "authorization_code",
                    "code": auth_code,
                    "code_verifier": verifier,
                },
            )
            assert replay_resp.status_code == 400
            assert replay_resp.json()["error"] == "invalid_grant"

            # 4. Authorize via `login_hint` email and exchange via `application/json`
            hint_resp = await client.get(
                "/api/fake-oidc/authorize",
                params={
                    "response_type": "code",
                    "client_id": "docling-studio-web",
                    "redirect_uri": "http://localhost:3000/auth/callback",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "login_hint": "charlie@beta.example",
                },
            )
            assert hint_resp.status_code == 302
            code_2 = parse_qs(urlsplit(hint_resp.headers["location"]).query)["code"][0]

            json_token_resp = await client.post(
                "/api/fake-oidc/token",
                json={
                    "grant_type": "authorization_code",
                    "code": code_2,
                    "redirect_uri": "http://localhost:3000/auth/callback",
                    "client_id": "docling-studio-web",
                    "code_verifier": verifier,
                },
            )
            assert json_token_resp.status_code == 200
            charlie_claims = provider.verify_bearer_claims(json_token_resp.json()["access_token"])
            assert charlie_claims["sub"] == "usr_charlie"
            assert charlie_claims["org_id"] == "org-beta"

    async def test_pkce_rejects_wrong_or_missing_code_verifier(self) -> None:
        app, _ = _create_app()
        _verifier, challenge = _pkce_pair()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8000",
            follow_redirects=False,
        ) as client:
            for bad_verifier in (None, "wrong-verifier-value-that-does-not-match-hash"):
                auth_resp = await client.get(
                    "/api/fake-oidc/authorize",
                    params={
                        "response_type": "code",
                        "client_id": "docling-studio-web",
                        "redirect_uri": "http://localhost:3000/cb",
                        "code_challenge": challenge,
                        "code_challenge_method": "S256",
                        "persona": "bob",
                    },
                )
                code = parse_qs(urlsplit(auth_resp.headers["location"]).query)["code"][0]
                body: dict[str, str] = {"grant_type": "authorization_code", "code": code}
                if bad_verifier is not None:
                    body["code_verifier"] = bad_verifier
                tok_resp = await client.post("/api/fake-oidc/token", json=body)
                assert tok_resp.status_code == 400
                assert tok_resp.json()["error"] == "invalid_grant"


class TestFakeOidcDevPersonaGrantAndUserinfo:
    @pytest.mark.parametrize(
        ("org_id_claim", "roles_claim", "roles_as_org_map"),
        [
            ("org_id", "roles", False),
            (CUSTOM_ORG_ID_CLAIM, CUSTOM_ROLES_CLAIM, True),
        ],
    )
    async def test_dev_persona_grant_and_userinfo_for_default_and_custom_claims(
        self,
        org_id_claim: str,
        roles_claim: str,
        roles_as_org_map: bool,
    ) -> None:
        provider = FakeOidcProvider(
            org_id_claim=org_id_claim,
            roles_claim=roles_claim,
            roles_as_org_map=roles_as_org_map,
        )
        app, _ = _create_app(provider)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8000",
        ) as client:
            tok_resp = await client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "alice"},
            )
            assert tok_resp.status_code == 200
            access_token = tok_resp.json()["access_token"]

            userinfo_resp = await client.get(
                "/api/fake-oidc/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            assert userinfo_resp.status_code == 200
            userinfo = userinfo_resp.json()
            assert userinfo["sub"] == "usr_alice"
            assert userinfo["email"] == "alice@alpha.example"
            assert userinfo["name"] == "Alice Admin"
            assert "exp" not in userinfo
            assert "aud" not in userinfo

            if roles_as_org_map:
                assert userinfo[CUSTOM_ORG_ID_CLAIM] == "org-alpha"
                assert userinfo[CUSTOM_ROLES_CLAIM] == {
                    "admin": {"org-alpha": "org-alpha.example"},
                    "editor": {"org-alpha": "org-alpha.example"},
                }
            else:
                assert userinfo["org_id"] == "org-alpha"
                assert userinfo["roles"] == ["admin", "editor"]

    async def test_userinfo_rejects_missing_tampered_and_expired_tokens(self) -> None:
        app, provider = _create_app()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost:8000",
        ) as client:
            missing_resp = await client.get("/api/fake-oidc/userinfo")
            assert missing_resp.status_code == 401
            assert missing_resp.headers["www-authenticate"] == "Bearer"

            expired = provider.mint_tokens("bob", expires_in=-5)["access_token"]
            expired_resp = await client.get(
                "/api/fake-oidc/userinfo",
                headers={"Authorization": f"Bearer {expired}"},
            )
            assert expired_resp.status_code == 401

            tampered = expired[:-4] + "AAAA"
            tampered_resp = await client.get(
                "/api/fake-oidc/userinfo",
                headers={"Authorization": f"Bearer {tampered}"},
            )
            assert tampered_resp.status_code == 401
