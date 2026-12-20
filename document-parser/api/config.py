"""Runtime configuration API (#317, #364) — HTTP layer over the config services.

DDD-granular routes (#269), one aggregate per path: the Ask model config
under `/ask` (read, replace, reset to environment, probe a local runtime,
check a hosted key, pull a model) and the MCP runtime config under `/mcp`
(read, replace, reset). The router only maps DTOs — the
services own precedence, validation, persistence and the hot rebuild.
Zero imports from infra / persistence.

Every refusal of a config service is an `AppConfigError` carrying its
`http_status`: the app's error handlers (`api/errors.py`) answer it. The
model pull is refused before its stream opens; a failure past that point is
a step of the stream.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from api import deps
from api.schemas import (
    AskModelConfigResponse,
    AskModelConfigUpdateRequest,
    AskModelProbeRequest,
    AskModelProbeResponse,
    KeyProbeRequest,
    McpConfigResponse,
    McpConfigUpdateRequest,
    ModelPullRequest,
    ModelPullStepResponse,
)
from domain.app_config import HOSTED_PROVIDERS, AskModelConfig
from domain.authorization import Action, Resource
from domain.mcp_config import McpRuntimeConfig

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.app_config import PullProgress


router = APIRouter(prefix="/api/config", tags=["config"])

# Reads require `settings:read`; every write to runtime settings, and the
# buttons that make the server call out, require `settings:manage` (#466).
_SETTINGS_READ = [Depends(deps.RequirePermission(Action.READ, Resource.SETTINGS))]
_ADMIN_ONLY = [Depends(deps.RequirePermission(Action.MANAGE, Resource.SETTINGS))]


@router.post("/unlock", status_code=204, dependencies=_ADMIN_ONLY)
async def unlock_settings() -> None:
    """Check an admin token (#466): 204 when it unlocks Settings, 401 when
    it does not. A server without a token unlocks for anyone."""


@router.get("/ask", response_model=AskModelConfigResponse, dependencies=_SETTINGS_READ)
async def get_ask_model_config(
    service: deps.AppConfigServiceDep, admin: deps.SettingsAdminDep
) -> AskModelConfigResponse:
    return AskModelConfigResponse.from_view(await service.get_ask_model(), locked=not admin)


@router.put("/ask", response_model=AskModelConfigResponse, dependencies=_ADMIN_ONLY)
async def put_ask_model_config(
    body: AskModelConfigUpdateRequest, service: deps.AppConfigServiceDep
) -> AskModelConfigResponse:
    config = AskModelConfig(
        enabled=body.enabled,
        ollama_host=body.ollama_host,
        ollama_model=body.ollama_model,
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
    view = await service.update_ask_model(config, typed_keys)
    return AskModelConfigResponse.from_view(view)


@router.delete("/ask", response_model=AskModelConfigResponse, dependencies=_ADMIN_ONLY)
async def reset_ask_model_config(service: deps.AppConfigServiceDep) -> AskModelConfigResponse:
    view = await service.reset_ask_model()
    return AskModelConfigResponse.from_view(view)


@router.post("/ask/test", response_model=AskModelProbeResponse, dependencies=_ADMIN_ONLY)
async def test_local_runtime(
    body: AskModelProbeRequest, service: deps.AppConfigServiceDep
) -> AskModelProbeResponse:
    result = await service.test_connection(body.host)
    return AskModelProbeResponse.from_result(result)


@router.post("/ask/test-key", response_model=AskModelProbeResponse, dependencies=_ADMIN_ONLY)
async def test_provider_key(
    body: KeyProbeRequest, service: deps.AppConfigServiceDep
) -> AskModelProbeResponse:
    """Check the key and the model of a hosted provider (#464). A refused key
    is a 200 with `reachable: false`, like an unreachable host."""
    result = await service.test_key(body.provider, body.model, body.api_key, body.base_url)
    return AskModelProbeResponse.from_result(result)


@router.post("/ask/pull", dependencies=_ADMIN_ONLY)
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


@router.get("/mcp", response_model=McpConfigResponse, dependencies=_SETTINGS_READ)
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
