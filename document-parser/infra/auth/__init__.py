"""OIDC JWKS verification, multi-IdP claim mapping, and dev Fake OIDC infrastructure."""

from __future__ import annotations

from infra.auth.claim_mapper import (
    ZITADEL_ORG_ID_CLAIM,
    ZITADEL_PROJECT_ROLES_CLAIM,
    ZITADEL_RESOURCE_OWNER_CLAIM,
    ClaimMapper,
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
    "DEV_PERSONA_GRANT_TYPE",
    "ZITADEL_ORG_ID_CLAIM",
    "ZITADEL_PROJECT_ROLES_CLAIM",
    "ZITADEL_RESOURCE_OWNER_CLAIM",
    "BearerTokenAuthenticator",
    "ClaimMapper",
    "DevPersona",
    "DisabledTokenVerifier",
    "FakeOidcProvider",
    "OidcJwksTokenVerifier",
    "create_fake_oidc_router",
]
