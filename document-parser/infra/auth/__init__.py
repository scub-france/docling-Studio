"""OIDC JWKS verification and multi-IdP claim mapping infrastructure."""

from __future__ import annotations

from infra.auth.claim_mapper import (
    ZITADEL_ORG_ID_CLAIM,
    ZITADEL_PROJECT_ROLES_CLAIM,
    ZITADEL_RESOURCE_OWNER_CLAIM,
    ClaimMapper,
)
from infra.auth.oidc_verifier import (
    BearerTokenAuthenticator,
    DisabledTokenVerifier,
    OidcJwksTokenVerifier,
)

__all__ = [
    "ZITADEL_ORG_ID_CLAIM",
    "ZITADEL_PROJECT_ROLES_CLAIM",
    "ZITADEL_RESOURCE_OWNER_CLAIM",
    "BearerTokenAuthenticator",
    "ClaimMapper",
    "DisabledTokenVerifier",
    "OidcJwksTokenVerifier",
]
