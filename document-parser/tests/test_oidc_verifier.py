"""Integration and unit tests for `DisabledTokenVerifier` and `OidcJwksTokenVerifier`."""

from __future__ import annotations

import base64
import json
import time
from typing import TYPE_CHECKING, Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import FastAPI

from domain.identity import (
    AuthenticationError,
    MissingOrganizationError,
    Principal,
    RequestCredentials,
)
from domain.ports import RequestAuthenticator, TokenVerifier
from infra.auth import (
    BearerTokenAuthenticator,
    ClaimMapper,
    DisabledTokenVerifier,
    OidcJwksTokenVerifier,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class _TestJwksIdp:
    """Minimal in-memory RS256 OIDC IdP fixture for standalone JWKS verifier tests."""

    def __init__(
        self,
        *,
        issuer_url: str = "http://testserver/oidc",
        org_id_claim: str = "org_id",
        roles_claim: str = "roles",
        roles_as_org_map: bool = False,
        kid: str = "test-rs256-key-1",
    ) -> None:
        self.issuer_url = issuer_url
        self.org_id_claim = org_id_claim
        self.roles_claim = roles_claim
        self.roles_as_org_map = roles_as_org_map
        self.kid = kid
        self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def public_jwk(self) -> dict[str, Any]:
        jwk: dict[str, Any] = json.loads(
            jwt.algorithms.RSAAlgorithm.to_jwk(self._private_key.public_key())
        )
        jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return jwk

    def rotate_signing_key(self, new_kid: str) -> None:
        self.kid = new_kid
        self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def mint_token(
        self,
        *,
        user_id: str,
        org_id: str,
        roles: list[str],
        email: str | None = None,
        display_name: str | None = None,
        issuer: str | None = None,
        audience: str = "docling-studio-web",
        expires_in: int = 3600,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "sub": user_id,
            "iss": issuer or self.issuer_url,
            "aud": audience,
            "iat": now,
            "exp": now + expires_in,
        }
        if email is not None:
            claims["email"] = email
        if display_name is not None:
            claims["name"] = display_name

        claims[self.org_id_claim] = org_id
        if self.roles_as_org_map:
            claims[self.roles_claim] = {role: {org_id: org_id} for role in roles}
        else:
            claims[self.roles_claim] = list(roles)

        return jwt.encode(
            claims,
            self._private_key,
            algorithm="RS256",
            headers={"kid": self.kid},
        )


def _build_oidc_app(
    *,
    issuer_url: str = "http://testserver/oidc",
    org_id_claim: str = "org_id",
    roles_claim: str = "roles",
    roles_as_org_map: bool = False,
) -> tuple[FastAPI, _TestJwksIdp, dict[str, int]]:
    idp = _TestJwksIdp(
        issuer_url=issuer_url,
        org_id_claim=org_id_claim,
        roles_claim=roles_claim,
        roles_as_org_map=roles_as_org_map,
    )
    hit_counts = {"discovery": 0, "jwks": 0}

    app = FastAPI()

    @app.middleware("http")
    async def _count_requests(request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path.endswith("/.well-known/openid-configuration"):
            hit_counts["discovery"] += 1
        elif request.url.path.endswith("/jwks"):
            hit_counts["jwks"] += 1
        return await call_next(request)

    @app.get("/oidc/.well-known/openid-configuration")
    async def _discovery() -> dict[str, str]:
        return {
            "issuer": idp.issuer_url,
            "jwks_uri": f"{idp.issuer_url}/jwks",
        }

    @app.get("/oidc/jwks")
    async def _jwks() -> dict[str, list[dict[str, Any]]]:
        return {"keys": [idp.public_jwk()]}

    return app, idp, hit_counts


async def _make_asgi_client(
    app: FastAPI, base_url: str = "http://testserver"
) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=base_url) as client:
        yield client


class TestDisabledTokenVerifier:
    async def test_implements_port_and_returns_system_default_principal(self) -> None:
        verifier = DisabledTokenVerifier()
        assert isinstance(verifier, TokenVerifier)

        assert await verifier.verify_token(None) == Principal.system_default()
        assert await verifier.verify_token("") == Principal.system_default()
        assert (
            await verifier.verify_token("arbitrary-unverified-token") == Principal.system_default()
        )

    async def test_custom_default_org_and_user(self) -> None:
        verifier = DisabledTokenVerifier(default_org_id="org-local", default_user_id="dev-cli")
        principal = await verifier.verify_token(None)
        assert principal.org_id == "org-local"
        assert principal.user_id == "dev-cli"


class TestOidcJwksTokenVerifierEndToEnd:
    @pytest.mark.parametrize(
        ("org_id_claim", "roles_claim", "roles_as_org_map"),
        [
            ("org_id", "roles", False),
            ("urn:example:org:id", "urn:example:project:roles", True),
        ],
    )
    async def test_verifies_rs256_tokens_for_standard_and_custom_claims(
        self,
        org_id_claim: str,
        roles_claim: str,
        roles_as_org_map: bool,
    ) -> None:
        issuer = "http://testserver/oidc"
        app, idp, _hits = _build_oidc_app(
            issuer_url=issuer,
            org_id_claim=org_id_claim,
            roles_claim=roles_claim,
            roles_as_org_map=roles_as_org_map,
        )

        async for client in _make_asgi_client(app):
            verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                claim_mapper=ClaimMapper(org_id_claim=org_id_claim, roles_claim=roles_claim),
                audience="docling-studio-web",
                http_client=client,
            )
            assert isinstance(verifier, TokenVerifier)

            alice_token = idp.mint_token(
                user_id="usr_alice",
                org_id="org-alpha",
                roles=["admin", "editor"],
                email="alice@alpha.example",
                display_name="Alice Admin",
            )
            alice_principal = await verifier.verify_token(alice_token)
            assert alice_principal == Principal(
                user_id="usr_alice",
                org_id="org-alpha",
                roles=frozenset({"admin", "editor"}),
                email="alice@alpha.example",
                display_name="Alice Admin",
                issuer=issuer,
            )

            charlie_token = idp.mint_token(
                user_id="usr_charlie",
                org_id="org-beta",
                roles=["admin"],
            )
            charlie_principal = await verifier.verify_token(charlie_token)
            assert charlie_principal.user_id == "usr_charlie"
            assert charlie_principal.org_id == "org-beta"
            assert charlie_principal.roles == frozenset({"admin"})

    async def test_custom_org_claim_token_rejected_with_403_when_mapper_expects_default_claims(
        self,
    ) -> None:
        issuer = "http://testserver/oidc"
        app, idp, _hits = _build_oidc_app(
            issuer_url=issuer,
            org_id_claim="urn:example:org:id",
            roles_claim="urn:example:project:roles",
            roles_as_org_map=True,
        )

        async for client in _make_asgi_client(app):
            mismatched_verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                claim_mapper=ClaimMapper(),
                http_client=client,
            )
            bob_token = idp.mint_token(
                user_id="usr_bob",
                org_id="org-alpha",
                roles=["viewer"],
            )
            with pytest.raises(MissingOrganizationError) as exc_info:
                await mismatched_verifier.verify_token(bob_token)
            assert exc_info.value.http_status == 403

    async def test_caches_jwks_within_ttl_and_refreshes_once_on_rotated_kid(self) -> None:
        issuer = "http://testserver/oidc"
        app, idp, hits = _build_oidc_app(issuer_url=issuer)

        async for client in _make_asgi_client(app):
            verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                claim_mapper=ClaimMapper(),
                jwks_ttl_seconds=300.0,
                http_client=client,
            )

            first_tok = idp.mint_token(user_id="usr_alice", org_id="org-alpha", roles=["admin"])
            second_tok = idp.mint_token(user_id="usr_bob", org_id="org-alpha", roles=["viewer"])
            await verifier.verify_token(first_tok)
            await verifier.verify_token(second_tok)
            assert hits == {"discovery": 1, "jwks": 1}

            # Rotate key to a new `kid`: verifier should refresh once and verify cleanly.
            idp.rotate_signing_key("test-rs256-key-2")
            rotated_tok = idp.mint_token(user_id="usr_charlie", org_id="org-beta", roles=["admin"])
            principal = await verifier.verify_token(rotated_tok)
            assert principal.org_id == "org-beta"
            assert hits == {"discovery": 2, "jwks": 2}

            # Unknown `kid` triggers at most one refresh before failing with AuthenticationError.
            rogue_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            rogue_tok = jwt.encode(
                {"sub": "usr_alice", "org_id": "org-alpha", "iss": issuer},
                rogue_key,
                algorithm="RS256",
                headers={"kid": "unknown-kid-99"},
            )
            with pytest.raises(AuthenticationError, match="unknown-kid-99"):
                await verifier.verify_token(rogue_tok)
            assert hits == {"discovery": 3, "jwks": 3}

    async def test_supports_es256_ecdsa_jwks_verification(self) -> None:
        ec_key = ec.generate_private_key(ec.SECP256R1())
        public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(ec_key.public_key()))
        public_jwk.update({"kid": "ec-key-1", "use": "sig", "alg": "ES256"})
        issuer = "http://ec-idp.internal"

        ec_app = FastAPI()

        @ec_app.get("/.well-known/openid-configuration")
        async def _disc() -> dict[str, str]:
            return {"issuer": issuer, "jwks_uri": f"{issuer}/jwks"}

        @ec_app.get("/jwks")
        async def _jwks() -> dict[str, object]:
            return {"keys": [public_jwk]}

        async for client in _make_asgi_client(ec_app, base_url=issuer):
            verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                claim_mapper=ClaimMapper(),
                http_client=client,
            )
            token = jwt.encode(
                {
                    "sub": "ec-user",
                    "org_id": "org-ec",
                    "roles": ["admin"],
                    "iss": issuer,
                    "exp": int(time.time()) + 600,
                },
                ec_key,
                algorithm="ES256",
                headers={"kid": "ec-key-1"},
            )
            principal = await verifier.verify_token(token)
            assert principal.user_id == "ec-user"
            assert principal.org_id == "org-ec"
            assert principal.roles == frozenset({"admin"})


