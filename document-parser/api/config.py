"""Runtime configuration API (#317, #364) — HTTP layer over the config services.

DDD-granular routes (#269), one aggregate per path: the reasoning runtime
config (read, replace, reset to environment, probe an Ollama host) and the MCP
runtime config (read, replace, reset). The router only maps DTOs and
translates the services' typed errors (`http_status` hint) into responses —
the services own precedence, validation, persistence and the hot rebuild.
Zero imports from infra / persistence.
"""

from __future__ import annotations

from dataclasses import replace

from fastapi import APIRouter, Query

from api import deps
from api.errors import to_http_error
from api.schemas import (
    FeatureFlagAdminViewResponse,
    FeatureFlagOverrideUpsertRequest,
    McpConfigResponse,
    McpConfigUpdateRequest,
    ReasoningConfigResponse,
    ReasoningConfigUpdateRequest,
    ReasoningProbeRequest,
    ReasoningProbeResponse,
)
from domain.app_config import ReasoningConfig
from domain.mcp_config import McpRuntimeConfig
from services.app_config_service import AppConfigError

router = APIRouter(prefix="/api/config", tags=["config"])

_CONFIG_READ_ONLY_DETAIL = "Runtime configuration is read-only for this principal"


def _is_config_read_only(state: deps.AppState, flag_ctx: deps.FlagEvaluationContext) -> bool:
    if state.feature_flag_service is None:
        return False
    return not state.feature_flag_service.is_policy_enabled("admin.config_write", flag_ctx)


@router.get("/reasoning", response_model=ReasoningConfigResponse)
async def get_reasoning_config(
    service: deps.AppConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> ReasoningConfigResponse:
    view = await service.get_reasoning()
    if _is_config_read_only(state, flag_ctx) and not view.read_only:
        view = replace(view, read_only=True)
    return ReasoningConfigResponse.from_view(view)


@router.put("/reasoning", response_model=ReasoningConfigResponse)
async def put_reasoning_config(
    body: ReasoningConfigUpdateRequest,
    service: deps.AppConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> ReasoningConfigResponse:
    deps.ensure_flag_enabled(
        state,
        flag_ctx,
        "admin.config_write",
        detail=_CONFIG_READ_ONLY_DETAIL,
        status_code=403,
    )
    config = ReasoningConfig(
        enabled=body.enabled,
        ollama_host=body.ollama_host,
        model_id=body.model_id,
        max_iterations=body.max_iterations,
    )
    try:
        view = await service.update_reasoning(config)
    except AppConfigError as exc:
        # 400 (invalid values) / 403 (read-only deployment) — the service
        # carries the status hint, like `ReasoningServiceError`.
        raise to_http_error(exc) from exc
    return ReasoningConfigResponse.from_view(view)


@router.delete("/reasoning", response_model=ReasoningConfigResponse)
async def reset_reasoning_config(
    service: deps.AppConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> ReasoningConfigResponse:
    deps.ensure_flag_enabled(
        state,
        flag_ctx,
        "admin.config_write",
        detail=_CONFIG_READ_ONLY_DETAIL,
        status_code=403,
    )
    try:
        view = await service.reset_reasoning()
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return ReasoningConfigResponse.from_view(view)


@router.post("/reasoning/test", response_model=ReasoningProbeResponse)
async def test_reasoning_connection(
    body: ReasoningProbeRequest,
    service: deps.AppConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> ReasoningProbeResponse:
    deps.ensure_flag_enabled(
        state,
        flag_ctx,
        "admin.config_write",
        detail=_CONFIG_READ_ONLY_DETAIL,
        status_code=403,
    )
    try:
        result = await service.test_connection(body.host)
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return ReasoningProbeResponse.from_result(result)


@router.get("/mcp", response_model=McpConfigResponse)
async def get_mcp_config(
    service: deps.McpConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> McpConfigResponse:
    view = await service.get_config()
    if _is_config_read_only(state, flag_ctx) and not view.read_only:
        view = replace(view, read_only=True)
    return McpConfigResponse.from_view(view)


@router.put("/mcp", response_model=McpConfigResponse)
async def put_mcp_config(
    body: McpConfigUpdateRequest,
    service: deps.McpConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> McpConfigResponse:
    deps.ensure_flag_enabled(
        state,
        flag_ctx,
        "admin.config_write",
        detail=_CONFIG_READ_ONLY_DETAIL,
        status_code=403,
    )
    config = McpRuntimeConfig(
        max_rounds=body.max_rounds,
        max_read_tokens=body.max_read_tokens,
        studio_base_url=body.studio_base_url,
        enabled=body.enabled,
    )
    try:
        view = await service.update_config(config)
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return McpConfigResponse.from_view(view)


@router.delete("/mcp", response_model=McpConfigResponse)
async def reset_mcp_config(
    service: deps.McpConfigServiceDep,
    state: deps.AppStateDep,
    flag_ctx: deps.FlagContextDep,
) -> McpConfigResponse:
    deps.ensure_flag_enabled(
        state,
        flag_ctx,
        "admin.config_write",
        detail=_CONFIG_READ_ONLY_DETAIL,
        status_code=403,
    )
    try:
        view = await service.reset_config()
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return McpConfigResponse.from_view(view)


@router.get("/feature-flags", response_model=FeatureFlagAdminViewResponse)
async def get_feature_flags_admin(
    principal: deps.CurrentPrincipalDep,
    service: deps.FeatureFlagAdminServiceDep,
    scope_type: str | None = Query(default=None, alias="scopeType"),
    org_id: str | None = Query(default=None, alias="orgId"),
    user_id: str | None = Query(default=None, alias="userId"),
) -> FeatureFlagAdminViewResponse:
    """Inspect all catalog flags, preconditions, capabilities, and visible runtime overrides."""
    try:
        view = await service.get_view(
            principal,
            scope_type=scope_type,
            org_id=org_id,
            user_id=user_id,
        )
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return FeatureFlagAdminViewResponse.from_view(view)


@router.put("/feature-flags/overrides", response_model=FeatureFlagAdminViewResponse)
async def put_feature_flag_override(
    body: FeatureFlagOverrideUpsertRequest,
    principal: deps.CurrentPrincipalDep,
    service: deps.FeatureFlagAdminServiceDep,
) -> FeatureFlagAdminViewResponse:
    """Create or update a persisted runtime feature-flag override and hot-reload OpenFeature."""
    try:
        view = await service.upsert_override(
            principal,
            scope_type=body.scope_type,
            org_id=body.org_id,
            user_id=body.user_id,
            flag_key=body.flag_key,
            value=body.value,
        )
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return FeatureFlagAdminViewResponse.from_view(view)


@router.delete("/feature-flags/overrides", response_model=FeatureFlagAdminViewResponse)
async def delete_feature_flag_overrides(
    principal: deps.CurrentPrincipalDep,
    service: deps.FeatureFlagAdminServiceDep,
    scope_type: str = Query(alias="scopeType"),
    org_id: str = Query(default="", alias="orgId"),
    user_id: str = Query(default="", alias="userId"),
    flag_key: str | None = Query(default=None, alias="flagKey"),
) -> FeatureFlagAdminViewResponse:
    """Delete one flag override or reset every override in the selected scope."""
    try:
        view = await service.delete_overrides(
            principal,
            scope_type=scope_type,
            org_id=org_id,
            user_id=user_id,
            flag_key=flag_key,
        )
    except AppConfigError as exc:
        raise to_http_error(exc) from exc
    return FeatureFlagAdminViewResponse.from_view(view)
