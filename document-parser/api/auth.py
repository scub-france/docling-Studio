"""Authentication discovery, caller identity, and scoped API key CRUD (`/api/auth/*`).

Pure HTTP layer over `AppState.auth_config`, `CurrentPrincipalDep`, and
`ApiKeyServiceDep` — zero imports from `infra` or `persistence`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from api import deps
from api.schemas import (
    ApiKeyCreateRequest,
    ApiKeyCreateResponse,
    ApiKeyMetadataResponse,
    AuthConfigResponse,
    PrincipalResponse,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/config", response_model=AuthConfigResponse)
@deps.public_endpoint
async def get_auth_config(state: deps.OptionalAppStateDep) -> AuthConfigResponse:
    """Return public OIDC bootstrap settings and (in `fake-oidc` mode) dev personas."""
    return AuthConfigResponse.from_mapping(state.auth_config)


@router.get("/me", response_model=PrincipalResponse)
@deps.authenticated_only_endpoint
async def get_current_user(
    principal: deps.CurrentPrincipalDep,
    scope: deps.CurrentAccessScopeDep,
) -> PrincipalResponse:
    """Return the authenticated caller's `Principal` and effective permissions."""
    return PrincipalResponse.from_principal(principal, scope=scope)


@router.post(
    "/tokens",
    response_model=ApiKeyCreateResponse,
    status_code=201,
)
async def create_api_key(
    payload: ApiKeyCreateRequest,
    service: deps.ApiKeyServiceDep,
) -> ApiKeyCreateResponse:
    """Mint an org-scoped API key, returning the plaintext `token` exactly once."""
    issued = await service.create_key(
        name=payload.name,
        permissions=payload.permissions,
        expires_at=payload.expires_at,
        workspace_id=payload.workspace_id,
    )
    return ApiKeyCreateResponse.from_issued(issued)


@router.get(
    "/tokens",
    response_model=list[ApiKeyMetadataResponse],
)
async def list_api_keys(
    service: deps.ApiKeyServiceDep,
    include_revoked: Annotated[bool, Query(alias="includeRevoked")] = True,
) -> list[ApiKeyMetadataResponse]:
    """List metadata for API keys belonging to the caller's organization."""
    keys = await service.list_keys(include_revoked=include_revoked)
    return [ApiKeyMetadataResponse.from_api_key(key) for key in keys]


@router.delete(
    "/tokens/{token_id}",
    response_model=ApiKeyMetadataResponse,
)
async def revoke_api_key(
    token_id: str,
    service: deps.ApiKeyServiceDep,
) -> ApiKeyMetadataResponse:
    """Revoke an organization-scoped API key by ID."""
    revoked = await service.revoke_key(token_id)
    return ApiKeyMetadataResponse.from_api_key(revoked)
