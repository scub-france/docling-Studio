"""Standards-compliant local/CI Fake OIDC Identity Provider (`AUTH_MODE=fake-oidc`).

Provides an in-memory RS256 keypair, pre-seeded multi-tenant `DevPersona` accounts,
Authorization Code + PKCE (`S256`) flow, a headless dev-persona grant for E2E/CLI
tests, and JWT minting in either `"standard"` or `"zitadel"` claim presets so the
production `OidcJwksTokenVerifier` and `ClaimMapper` run end-to-end without mocks.
"""

import base64
import hashlib
import hmac
import html
import json
import secrets
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, get_args
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from domain.identity import ClaimPreset
from infra.auth.claim_mapper import (
    ZITADEL_ORG_ID_CLAIM,
    ZITADEL_PROJECT_ROLES_CLAIM,
)

DEFAULT_DEV_KID = "fake-oidc-dev-key-1"
DEFAULT_CLIENT_ID = "docling-studio-web"
DEFAULT_TOKEN_TTL_SECONDS = 3600
AUTH_CODE_TTL_SECONDS = 300.0

DEV_PERSONA_GRANT_TYPE = "urn:docling-studio:params:oauth:grant-type:dev-persona"
_DEV_PERSONA_GRANT_ALIASES: frozenset[str] = frozenset(
    {
        DEV_PERSONA_GRANT_TYPE,
        "urn:docling-studio:params:oauth:grant-type:persona",
    }
)
_VALID_PRESETS: frozenset[str] = frozenset(get_args(ClaimPreset))
_JWT_ENVELOPE_CLAIMS: frozenset[str] = frozenset(
    {"iss", "aud", "iat", "exp", "nbf", "jti", "nonce"}
)


