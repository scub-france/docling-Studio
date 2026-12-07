"""Domain identity primitives for multi-tenant authentication and authorization.

Pure standard-library value objects and domain errors representing the caller's
authenticated identity (`Principal`), transport-agnostic `RequestCredentials`,
deployment authentication modes, and claim mapping presets. JWT decoding, JWKS
fetching, and HTTP header extraction live in infrastructure and API layers behind
`domain.ports.RequestAuthenticator` and `domain.ports.TokenVerifier`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

AuthMode = Literal["disabled", "fake-oidc", "oidc"]
ClaimPreset = Literal["standard", "zitadel"]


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
