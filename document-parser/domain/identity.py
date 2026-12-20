"""Domain identity primitives for multi-tenant authentication and authorization.

Pure standard-library value objects and domain errors representing the caller's
authenticated identity (`Principal`), transport-agnostic `RequestCredentials`,
deployment authentication modes. JWT decoding, JWKS fetching, and HTTP header
extraction live in infrastructure and API layers behind
`domain.ports.RequestAuthenticator` and `domain.ports.TokenVerifier`.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from domain.authorization import Permission

AuthMode = Literal["disabled", "fake-oidc", "oidc"]

API_KEY_PREFIX = "dsk_"
API_KEY_DISPLAY_SUFFIX_LEN = 8
_API_KEY_SECRET_BYTES = 32


def hash_api_key(plaintext_key: str) -> str:
    """Return the lowercase SHA-256 hex digest of a plaintext API key."""
    return hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()


def is_api_key_token(token: str | None, *, prefix: str = API_KEY_PREFIX) -> bool:
    """Return True when `token` looks like a Docling Studio API key (`dsk_...`)."""
    if token is None:
        return False
    stripped = token.strip()
    return bool(prefix) and stripped.startswith(prefix)


def generate_api_key_secret(*, prefix: str = API_KEY_PREFIX) -> tuple[str, str, str]:
    """Mint a high-entropy API key returning `(plaintext_key, key_prefix, key_hash)`."""
    raw_secret = secrets.token_urlsafe(_API_KEY_SECRET_BYTES)
    plaintext_key = f"{prefix}{raw_secret}"
    key_prefix = plaintext_key[: len(prefix) + API_KEY_DISPLAY_SUFFIX_LEN]
    return plaintext_key, key_prefix, hash_api_key(plaintext_key)


class AuthenticationError(Exception):
    """Raised when credentials are missing, malformed, expired, or untrusted."""

    http_status: int = 401


class MissingOrganizationError(AuthenticationError):
    """Raised when valid credentials carry no tenant/organization context."""

    http_status: int = 403


@dataclass(frozen=True)
class RequestCredentials:
    """Transport-agnostic credentials extracted from an incoming request.

    Allows `RequestAuthenticator` implementations to authenticate via bearer
    tokens, trusted reverse-proxy headers (e.g. `oauth2-proxy`), or API keys
    without coupling HTTP framework types into domain or infrastructure ports.
    """

    bearer_token: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict)

    def header(self, name: str) -> str | None:
        """Case-insensitive header lookup."""
        target = name.lower()
        for key, value in self.headers.items():
            if key.lower() == target:
                return value
        return None


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity resolved for a single request or task."""

    user_id: str
    org_id: str
    roles: frozenset[str] = frozenset()
    email: str | None = None
    display_name: str | None = None
    issuer: str | None = None
    allowed_permissions: frozenset[Permission] | None = None
    api_key_id: str | None = None
    workspace_id: str | None = None

    @property
    def subject_key(self) -> str:
        """Globally scoped subject identifier (`issuer|user_id` when issuer is set)."""
        return f"{self.issuer}|{self.user_id}" if self.issuer else self.user_id

    @classmethod
    def system_default(
        cls,
        *,
        org_id: str = "default",
        user_id: str = "system",
    ) -> Principal:
        """Fallback principal used when `AUTH_MODE=disabled` or in local CLI tasks."""
        return cls(user_id=user_id, org_id=org_id)


def _ensure_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@dataclass(frozen=True)
class ScopedApiKey:
    """Organization-scoped M2M API key metadata and SHA-256 verifier hash.

    Plaintext secrets are never stored on this entity; only `key_prefix` (for
    human identification) and `key_hash` (SHA-256 hex digest) are persisted.
    """

    id: str
    key_prefix: str
    key_hash: str = field(repr=False)
    org_id: str
    created_by_user_id: str
    allowed_permissions: frozenset[Permission]
    name: str
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    prefix: str = API_KEY_PREFIX
    workspace_id: str | None = None

    @property
    def is_revoked(self) -> bool:
        """Return `True` when this API key has been revoked."""
        return self.revoked_at is not None

    def is_expired(self, *, now: datetime | None = None) -> bool:
        """Return `True` when `expires_at` is set and has elapsed at `now`."""
        if self.expires_at is None:
            return False
        current = datetime.now(UTC) if now is None else _ensure_utc(now)
        return current >= _ensure_utc(self.expires_at)

    def is_active(self, *, now: datetime | None = None) -> bool:
        """Return `True` iff this API key is neither revoked nor expired."""
        return not self.is_revoked and not self.is_expired(now=now)


@dataclass(frozen=True)
class IssuedApiKey:
    """One-time result of minting a `ScopedApiKey`, pairing metadata with plaintext secret."""

    api_key: ScopedApiKey
    plaintext_key: str = field(repr=False)
