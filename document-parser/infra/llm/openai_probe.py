"""OpenAI-compatible key probe (#464, #468): is this key accepted, and does
the provider offer this model.

Implements the `LLMKeyProbe` port by listing the provider's models, which
reads nothing of a document and costs nothing. The model is looked up in the
list rather than fetched by id: ids hold a `/` at OpenRouter and Groq
(`openai/gpt-oss-120b`), which no route takes. Where the list answers without
a key (OpenRouter), the key is checked on its own route first.

Never raises: every failure is a result whose message says what to check,
and never repeats the key.
"""

from __future__ import annotations

import logging

import httpx

from domain.app_config import LLMHostProbeResult
from infra.llm.ollama_probe import BLOCKED_TARGET_ERROR, is_resolved_target_blocked
from infra.llm.openai_chat import OpenAIEndpoint, auth_headers, custom_endpoint, read_error

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(10.0)
# Gemini lists its models as `models/<id>`.
_ID_PREFIX = "models/"


class OpenAIProbe:
    """`LLMKeyProbe` over an OpenAI-compatible Models API. Without an
    endpoint, it is the "custom" provider's, at the address each check is
    given."""

    def __init__(
        self,
        endpoint: OpenAIEndpoint | None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._endpoint = endpoint
        self._transport = transport

    async def probe(
        self, api_key: str | None, model_id: str, *, base_url: str | None = None
    ) -> LLMHostProbeResult:
        endpoint = self._endpoint or custom_endpoint(base_url or "")
        # An address the admin typed is screened before any request, as the
        # Ollama probe screens its host (SSRF, MAJ-08a).
        if self._endpoint is None and is_resolved_target_blocked(endpoint.base_url):
            return LLMHostProbeResult(reachable=False, error=BLOCKED_TARGET_ERROR)
        name = endpoint.name
        root = endpoint.base_url.rstrip("/")
        headers = auth_headers(api_key)
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client:
                if endpoint.key_path:
                    checked = await client.get(f"{root}{endpoint.key_path}", headers=headers)
                    if checked.status_code != 200:
                        return self._refused(name, model_id, checked)
                response = await client.get(f"{root}/models", headers=headers)
        except httpx.TimeoutException:
            return LLMHostProbeResult(reachable=False, error=f"{name} took too long to answer.")
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            logger.warning("%s probe for %s failed: %s", name, model_id, type(exc).__name__)
            return LLMHostProbeResult(
                reachable=False, error=f"{name} could not be reached from the server."
            )
        if response.status_code == 404:
            # No model list there: the address is not an OpenAI-style API.
            return LLMHostProbeResult(
                reachable=False,
                error=f"No OpenAI-compatible API answers at {root}: check the address.",
            )
        if response.status_code != 200:
            return self._refused(name, model_id, response)
        offered = _model_ids(response)
        # An empty or unreadable list says nothing against the model.
        if offered and model_id not in offered:
            return LLMHostProbeResult(
                reachable=False,
                error=f"{name} accepted the key but does not offer the model {model_id}.",
            )
        return LLMHostProbeResult(reachable=True, models=[model_id])

    @staticmethod
    def _refused(name: str, model_id: str, response: httpx.Response) -> LLMHostProbeResult:
        logger.warning(
            "%s probe for %s answered %s: %s",
            name,
            model_id,
            response.status_code,
            read_error(response.content),
        )
        return LLMHostProbeResult(
            reachable=False, error=_explain(name, response.status_code, model_id)
        )


def _model_ids(response: httpx.Response) -> set[str]:
    """The ids of the models a `/models` answer lists; empty when it lists
    none or cannot be read."""
    try:
        data = response.json().get("data")
    except (ValueError, AttributeError):
        return set()
    if not isinstance(data, list):
        return set()
    ids = (item.get("id") for item in data if isinstance(item, dict))
    return {i.removeprefix(_ID_PREFIX) for i in ids if isinstance(i, str)}


def _explain(name: str, status: int, model_id: str) -> str:
    if status in (401, 403):
        return f"{name} refused this API key."
    if status == 404:
        return f"{name} does not know the model {model_id}, or this key cannot use it."
    if status == 429:
        return "This key is rate limited or out of quota. Try again in a moment."
    return f"{name} could not check this key. See the server log."
