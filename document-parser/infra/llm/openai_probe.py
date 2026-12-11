"""OpenAI key probe (#464): is this key accepted, and can it use this model.

Implements the `LLMKeyProbe` port with one call to the Models API, which
reads nothing of a document and costs nothing. Never raises: every failure
is a result whose message says what to check, and never repeats the key.
"""

from __future__ import annotations

import logging

import httpx

from domain.app_config import LLMHostProbeResult
from infra.llm.openai_chat import OPENAI_BASE_URL, read_error

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(10.0)


class OpenAIProbe:
    """`LLMKeyProbe` over OpenAI's Models API."""

    def __init__(
        self,
        *,
        base_url: str = OPENAI_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    async def probe(self, api_key: str, model_id: str) -> LLMHostProbeResult:
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client:
                response = await client.get(
                    f"{self._base_url}/models/{model_id}",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
        except httpx.TimeoutException:
            return LLMHostProbeResult(reachable=False, error="OpenAI took too long to answer.")
        except httpx.HTTPError as exc:
            logger.warning("OpenAI probe for %s failed: %s", model_id, type(exc).__name__)
            return LLMHostProbeResult(
                reachable=False, error="OpenAI could not be reached from the server."
            )
        if response.status_code == 200:
            return LLMHostProbeResult(reachable=True, models=[model_id])
        logger.warning(
            "OpenAI probe for %s answered %s: %s",
            model_id,
            response.status_code,
            read_error(response.content),
        )
        return LLMHostProbeResult(reachable=False, error=_explain(response.status_code, model_id))


def _explain(status: int, model_id: str) -> str:
    if status in (401, 403):
        return "OpenAI refused this API key."
    if status == 404:
        return f"OpenAI does not know the model {model_id}, or this key cannot use it."
    if status == 429:
        return "This key is rate limited or out of quota. Try again in a moment."
    return "OpenAI could not check this key. See the server log."
