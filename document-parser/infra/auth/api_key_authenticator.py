"""Scoped API key and composite `RequestAuthenticator` strategies.

`ApiKeyAuthenticator` validates `dsk_...` bearer tokens or `X-API-Key` headers
against stored SHA-256 hashes, enforces revocation and expiration, and returns a
`Principal` carrying the key's declared `allowed_permissions` constraint.

`CompositeRequestAuthenticator` chains an OIDC bearer authenticator with an
optional `ApiKeyAuthenticator` behind the single `RequestAuthenticator` port.
"""

from __future__ import annotations

import hmac
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from domain.identity import (
    API_KEY_PREFIX,
    AuthenticationError,
    MissingOrganizationError,
    Principal,
    hash_api_key,
    is_api_key_token,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from domain.identity import RequestCredentials
    from domain.ports import ApiKeyRepository, RequestAuthenticator

API_KEY_HEADER = "x-api-key"


class ApiKeyAuthenticator:
    """`RequestAuthenticator` validating organization-scoped `dsk_...` API keys."""

    def __init__(
        self,
        repo: ApiKeyRepository,
        *,
        prefix: str = API_KEY_PREFIX,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not prefix:
            raise ValueError("API key prefix must not be empty")
        self._repo = repo
        self._prefix = prefix
        self._clock = clock

    def can_handle(self, credentials: RequestCredentials) -> bool:
        """True when `credentials` presents `X-API-Key` or a `dsk_...` bearer token."""
        if credentials.header(API_KEY_HEADER) is not None:
            return True
        return is_api_key_token(credentials.bearer_token, prefix=self._prefix)

    def _extract_raw_key(self, credentials: RequestCredentials) -> str | None:
        header_value = credentials.header(API_KEY_HEADER)
        if header_value is not None:
            cleaned = header_value.strip()
            return cleaned or None
        if is_api_key_token(credentials.bearer_token, prefix=self._prefix):
            assert credentials.bearer_token is not None
            return credentials.bearer_token.strip()
        return None

    async def authenticate(self, credentials: RequestCredentials) -> Principal:
        """Validate the API key's SHA-256 digest, revocation, and expiry."""
        raw_key = self._extract_raw_key(credentials)
        if raw_key is None:
            raise AuthenticationError("Missing API key")
        if not raw_key.startswith(self._prefix) or len(raw_key) <= len(self._prefix):
            raise AuthenticationError("Invalid API key")

        digest = hash_api_key(raw_key)
        record = await self._repo.find_by_hash(digest)
        if record is None or not hmac.compare_digest(record.key_hash, digest):
            raise AuthenticationError("Invalid API key")

        if record.is_revoked:
            raise AuthenticationError("API key has been revoked")

        now = self._clock() if self._clock is not None else datetime.now(UTC)
        if record.is_expired(now=now):
            raise AuthenticationError("API key has expired")

        org_id = record.org_id.strip()
        if not org_id:
            raise MissingOrganizationError("API key has no organization context")

        return Principal(
            user_id=f"apikey:{record.id}",
            org_id=org_id,
            roles=frozenset(),
            display_name=record.name,
            issuer="api-key",
            allowed_permissions=record.allowed_permissions,
            api_key_id=record.id,
            workspace_id=record.workspace_id,
        )


class CompositeRequestAuthenticator:
    """`RequestAuthenticator` chaining Bearer JWT auth with optional API key auth.

    When `api_key_authenticator` is wired and `can_handle(credentials)` is True
    (`X-API-Key` header or `dsk_...` bearer token), authentication runs strictly
    through `api_key_authenticator` with no silent fallback to JWT or anonymous
    access. Otherwise it delegates to `bearer_authenticator`.
    """

    def __init__(
        self,
        bearer_authenticator: RequestAuthenticator,
        api_key_authenticator: ApiKeyAuthenticator | None = None,
    ) -> None:
        self._bearer_authenticator = bearer_authenticator
        self._api_key_authenticator = api_key_authenticator

    @property
    def api_keys_enabled(self) -> bool:
        """Whether API key authentication is active on this composite chain."""
        return self._api_key_authenticator is not None

    async def authenticate(self, credentials: RequestCredentials) -> Principal:
        if self._api_key_authenticator is not None and self._api_key_authenticator.can_handle(
            credentials
        ):
            return await self._api_key_authenticator.authenticate(credentials)
        return await self._bearer_authenticator.authenticate(credentials)
