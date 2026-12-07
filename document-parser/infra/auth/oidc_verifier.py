"""`TokenVerifier` adapters for `disabled`, `fake-oidc`, and `oidc` modes.

Implements `DisabledTokenVerifier` (zero-config local fallback) and
`OidcJwksTokenVerifier` (asynchronous OIDC Discovery + cached JWKS verification
via `httpx` and `PyJWT`, delegating Principal construction to `ClaimMapper`).
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any

import httpx
import jwt

from domain.identity import AuthenticationError, Principal
from infra.auth.claim_mapper import ClaimMapper

if TYPE_CHECKING:
    from collections.abc import Iterable

    from domain.identity import RequestCredentials
    from domain.ports import TokenVerifier

_ALLOWED_ALGORITHMS: tuple[str, ...] = ("RS256", "ES256")
_DEFAULT_HTTP_TIMEOUT_SECONDS: float = 10.0


class BearerTokenAuthenticator:
    """`RequestAuthenticator` adapter delegating bearer tokens to a `TokenVerifier`."""

    def __init__(self, verifier: TokenVerifier) -> None:
        self._verifier = verifier

    async def authenticate(self, credentials: RequestCredentials) -> Principal:
        """Resolve `Principal` from `credentials.bearer_token` via the wired `TokenVerifier`."""
        return await self._verifier.verify_token(credentials.bearer_token)


class DisabledTokenVerifier:
    """No-op `TokenVerifier` returning a deterministic system `Principal`."""

    def __init__(
        self,
        default_org_id: str = "default",
        default_user_id: str = "system",
    ) -> None:
        self._default_org_id = default_org_id
        self._default_user_id = default_user_id

    async def verify_token(self, token: str | None) -> Principal:
        del token
        return Principal.system_default(
            org_id=self._default_org_id,
            user_id=self._default_user_id,
        )


class OidcJwksTokenVerifier:
    """Verifies RS256/ES256 OIDC Bearer tokens against an IdP's JWKS endpoint."""

    def __init__(
        self,
        issuer_url: str,
        claim_mapper: ClaimMapper | None = None,
        audience: str | None = None,
        jwks_ttl_seconds: float = 300.0,
        http_client: httpx.AsyncClient | None = None,
        verify_issuer: bool = True,
        allowed_issuers: Iterable[str] | None = None,
    ) -> None:
        raw_issuer = issuer_url.strip()
        normalized_issuer = raw_issuer.rstrip("/")
        if not normalized_issuer:
            raise ValueError("issuer_url must not be empty")
        if jwks_ttl_seconds < 0:
            raise ValueError("jwks_ttl_seconds must be >= 0")

        self._issuer_url = normalized_issuer
        self._claim_mapper = claim_mapper if claim_mapper is not None else ClaimMapper()
        self._audience = audience.strip() if audience and audience.strip() else None
        self._jwks_ttl_seconds = float(jwks_ttl_seconds)
        self._http_client = http_client
        self._verify_issuer = verify_issuer

        issuers: list[str] = [normalized_issuer]
        if raw_issuer != normalized_issuer:
            issuers.append(raw_issuer)
        if allowed_issuers is not None:
            for candidate in allowed_issuers:
                stripped = candidate.strip()
                if not stripped:
                    continue
                trimmed = stripped.rstrip("/")
                if trimmed and trimmed not in issuers:
                    issuers.append(trimmed)
                if stripped not in issuers:
                    issuers.append(stripped)
        self._allowed_issuers: tuple[str, ...] = tuple(issuers)

        self._cached_jwk_set: jwt.PyJWKSet | None = None
        self._cache_expires_at: float = 0.0
        self._refresh_lock = asyncio.Lock()

    async def verify_token(self, token: str | None) -> Principal:
        """Validate `token` signature, expiry, issuer, and audience, then map claims."""
        if token is None or not token.strip():
            raise AuthenticationError("Missing bearer token")

        raw_token = token.strip()
        try:
            unverified_header = jwt.get_unverified_header(raw_token)
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Malformed bearer token header: {exc}") from exc

        kid_raw = unverified_header.get("kid")
        kid = kid_raw if isinstance(kid_raw, str) and kid_raw.strip() else None

        jwk_set, fetched_now = await self._get_jwk_set(force_refresh=False)
        signing_key = self._find_signing_key(jwk_set, kid)
        if signing_key is None and kid is not None and not fetched_now:
            # Key rotation / unknown `kid`: refresh JWKS cache once and retry lookup.
            jwk_set, _ = await self._get_jwk_set(force_refresh=True)
            signing_key = self._find_signing_key(jwk_set, kid)

        if signing_key is None:
            if kid is not None:
                raise AuthenticationError(f"Signing key {kid!r} not found in OIDC JWKS")
            raise AuthenticationError(
                "Bearer token header missing 'kid' and JWKS could not disambiguate key"
            )

        options: dict[str, Any] = {
            "verify_signature": True,
            "verify_exp": True,
            "verify_aud": self._audience is not None,
            "verify_iss": self._verify_issuer,
        }
        if self._verify_issuer:
            options["require"] = ["iss"]

        decode_kwargs: dict[str, Any] = {
            "algorithms": list(_ALLOWED_ALGORITHMS),
            "options": options,
        }
        if self._audience is not None:
            decode_kwargs["audience"] = self._audience
        if self._verify_issuer:
            decode_kwargs["issuer"] = list(self._allowed_issuers)

        try:
            claims = jwt.decode(raw_token, signing_key.key, **decode_kwargs)
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Invalid bearer token: {exc}") from exc

        if not isinstance(claims, dict):
            raise AuthenticationError("Decoded JWT payload is not a JSON object")

        return self._claim_mapper.map_claims(claims)

    async def _get_jwk_set(self, *, force_refresh: bool) -> tuple[jwt.PyJWKSet, bool]:
        now = time.monotonic()
        if not force_refresh and self._cached_jwk_set is not None and now < self._cache_expires_at:
            return self._cached_jwk_set, False

        async with self._refresh_lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._cached_jwk_set is not None
                and now < self._cache_expires_at
            ):
                return self._cached_jwk_set, False

            jwk_set = await self._fetch_jwk_set()
            self._cached_jwk_set = jwk_set
            self._cache_expires_at = time.monotonic() + self._jwks_ttl_seconds
            return jwk_set, True

    async def _fetch_jwk_set(self) -> jwt.PyJWKSet:
        if self._http_client is not None:
            return await self._fetch_jwk_set_with_client(self._http_client)

        async with httpx.AsyncClient(timeout=_DEFAULT_HTTP_TIMEOUT_SECONDS) as client:
            return await self._fetch_jwk_set_with_client(client)

    async def _fetch_jwk_set_with_client(self, client: httpx.AsyncClient) -> jwt.PyJWKSet:
        discovery_url = f"{self._issuer_url}/.well-known/openid-configuration"
        try:
            discovery_resp = await client.get(discovery_url)
            discovery_resp.raise_for_status()
            discovery_data = discovery_resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AuthenticationError(
                f"Failed to fetch OIDC discovery metadata from {discovery_url}: {exc}"
            ) from exc

        if not isinstance(discovery_data, dict):
            raise AuthenticationError("OIDC discovery document must be a JSON object")

        jwks_uri = discovery_data.get("jwks_uri")
        if not isinstance(jwks_uri, str) or not jwks_uri.strip():
            raise AuthenticationError("OIDC discovery document missing valid 'jwks_uri'")

        try:
            jwks_resp = await client.get(jwks_uri.strip())
            jwks_resp.raise_for_status()
            jwks_payload = jwks_resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AuthenticationError(
                f"Failed to fetch OIDC JWKS from {jwks_uri.strip()}: {exc}"
            ) from exc

        if not isinstance(jwks_payload, dict) or not isinstance(jwks_payload.get("keys"), list):
            raise AuthenticationError("OIDC JWKS response missing 'keys' array")

        try:
            jwk_set = jwt.PyJWKSet.from_dict(jwks_payload)
        except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
            raise AuthenticationError(f"Invalid OIDC JWKS payload: {exc}") from exc

        if not jwk_set.keys:
            raise AuthenticationError("OIDC JWKS contains no usable signing keys")

        return jwk_set

    @staticmethod
    def _find_signing_key(jwk_set: jwt.PyJWKSet, kid: str | None) -> jwt.PyJWK | None:
        if kid is not None:
            for candidate in jwk_set.keys:
                if candidate.key_id == kid:
                    return candidate
            return None
        if len(jwk_set.keys) == 1:
            return jwk_set.keys[0]
        return None
