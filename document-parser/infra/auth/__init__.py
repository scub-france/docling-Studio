"""OIDC JWKS verification and configurable claim mapping infrastructure."""

from __future__ import annotations

from infra.auth.claim_mapper import (
    DEFAULT_ORG_ID_CLAIMS,
    DEFAULT_ROLES_CLAIMS,
    ClaimMapper,
    lookup_claim,
    parse_claim_keys,
)
from infra.auth.oidc_verifier import (
    BearerTokenAuthenticator,
    DisabledTokenVerifier,
    OidcJwksTokenVerifier,
)

__all__ = [
    "DEFAULT_ORG_ID_CLAIMS",
    "DEFAULT_ROLES_CLAIMS",
    "BearerTokenAuthenticator",
    "ClaimMapper",
    "DisabledTokenVerifier",
    "OidcJwksTokenVerifier",
    "lookup_claim",
    "parse_claim_keys",
]