@dataclass(frozen=True)
class DevPersona:
    """Pre-seeded multi-tenant developer persona for `AUTH_MODE=fake-oidc`."""

    id: str
    user_id: str
    email: str
    display_name: str
    org_id: str
    org_name: str
    roles: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the camelCase wire representation returned by `/personas`."""
        return {
            "id": self.id,
            "email": self.email,
            "displayName": self.display_name,
            "orgId": self.org_id,
            "orgName": self.org_name,
            "roles": list(self.roles),
        }


DEFAULT_DEV_PERSONAS: tuple[DevPersona, ...] = (
    DevPersona(
        id="alice",
        user_id="usr_alice",
        email="alice@alpha.example",
        display_name="Alice Admin",
        org_id="org-alpha",
        org_name="Alpha Corp",
        roles=("admin", "editor"),
    ),
    DevPersona(
        id="bob",
        user_id="usr_bob",
        email="bob@alpha.example",
        display_name="Bob Viewer",
        org_id="org-alpha",
        org_name="Alpha Corp",
        roles=("viewer",),
    ),
    DevPersona(
        id="charlie",
        user_id="usr_charlie",
        email="charlie@beta.example",
        display_name="Charlie Beta",
        org_id="org-beta",
        org_name="Beta Labs",
        roles=("admin",),
    ),
    DevPersona(
        id="dana",
        user_id="usr_dana",
        email="dana@platform.example",
        display_name="Dana Superadmin",
        org_id="org-platform",
        org_name="Platform Ops",
        roles=("superadmin", "admin"),
    ),
)


@dataclass(frozen=True)
class _AuthorizationCodeRecord:
    persona_id: str
    client_id: str
    redirect_uri: str
    code_challenge: str | None
    code_challenge_method: str | None
    nonce: str | None
    scope: str
    issuer: str
    expires_at: float


def _b64url_uint(value: int) -> str:
    length = max(1, (value.bit_length() + 7) // 8)
    raw = value.to_bytes(length, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _compute_pkce_s256(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _append_query_params(url: str, extra_params: Mapping[str, str]) -> str:
    split = urlsplit(url)
    existing = parse_qsl(split.query, keep_blank_values=True)
    merged = [*existing, *extra_params.items()]
    return urlunsplit((split.scheme, split.netloc, split.path, urlencode(merged), split.fragment))


class FakeOidcProvider:
    """Stateful in-memory OIDC provider backing `/api/fake-oidc`."""

    def __init__(
        self,
        *,
        issuer_url: str | None = None,
        claim_preset: ClaimPreset = "standard",
        personas: Sequence[DevPersona] | None = None,
        kid: str = DEFAULT_DEV_KID,
        token_ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS,
        default_audience: str = DEFAULT_CLIENT_ID,
    ) -> None:
        if claim_preset not in _VALID_PRESETS:
            raise ValueError(
                f"Unsupported claim_preset {claim_preset!r}; expected one of {sorted(_VALID_PRESETS)}"
            )
        if token_ttl_seconds <= 0:
            raise ValueError("token_ttl_seconds must be > 0")

        self.issuer_url: str | None = (
            issuer_url.strip().rstrip("/") if issuer_url and issuer_url.strip() else None
        )
        self.claim_preset: ClaimPreset = claim_preset
        self.token_ttl_seconds: int = token_ttl_seconds
        self.default_audience: str = default_audience

        self._personas: tuple[DevPersona, ...] = (
            tuple(personas) if personas is not None else DEFAULT_DEV_PERSONAS
        )
        self._personas_by_id: dict[str, DevPersona] = {p.id: p for p in self._personas}
        self._personas_by_email: dict[str, DevPersona] = {
            p.email.lower(): p for p in self._personas
        }

        self._kid: str = kid
        self._private_key: rsa.RSAPrivateKey = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        self._signing_keys: dict[str, rsa.RSAPrivateKey] = {self._kid: self._private_key}
        self._auth_codes: dict[str, _AuthorizationCodeRecord] = {}

    @property
    def kid(self) -> str:
        return self._kid

    @property
    def personas(self) -> tuple[DevPersona, ...]:
        return self._personas

    def list_personas(self) -> list[dict[str, Any]]:
        return [persona.to_dict() for persona in self._personas]

    def get_persona(self, identifier: str | None) -> DevPersona | None:
        """Resolve a persona by `id` or case-insensitive `email`."""
        if identifier is None:
            return None
        cleaned = identifier.strip()
        if not cleaned:
            return None
        if cleaned in self._personas_by_id:
            return self._personas_by_id[cleaned]
        return self._personas_by_email.get(cleaned.lower())

    def rotate_signing_key(
        self,
        new_kid: str = "fake-oidc-dev-key-2",
        *,
        keep_previous: bool = False,
    ) -> str:
        """Generate and activate a new RSA-2048 signing key (for key-rotation tests)."""
        new_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        if not keep_previous:
            self._signing_keys.clear()
        self._kid = new_kid
        self._private_key = new_key
        self._signing_keys[new_kid] = new_key
        return new_kid

    def jwks(self) -> dict[str, Any]:
        """Return the public RSA JWK Set for active signing key(s)."""
        keys: list[dict[str, Any]] = []
        for key_id, priv_key in self._signing_keys.items():
            numbers = priv_key.public_key().public_numbers()
            keys.append(
                {
                    "kty": "RSA",
                    "kid": key_id,
                    "use": "sig",
                    "alg": "RS256",
                    "n": _b64url_uint(numbers.n),
                    "e": _b64url_uint(numbers.e),
                }
            )
        return {"keys": keys}

    def discovery_document(self, issuer: str | None = None) -> dict[str, Any]:
        resolved_issuer = (
            issuer or self.issuer_url or "http://localhost:8000/api/fake-oidc"
        ).rstrip("/")
        return {
            "issuer": resolved_issuer,
            "authorization_endpoint": f"{resolved_issuer}/authorize",
            "token_endpoint": f"{resolved_issuer}/token",
            "userinfo_endpoint": f"{resolved_issuer}/userinfo",
            "jwks_uri": f"{resolved_issuer}/jwks",
            "end_session_endpoint": f"{resolved_issuer}/logout",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "token_endpoint_auth_methods_supported": [
                "none",
                "client_secret_post",
                "client_secret_basic",
            ],
            "grant_types_supported": [
                "authorization_code",
                DEV_PERSONA_GRANT_TYPE,
            ],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": ["openid", "profile", "email"],
            "claims_supported": [
                "iss",
                "sub",
                "aud",
                "exp",
                "iat",
                "email",
                "email_verified",
                "name",
                "preferred_username",
                "org_id",
                "roles",
            ],
        }

    def issue_authorization_code(
        self,
        *,
        persona: DevPersona,
        client_id: str,
        redirect_uri: str,
        issuer: str,
        code_challenge: str | None = None,
        code_challenge_method: str | None = None,
        nonce: str | None = None,
        scope: str = "openid profile email",
    ) -> str:
        self._prune_expired_codes()
        code = secrets.token_urlsafe(24)
        self._auth_codes[code] = _AuthorizationCodeRecord(
            persona_id=persona.id,
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method or ("S256" if code_challenge else None),
            nonce=nonce,
            scope=scope,
            issuer=issuer.rstrip("/"),
            expires_at=time.monotonic() + AUTH_CODE_TTL_SECONDS,
        )
        return code

    def exchange_authorization_code(
        self,
        *,
        code: str,
        code_verifier: str | None = None,
        redirect_uri: str | None = None,
        client_id: str | None = None,
        issuer: str | None = None,
    ) -> dict[str, Any]:
        """Consume a single-use authorization code, verifying PKCE S256 when bound."""
        self._prune_expired_codes()
        record = self._auth_codes.pop(code, None)
        if record is None or time.monotonic() >= record.expires_at:
            raise ValueError("Invalid or expired authorization code")

        if redirect_uri and redirect_uri != record.redirect_uri:
            raise ValueError("redirect_uri does not match authorization request")
        if client_id and record.client_id and client_id != record.client_id:
            raise ValueError("client_id does not match authorization request")

        if record.code_challenge is not None:
            if not code_verifier:
                raise ValueError("Missing PKCE code_verifier")
            if (record.code_challenge_method or "S256") != "S256":
                raise ValueError("Unsupported PKCE code_challenge_method")
            try:
                computed = _compute_pkce_s256(code_verifier)
            except UnicodeEncodeError as exc:
                raise ValueError("Invalid ASCII in PKCE code_verifier") from exc
            if not hmac.compare_digest(computed, record.code_challenge):
                raise ValueError("PKCE code_verifier does not match code_challenge")

        persona = self.get_persona(record.persona_id)
        if persona is None:
            raise ValueError(f"Unknown persona {record.persona_id!r}")

        return self.mint_tokens(
            persona,
            issuer=issuer or record.issuer,
            audience=record.client_id or self.default_audience,
            nonce=record.nonce,
        )

    def build_persona_claims(
        self,
        persona: DevPersona,
        *,
        issuer: str | None = None,
        audience: str | None = None,
        nonce: str | None = None,
        expires_in: int | None = None,
        extra_claims: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        resolved_issuer = (
            issuer or self.issuer_url or "http://localhost:8000/api/fake-oidc"
        ).rstrip("/")
        ttl = self.token_ttl_seconds if expires_in is None else expires_in
        now = int(time.time())

        claims: dict[str, Any] = {
            "iss": resolved_issuer,
            "sub": persona.user_id,
            "aud": audience or self.default_audience,
            "iat": now,
            "exp": now + ttl,
            "email": persona.email,
            "email_verified": True,
            "name": persona.display_name,
            "preferred_username": persona.id,
        }
        if nonce:
            claims["nonce"] = nonce

        if self.claim_preset == "zitadel":
            domain_name = f"{persona.org_id}.example"
            claims[ZITADEL_ORG_ID_CLAIM] = persona.org_id
            claims["urn:zitadel:iam:org:domain:primary"] = domain_name
            claims[ZITADEL_PROJECT_ROLES_CLAIM] = {
                role: {persona.org_id: domain_name} for role in persona.roles
            }
        else:
            claims["org_id"] = persona.org_id
            claims["org_name"] = persona.org_name
            claims["roles"] = list(persona.roles)

        if extra_claims:
            claims.update(extra_claims)
        return claims

    def sign_claims(
        self,
        claims: Mapping[str, Any],
        *,
        kid: str | None = None,
    ) -> str:
        """Sign an arbitrary JWT payload with RS256 using the provider's RSA key."""
        key_id = kid if kid is not None else self._kid
        private_key = self._signing_keys.get(key_id, self._private_key)
        return jwt.encode(
            dict(claims),
            private_key,
            algorithm="RS256",
            headers={"kid": key_id, "typ": "JWT"},
        )

    def mint_tokens(
        self,
        persona: DevPersona | str,
        *,
        issuer: str | None = None,
        audience: str | None = None,
        nonce: str | None = None,
        expires_in: int | None = None,
    ) -> dict[str, Any]:
        resolved = persona if isinstance(persona, DevPersona) else self.get_persona(persona)
        if resolved is None:
            raise ValueError(f"Unknown dev persona: {persona!r}")

        ttl = self.token_ttl_seconds if expires_in is None else expires_in
        access_claims = self.build_persona_claims(
            resolved,
            issuer=issuer,
            audience=audience,
            expires_in=ttl,
        )
        id_claims = self.build_persona_claims(
            resolved,
            issuer=issuer,
            audience=audience,
            nonce=nonce,
            expires_in=ttl,
        )
        return {
            "access_token": self.sign_claims(access_claims),
            "id_token": self.sign_claims(id_claims),
            "token_type": "Bearer",
            "expires_in": ttl,
        }

    def verify_bearer_claims(self, token: str) -> dict[str, Any]:
        """Validate a bearer token issued by this provider and return its claims."""
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        priv_key = self._signing_keys.get(kid) if isinstance(kid, str) else None
        if priv_key is None:
            if kid is None and len(self._signing_keys) == 1:
                priv_key = next(iter(self._signing_keys.values()))
            else:
                raise jwt.InvalidKeyError(f"Unknown signing key: {kid!r}")

        claims = jwt.decode(
            token,
            priv_key.public_key(),
            algorithms=["RS256"],
            options={
                "verify_signature": True,
                "verify_exp": True,
                "verify_aud": False,
                "verify_iss": False,
            },
        )
        if not isinstance(claims, dict):
            raise jwt.InvalidTokenError("JWT payload is not an object")
        return claims

    def _prune_expired_codes(self) -> None:
        now = time.monotonic()
        expired = [code for code, rec in self._auth_codes.items() if now >= rec.expires_at]
        for code in expired:
            self._auth_codes.pop(code, None)


