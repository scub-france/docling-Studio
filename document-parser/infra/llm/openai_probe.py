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
from infra.llm.openai_chat import OpenAIEndpoint, build_auth_headers, build_custom_endpoint
from infra.llm.provider_errors import (
    OPENAI_CHECK_WORDING,
    TRANSPORT_ERRORS,
    Failure,
    classify_status,
    classify_transport_error,
    describe_failure,
    read_error_body,
)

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
        endpoint = self._endpoint or build_custom_endpoint(base_url or "")
        # An address the admin typed is screened before any request, as the
        # Ollama probe screens its host (SSRF, MAJ-08a).
        if self._endpoint is None and is_resolved_target_blocked(endpoint.base_url):
            return LLMHostProbeResult(reachable=False, error=BLOCKED_TARGET_ERROR)
        name = endpoint.name
        root = endpoint.base_url.rstrip("/")
        headers = build_auth_headers(api_key)
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client:
                if endpoint.key_path:
                    checked = await client.get(f"{root}{endpoint.key_path}", headers=headers)
                    if checked.status_code != 200:
                        return self._refused(name, model_id, checked)
                response = await client.get(f"{root}/models", headers=headers)
        except TRANSPORT_ERRORS as exc:
            failure = classify_transport_error(exc)
            if failure is not Failure.TIMEOUT:
                logger.warning("%s probe for %s failed: %s", name, model_id, type(exc).__name__)
            return _fail(failure, name, model_id)
        return self._read_models(endpoint, model_id, response)

    def _read_models(
        self, endpoint: OpenAIEndpoint, model_id: str, response: httpx.Response
    ) -> LLMHostProbeResult:
        """What the `/models` answer says of the key and the model."""
        name = endpoint.name
        if response.status_code == 404:
            # No model list there: the address is not an OpenAI-style API.
            root = endpoint.base_url.rstrip("/")
            return LLMHostProbeResult(
                reachable=False,
                error=f"No OpenAI-compatible API answers at {root}: check the address.",
            )
        if response.status_code != 200:
            return self._refused(name, model_id, response)
        offered = _list_model_ids(response)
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
            read_error_body(response.content) or "no detail",
        )
        return _fail(classify_status(response.status_code), name, model_id)


def _fail(failure: Failure, name: str, model_id: str) -> LLMHostProbeResult:
    error = describe_failure(failure, OPENAI_CHECK_WORDING, name=name, model=model_id)
    return LLMHostProbeResult(reachable=False, error=error)


def _list_model_ids(response: httpx.Response) -> set[str]:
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
