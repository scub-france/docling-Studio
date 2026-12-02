"""OpenFeature Remote Evaluation Protocol (OFREP v1) endpoints (`/api/ofrep/v1/evaluate/*`).

Enforces strict tenant anti-spoofing: `targeting_key`, `org_id`, `user_id`,
`roles`, and `deployment_mode` are always derived from `CurrentPrincipalDep`
and `AppState.deployment_mode`, never from client-supplied request JSON.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from api import deps  # noqa: TC001
from api.schemas import OfrepBulkEvaluationResponse, OfrepFlagEvaluationResponse
from domain.feature_flags import FlagEvaluationContext

if TYPE_CHECKING:
    from domain.feature_flags import FlagValue
    from domain.identity import Principal

router = APIRouter(prefix="/api/ofrep/v1/evaluate", tags=["feature-flags"])

_RESERVED_CONTEXT_KEYS: frozenset[str] = frozenset(
    {
        "targetingKey",
        "targeting_key",
        "org_id",
        "orgId",
        "organization_id",
        "organization",
        "tenant_id",
        "user_id",
        "userId",
        "sub",
        "roles",
        "role",
        "groups",
        "deployment_mode",
        "deploymentMode",
    }
)


class _OfrepParseError(Exception):
    """Raised when an incoming OFREP evaluation request body is malformed."""


def _sanitize_extra_attributes(raw_context: Mapping[str, object]) -> dict[str, FlagValue]:
    extra: dict[str, FlagValue] = {}
    for key, value in raw_context.items():
        if not isinstance(key, str) or key in _RESERVED_CONTEXT_KEYS:
            continue
        if isinstance(value, (bool, str, int, float)):
            extra[key] = value
    return extra


async def _build_verified_context(
    request: Request,
    principal: Principal,
    deployment_mode: str,
) -> FlagEvaluationContext:
    raw_bytes = await request.body()
    extra: dict[str, FlagValue] = {}

    if raw_bytes and raw_bytes.strip():
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _OfrepParseError(f"Malformed JSON request body: {exc}") from exc

        if not isinstance(payload, Mapping):
            raise _OfrepParseError("OFREP request body must be a JSON object")

        raw_context = payload.get("context")
        if raw_context is not None:
            if not isinstance(raw_context, Mapping):
                raise _OfrepParseError("OFREP 'context' field must be a JSON object")
            extra = _sanitize_extra_attributes(raw_context)

    return FlagEvaluationContext.from_principal(
        principal,
        deployment_mode=deployment_mode,
        extra=extra,
    )


@router.post("/flags", response_model=OfrepBulkEvaluationResponse)
async def evaluate_all_flags(
    request: Request,
    principal: deps.CurrentPrincipalDep,
    service: deps.FeatureFlagServiceDep,
    state: deps.AppStateDep,
) -> OfrepBulkEvaluationResponse | Response:
    """Evaluate all registered feature flags for the authenticated principal's tenant."""
    try:
        verified_ctx = await _build_verified_context(
            request,
            principal,
            state.deployment_mode,
        )
    except _OfrepParseError as exc:
        return JSONResponse(
            status_code=400,
            content={"errorCode": "PARSE_ERROR", "errorDetails": str(exc)},
        )

    resolutions = service.evaluate_all(verified_ctx)
    return OfrepBulkEvaluationResponse(
        flags=[OfrepFlagEvaluationResponse.from_resolution(res) for res in resolutions.values()]
    )


@router.post("/flags/{key}", response_model=OfrepFlagEvaluationResponse)
async def evaluate_single_flag(
    key: str,
    request: Request,
    principal: deps.CurrentPrincipalDep,
    service: deps.FeatureFlagServiceDep,
    state: deps.AppStateDep,
) -> OfrepFlagEvaluationResponse | Response:
    """Evaluate a single feature flag for the authenticated principal's tenant."""
    try:
        verified_ctx = await _build_verified_context(
            request,
            principal,
            state.deployment_mode,
        )
    except _OfrepParseError as exc:
        return JSONResponse(
            status_code=400,
            content={"key": key, "errorCode": "PARSE_ERROR", "errorDetails": str(exc)},
        )

    try:
        resolution = service.evaluate_flag(key, verified_ctx)
    except KeyError:
        return JSONResponse(
            status_code=404,
            content={
                "key": key,
                "errorCode": "FLAG_NOT_FOUND",
                "errorDetails": f"Unknown feature flag '{key}'",
            },
        )

    return OfrepFlagEvaluationResponse.from_resolution(resolution)