def _resolve_issuer(request: Request, provider: FakeOidcProvider, route_suffix: str) -> str:
    if provider.issuer_url:
        return provider.issuer_url
    base = str(request.base_url).rstrip("/")
    path = request.url.path
    if path.endswith(route_suffix):
        prefix = path[: -len(route_suffix)].rstrip("/")
        if prefix:
            return f"{base}{prefix}"
    return f"{base}/api/fake-oidc"


def _oauth_error(error: str, description: str, *, status_code: int = 400) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "error_description": description},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


async def _parse_token_request_payload(request: Request) -> dict[str, str]:
    content_type = (request.headers.get("content-type") or "").lower()
    raw_bytes = await request.body()
    if not raw_bytes:
        return {}

    raw_text = raw_bytes.decode("utf-8").strip()
    is_json = "application/json" in content_type or raw_text.startswith("{")
    if is_json:
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError("JSON request body must be an object")
        return {str(k): str(v) for k, v in parsed.items() if v is not None}

    return {k: v for k, v in parse_qsl(raw_text, keep_blank_values=True)}


def _render_persona_picker_html(
    *,
    authorize_path: str,
    base_params: Mapping[str, str],
    personas: Sequence[DevPersona],
) -> str:
    cards: list[str] = []
    for p in personas:
        link_params = {**base_params, "persona": p.id}
        href = html.escape(f"{authorize_path}?{urlencode(link_params)}", quote=True)
        name = html.escape(p.display_name)
        email = html.escape(p.email)
        org = html.escape(f"{p.org_name} ({p.org_id})")
        roles = html.escape(", ".join(p.roles) if p.roles else "none")
        cards.append(
            f'<li style="margin:0.75rem 0;">'
            f'<a href="{href}" data-persona-id="{html.escape(p.id, quote=True)}" '
            f'style="display:block;padding:0.85rem 1rem;border:1px solid #d0d7de;'
            f'border-radius:8px;text-decoration:none;color:#1f2328;">'
            f"<strong>{name}</strong> &lt;{email}&gt;<br>"
            f'<small style="color:#57606a;">Org: {org} · Roles: {roles}</small>'
            f"</a></li>"
        )

    items_html = "\n".join(cards)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        '<head><meta charset="utf-8"><title>Docling Studio — Dev OIDC Sign In</title></head>\n'
        '<body style="font-family:system-ui,sans-serif;max-width:520px;margin:3rem auto;padding:0 1rem;">\n'
        "<h1>Select a Dev Persona</h1>\n"
        '<p style="color:#57606a;">Local Fake OIDC provider (<code>AUTH_MODE=fake-oidc</code>).</p>\n'
        f'<ul style="list-style:none;padding:0;">\n{items_html}\n</ul>\n'
        "</body>\n"
        "</html>"
    )