class TestOidcJwksTokenVerifierSecurityFailures:
    @pytest.mark.parametrize("blank", [None, "", "   "])
    async def test_missing_or_blank_token_raises_authentication_error(
        self, blank: str | None
    ) -> None:
        verifier = OidcJwksTokenVerifier(issuer_url="http://localhost:8000/oidc")
        with pytest.raises(AuthenticationError, match="Missing bearer token"):
            await verifier.verify_token(blank)

    async def test_rejects_expired_tampered_wrong_issuer_wrong_audience_and_alg_none(
        self,
    ) -> None:
        issuer = "http://testserver/oidc"
        app, idp, _hits = _build_oidc_app(issuer_url=issuer)

        async for client in _make_asgi_client(app):
            verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                claim_mapper=ClaimMapper(),
                audience="docling-studio-web",
                http_client=client,
            )

            # 1. Expired token
            expired_tok = idp.mint_token(
                user_id="usr_alice",
                org_id="org-alpha",
                roles=["admin"],
                expires_in=-30,
            )
            with pytest.raises(AuthenticationError, match="Invalid bearer token"):
                await verifier.verify_token(expired_tok)

            # 2. Tampered payload with original signature
            valid_tok = idp.mint_token(user_id="usr_bob", org_id="org-alpha", roles=["viewer"])
            header_b64, _payload_b64, sig_b64 = valid_tok.split(".")
            tampered_payload = (
                base64.urlsafe_b64encode(
                    json.dumps(
                        {
                            "sub": "usr_bob",
                            "org_id": "org-alpha",
                            "roles": ["admin"],
                            "iss": issuer,
                            "aud": "docling-studio-web",
                            "exp": int(time.time()) + 3600,
                        }
                    ).encode()
                )
                .rstrip(b"=")
                .decode("ascii")
            )
            with pytest.raises(AuthenticationError):
                await verifier.verify_token(f"{header_b64}.{tampered_payload}.{sig_b64}")

            # 3. Untrusted issuer rejected unless configured in `allowed_issuers`
            external_issuer = "http://localhost:3000/oidc"
            browser_tok = idp.mint_token(
                user_id="usr_alice",
                org_id="org-alpha",
                roles=["admin"],
                issuer=external_issuer,
            )
            with pytest.raises(AuthenticationError):
                await verifier.verify_token(browser_tok)

            split_horizon_verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                claim_mapper=ClaimMapper(),
                audience="docling-studio-web",
                http_client=client,
                allowed_issuers={external_issuer},
            )
            principal = await split_horizon_verifier.verify_token(browser_tok)
            assert principal.user_id == "usr_alice"

            # 4. Wrong audience rejected when `audience` is configured
            wrong_aud_tok = idp.mint_token(
                user_id="usr_alice",
                org_id="org-alpha",
                roles=["admin"],
                audience="other-client",
            )
            with pytest.raises(AuthenticationError):
                await verifier.verify_token(wrong_aud_tok)

            # 5. `alg: none` unsigned token attack rejected
            none_header = (
                base64.urlsafe_b64encode(json.dumps({"alg": "none", "kid": idp.kid}).encode())
                .rstrip(b"=")
                .decode("ascii")
            )
            with pytest.raises(AuthenticationError):
                await verifier.verify_token(f"{none_header}.{tampered_payload}.")

    async def test_discovery_failure_translates_to_authentication_error(self) -> None:
        broken_app = FastAPI()
        async for client in _make_asgi_client(broken_app):
            verifier = OidcJwksTokenVerifier(
                issuer_url="http://testserver/missing-oidc",
                http_client=client,
            )
            tok = jwt.encode(
                {"sub": "u1", "org_id": "o1"},
                rsa.generate_private_key(public_exponent=65537, key_size=2048),
                algorithm="RS256",
                headers={"kid": "k1"},
            )
            with pytest.raises(AuthenticationError, match="Failed to fetch OIDC discovery"):
                await verifier.verify_token(tok)


class TestBearerTokenAuthenticator:
    async def test_delegates_bearer_token_to_token_verifier(self) -> None:
        authenticator = BearerTokenAuthenticator(DisabledTokenVerifier())
        assert isinstance(authenticator, RequestAuthenticator)

        principal = await authenticator.authenticate(RequestCredentials(bearer_token="ignored"))
        assert principal == Principal.system_default()

    async def test_forwards_errors_from_underlying_verifier(self) -> None:
        issuer = "http://testserver/oidc"
        app, idp, _ = _build_oidc_app(issuer_url=issuer)
        async for client in _make_asgi_client(app):
            verifier = OidcJwksTokenVerifier(
                issuer_url=issuer,
                http_client=client,
            )
            authenticator = BearerTokenAuthenticator(verifier)

            with pytest.raises(AuthenticationError, match="Missing bearer token"):
                await authenticator.authenticate(RequestCredentials())

            token = idp.mint_token(user_id="usr_alice", org_id="org-alpha", roles=["admin"])
            principal = await authenticator.authenticate(RequestCredentials(bearer_token=token))
            assert principal.user_id == "usr_alice"
            assert principal.org_id == "org-alpha"
