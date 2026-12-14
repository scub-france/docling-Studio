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
from infra.llm.provider_errors import (
    TRANSPORT_ERRORS,
    describe_transport_error,
    read_error_message,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

_PULL_PATH = "/api/pull"
# A model of several GB takes minutes: no read timeout, only a connect one.
_TIMEOUT = httpx.Timeout(None, connect=5.0)


def _read_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _read_step(line: str) -> PullProgress | None:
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
        total=_read_count(payload.get("total")),
        completed=_read_count(payload.get("completed")),
    )


def _read_refusal(body: bytes, status_code: int) -> str:
    """What a refusal says: the runtime's `error`, else the HTTP status."""
    return read_error_message(body) or f"HTTP {status_code} on {_PULL_PATH}"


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
                        status="error", error=_read_refusal(await resp.aread(), resp.status_code)
                    )
                    return
                async for line in resp.aiter_lines():
                    step = _read_step(line) if line.strip() else None
                    if step is not None:
                        yield step
                        if step.error:
                            return
        except TRANSPORT_ERRORS as e:
            logger.debug("Model pull failed at %s: %s", host, e)
            yield PullProgress(status="error", error=describe_transport_error(e))