def create_fake_oidc_router(provider: FakeOidcProvider) -> APIRouter:
    """Build a FastAPI `APIRouter` exposing OIDC Discovery, JWKS, PKCE, and UserInfo."""
    router = APIRouter(tags=["fake-oidc"])

    @router.get("/.well-known/openid-configuration")
    async def openid_configuration(request: Request) -> dict[str, Any]:
        issuer = _resolve_issuer(request, provider, "/.well-known/openid-configuration")
        return provider.discovery_document(issuer)

    @router.get("/jwks")
    async def jwks() -> dict[str, Any]:
        return provider.jwks()

    @router.get("/personas")
    async def personas() -> dict[str, Any]:
        return {"personas": provider.list_personas()}

    @router.get("/authorize")
    async def authorize(
        request: Request,
        response_type: str = "code",
        client_id: str = DEFAULT_CLIENT_ID,
        redirect_uri: str = "",
        scope: str = "openid profile email",
        state: str | None = None,
        code_challenge: str | None = None,
        code_challenge_method: str | None = None,
        nonce: str | None = None,
        persona: str | None = None,
        login_hint: str | None = None,
    ) -> Response:
        if response_type != "code":
            return _oauth_error(
                "unsupported_response_type",
                "Only response_type=code is supported",
            )
        if not redirect_uri.strip():
            return _oauth_error("invalid_request", "Missing required parameter 'redirect_uri'")
        if code_challenge and code_challenge_method and code_challenge_method != "S256":
            return _oauth_error(
                "invalid_request",
                "Only code_challenge_method=S256 is supported",
            )

        issuer = _resolve_issuer(request, provider, "/authorize")
        resolved_persona = provider.get_persona(persona) or provider.get_persona(login_hint)
        if resolved_persona is not None:
            code = provider.issue_authorization_code(
                persona=resolved_persona,
                client_id=client_id,
                redirect_uri=redirect_uri,
                issuer=issuer,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                nonce=nonce,
                scope=scope,
            )
            redirect_params: dict[str, str] = {"code": code}
            if state is not None:
                redirect_params["state"] = state
            return RedirectResponse(
                url=_append_query_params(redirect_uri, redirect_params),
                status_code=302,
            )

        preserved: dict[str, str] = {
            "response_type": response_type,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": scope,
        }
        if state is not None:
            preserved["state"] = state
        if code_challenge is not None:
            preserved["code_challenge"] = code_challenge
        if code_challenge_method is not None:
            preserved["code_challenge_method"] = code_challenge_method
        if nonce is not None:
            preserved["nonce"] = nonce

        authorize_path = request.url.path or "/api/fake-oidc/authorize"
        return HTMLResponse(
            content=_render_persona_picker_html(
                authorize_path=authorize_path,
                base_params=preserved,
                personas=provider.personas,
            )
        )

    @router.post("/token")
    async def token(request: Request) -> JSONResponse:
        try:
            payload = await _parse_token_request_payload(request)
        except (UnicodeDecodeError, ValueError) as exc:
            return _oauth_error("invalid_request", f"Malformed token request body: {exc}")

        grant_type = payload.get("grant_type", "").strip()
        issuer = _resolve_issuer(request, provider, "/token")

        if grant_type == "authorization_code":
            code = payload.get("code", "").strip()
            if not code:
                return _oauth_error("invalid_request", "Missing authorization 'code'")
            try:
                token_bundle = provider.exchange_authorization_code(
                    code=code,
                    code_verifier=payload.get("code_verifier"),
                    redirect_uri=payload.get("redirect_uri"),
                    client_id=payload.get("client_id"),
                    issuer=issuer,
                )
            except ValueError as exc:
                return _oauth_error("invalid_grant", str(exc))
            return JSONResponse(
                content=token_bundle,
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )

        if grant_type in _DEV_PERSONA_GRANT_ALIASES:
            persona_ref = (
                payload.get("persona_id")
                or payload.get("personaId")
                or payload.get("persona")
                or ""
            ).strip()
            if not persona_ref:
                return _oauth_error("invalid_request", "Missing 'persona_id'")
            resolved_persona = provider.get_persona(persona_ref)
            if resolved_persona is None:
                return _oauth_error("invalid_grant", f"Unknown persona {persona_ref!r}")

            audience = payload.get("client_id") or provider.default_audience
            token_bundle = provider.mint_tokens(
                resolved_persona,
                issuer=issuer,
                audience=audience,
                nonce=payload.get("nonce"),
            )
            return JSONResponse(
                content=token_bundle,
                headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
            )

        return _oauth_error(
            "unsupported_grant_type",
            f"Unsupported grant_type {grant_type!r}",
        )

    @router.get("/userinfo")
    async def userinfo(request: Request) -> JSONResponse:
        auth_header = request.headers.get("authorization") or ""
        scheme, _, raw_token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not raw_token.strip():
            return JSONResponse(
                status_code=401,
                content={"error": "invalid_token", "error_description": "Missing bearer token"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        try:
            claims = provider.verify_bearer_claims(raw_token.strip())
        except jwt.PyJWTError as exc:
            return JSONResponse(
                status_code=401,
                content={"error": "invalid_token", "error_description": str(exc)},
                headers={"WWW-Authenticate": "Bearer"},
            )

        profile = {k: v for k, v in claims.items() if k not in _JWT_ENVELOPE_CLAIMS}
        return JSONResponse(content=profile)

    @router.get("/logout")
    async def logout(
        post_logout_redirect_uri: str | None = None,
        state: str | None = None,
    ) -> Response:
        if post_logout_redirect_uri and post_logout_redirect_uri.strip():
            target = post_logout_redirect_uri.strip()
            if state is not None:
                target = _append_query_params(target, {"state": state})
            return RedirectResponse(url=target, status_code=302)
        return JSONResponse(content={"status": "logged_out"})

    return router
