"""Model download through a local runtime's `POST /api/pull` (#470).

Implements the `ModelPuller` port for Ollama and for Tetra (`llvq`), which
speaks the same API: both stream NDJSON lines of `status`, and `total` and
`completed` in bytes while a file comes down, and `error` when they stop.
Never raises: every failure ends the stream with an error step. The target
is screened like the probe's (SSRF guard), before any request.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

import httpx

from domain.app_config import PullProgress
from infra.llm.ollama_probe import BLOCKED_TARGET_ERROR, is_resolved_target_blocked

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

_PULL_PATH = "/api/pull"
# A model of several GB takes minutes: no read timeout, only a connect one.
_TIMEOUT = httpx.Timeout(None, connect=5.0)


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _step(line: str) -> PullProgress | None:
    """One NDJSON line as a step, or None when it is not one."""
    try:
        payload = json.loads(line)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("error"):
        return PullProgress(status="error", error=str(payload["error"]))
    return PullProgress(
        status=str(payload.get("status") or ""),
        total=_count(payload.get("total")),
        completed=_count(payload.get("completed")),
    )


def _error_of(body: bytes, status_code: int) -> str:
    """What a refusal says: the runtime's `error`, else the HTTP status."""
    try:
        payload = json.loads(body)
        if isinstance(payload, dict) and payload.get("error"):
            return str(payload["error"])
    except ValueError:
        pass
    return f"HTTP {status_code} on {_PULL_PATH}"


class OllamaPuller:
    """httpx implementation of `ModelPuller`, for Ollama and Tetra."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def pull(self, host: str, model: str) -> AsyncIterator[PullProgress]:
        if is_resolved_target_blocked(host):
            yield PullProgress(status="error", error=BLOCKED_TARGET_ERROR)
            return
        url = f"{host.rstrip('/')}{_PULL_PATH}"
        try:
            async with (
                httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client,
                client.stream("POST", url, json={"model": model, "stream": True}) as resp,
            ):
                if resp.status_code != 200:
                    yield PullProgress(
                        status="error", error=_error_of(await resp.aread(), resp.status_code)
                    )
                    return
                async for line in resp.aiter_lines():
                    step = _step(line) if line.strip() else None
                    if step is not None:
                        yield step
                        if step.error:
                            return
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            logger.debug("Model pull failed at %s: %s", host, e)
            yield PullProgress(status="error", error=str(e) or type(e).__name__)
