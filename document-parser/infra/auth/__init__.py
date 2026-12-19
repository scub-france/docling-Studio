"""OIDC JWKS verification, configurable claim mapping, and dev Fake OIDC infrastructure."""

from __future__ import annotations

from infra.auth.claim_mapper import (
    DEFAULT_ORG_ID_CLAIMS,
    DEFAULT_ROLES_CLAIMS,
    ClaimMapper,
    lookup_claim,
    parse_claim_keys,
)
from infra.auth.fake_oidc import (
    DEFAULT_DEV_KID,
    DEFAULT_DEV_PERSONAS,
    DEV_PERSONA_GRANT_TYPE,
    DevPersona,
    FakeOidcProvider,
    create_fake_oidc_router,
)
from infra.auth.oidc_verifier import (
    BearerTokenAuthenticator,
    DisabledTokenVerifier,
    OidcJwksTokenVerifier,
)

__all__ = [
    "DEFAULT_DEV_KID",
    "DEFAULT_DEV_PERSONAS",
    "DEFAULT_ORG_ID_CLAIMS",
    "DEFAULT_ROLES_CLAIMS",
    "DEV_PERSONA_GRANT_TYPE",
    "BearerTokenAuthenticator",
    "ClaimMapper",
    "DevPersona",
    "DisabledTokenVerifier",
    "FakeOidcProvider",
    "OidcJwksTokenVerifier",
    "create_fake_oidc_router",
    "lookup_claim",
    "parse_claim_keys",
]
