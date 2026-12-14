"""Runtime configuration API (#317, #364) — HTTP layer over the config services.

DDD-granular routes (#269), one aggregate per path: the reasoning runtime
config (read, replace, reset to environment, probe an Ollama host) and the MCP
runtime config (read, replace, reset). The router only maps DTOs and
translates the services' typed errors (`http_status` hint) into responses —
the services own precedence, validation, persistence and the hot rebuild.
Zero imports from infra / persistence.

Every route here calls a config service, and every refusal of one is an
`AppConfigError`: the route class translates it, once for the router.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute

from api import deps
from api.errors import to_http_error
from api.schemas import (
    KeyProbeRequest,
    McpConfigResponse,
    McpConfigUpdateRequest,
    ModelPullRequest,
    ModelPullStepResponse,
    ReasoningConfigResponse,
    ReasoningConfigUpdateRequest,
    ReasoningProbeRequest,
    ReasoningProbeResponse,
)
from domain.app_config import HOSTED_PROVIDERS, ReasoningConfig
from domain.mcp_config import McpRuntimeConfig
from services.app_config_service import AppConfigError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Coroutine
    from typing import Any

    from fastapi import Request, Response

    from domain.app_config import PullProgress


class _ConfigRoute(APIRoute):
    """A route whose service refusals become HTTP errors: 400 for invalid
    values, 403 on a read-only deployment, as the error's `http_status` says."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def handle_config_errors(request: Request) -> Response:
            try:
                return await handle(request)
            except AppConfigError as exc:
                raise to_http_error(exc) from exc

        return handle_config_errors


router = APIRouter(prefix="/api/config", tags=["config"], route_class=_ConfigRoute)

# Every write to the runtime settings, and the buttons that make the server
# call out, need the admin token when the server has one (#466).
_ADMIN_ONLY = [Depends(deps.require_settings_admin)]


@router.post("/unlock", status_code=204, dependencies=_ADMIN_ONLY)
async def unlock_settings() -> None:
    """Check an admin token (#466): 204 when it unlocks Settings, 401 when
    it does not. A server without a token unlocks for anyone."""


@router.get("/reasoning", response_model=ReasoningConfigResponse)
async def get_reasoning_config(
    service: deps.AppConfigServiceDep, admin: deps.SettingsAdminDep
) -> ReasoningConfigResponse:
    return ReasoningConfigResponse.from_view(await service.get_reasoning(), locked=not admin)


@router.put("/reasoning", response_model=ReasoningConfigResponse, dependencies=_ADMIN_ONLY)
async def put_reasoning_config(
    body: ReasoningConfigUpdateRequest, service: deps.AppConfigServiceDep
) -> ReasoningConfigResponse:
    config = ReasoningConfig(
        enabled=body.enabled,
        ollama_host=body.ollama_host,
        model_id=body.model_id,
        max_iterations=body.max_iterations,
        provider=body.provider,  # type: ignore[arg-type]  # the service validates it
        # A provider the body leaves out keeps its model (the service fills
        # it in from the config in effect); an unknown id is ignored.
        hosted_models={
            name: model for name, model in body.models.items() if name in HOSTED_PROVIDERS
        },
        custom_base_url=body.custom_base_url,
        tetra_host=body.tetra_host,
        tetra_model=body.tetra_model,
    )
    typed_keys = {name: body.api_keys.get(name) for name in HOSTED_PROVIDERS}
    view = await service.update_reasoning(config, typed_keys)
    return ReasoningConfigResponse.from_view(view)


@router.delete("/reasoning", response_model=ReasoningConfigResponse, dependencies=_ADMIN_ONLY)
async def reset_reasoning_config(service: deps.AppConfigServiceDep) -> ReasoningConfigResponse:
    view = await service.reset_reasoning()
    return ReasoningConfigResponse.from_view(view)


@router.post("/reasoning/test", response_model=ReasoningProbeResponse, dependencies=_ADMIN_ONLY)
async def test_reasoning_connection(
    body: ReasoningProbeRequest, service: deps.AppConfigServiceDep
) -> ReasoningProbeResponse:
    result = await service.test_connection(body.host)
    return ReasoningProbeResponse.from_result(result)


@router.post("/reasoning/test-key", response_model=ReasoningProbeResponse, dependencies=_ADMIN_ONLY)
async def test_provider_key(
    body: KeyProbeRequest, service: deps.AppConfigServiceDep
) -> ReasoningProbeResponse:
    """Check the key and the model of a hosted provider (#464). A refused key
    is a 200 with `reachable: false`, like an unreachable host."""
    result = await service.test_key(body.provider, body.model, body.api_key, body.base_url)
    return ReasoningProbeResponse.from_result(result)


@router.post("/reasoning/pull", dependencies=_ADMIN_ONLY)
async def pull_model(
    body: ModelPullRequest, service: deps.AppConfigServiceDep
) -> StreamingResponse:
    """Download a model into a local runtime, Ollama or Tetra (#470), as an
    NDJSON stream of `ModelPullStepResponse`. A refused request is a 400 or
    a 403 before the stream; a runtime that fails mid-way ends the stream
    with a step carrying `error`. Closing the connection stops the download."""
    steps = service.pull_model(body.provider, body.host, body.model)
    # nginx buffers /api/ (the images' proxy): this one goes through as it comes.
    return StreamingResponse(
        _stream_ndjson(steps),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no"},
    )


async def _stream_ndjson(steps: AsyncIterator[PullProgress]) -> AsyncIterator[str]:
    async for step in steps:
        yield ModelPullStepResponse.from_progress(step).model_dump_json(by_alias=True) + "\n"


@router.get("/mcp", response_model=McpConfigResponse)
async def get_mcp_config(
    service: deps.McpConfigServiceDep, admin: deps.SettingsAdminDep
) -> McpConfigResponse:
    return McpConfigResponse.from_view(await service.get_config(), locked=not admin)


@router.put("/mcp", response_model=McpConfigResponse, dependencies=_ADMIN_ONLY)
async def put_mcp_config(
    body: McpConfigUpdateRequest, service: deps.McpConfigServiceDep
) -> McpConfigResponse:
    config = McpRuntimeConfig(
        max_rounds=body.max_rounds,
        max_read_tokens=body.max_read_tokens,
        studio_base_url=body.studio_base_url,
        enabled=body.enabled,
    )
    view = await service.update_config(config)
    return McpConfigResponse.from_view(view)


@router.delete("/mcp", response_model=McpConfigResponse, dependencies=_ADMIN_ONLY)
async def reset_mcp_config(service: deps.McpConfigServiceDep) -> McpConfigResponse:
    view = await service.reset_config()
    return McpConfigResponse.from_view(view)
