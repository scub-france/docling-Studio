"""Domain identity primitives for multi-tenant authentication and authorization.

Pure standard-library value objects and domain errors representing the caller's
authenticated identity (`Principal`), deployment authentication modes, and claim
mapping presets. JWT decoding, JWKS fetching, and HTTP header extraction live in
infrastructure and API layers behind `domain.ports.TokenVerifier`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AuthMode = Literal["disabled", "fake-oidc", "oidc"]
ClaimPreset = Literal["standard", "zitadel"]


class AuthenticationError(Exception):
    """Raised when a bearer token is missing, malformed, expired, or untrusted."""

    http_status: int = 401


class MissingOrganizationError(AuthenticationError):
    """Raised when a valid token carries no tenant/organization claim."""

    http_status: int = 403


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
