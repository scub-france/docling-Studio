"""Authentication discovery and caller identity API (`/api/auth/*`).

Pure HTTP layer over `AppState.auth_config` and `CurrentPrincipalDep` — zero
imports from `infra` or `persistence`.
"""

from __future__ import annotations

from fastapi import APIRouter

from api import deps
from api.schemas import AuthConfigResponse, PrincipalResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/config", response_model=AuthConfigResponse)
@deps.public_endpoint
async def get_auth_config(state: deps.OptionalAppStateDep) -> AuthConfigResponse:
    """Return public OIDC bootstrap settings and (in `fake-oidc` mode) dev personas."""
    return AuthConfigResponse.from_mapping(state.auth_config)


@router.get("/me", response_model=PrincipalResponse)
async def get_current_user(principal: deps.CurrentPrincipalDep) -> PrincipalResponse:
    """Return the authenticated caller's `Principal` (or system default when disabled)."""
    return PrincipalResponse.from_principal(principal)
