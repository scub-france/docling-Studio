"""Anthropic key probe (#464): is this key accepted, and does it know this model.

Implements the `LLMKeyProbe` port with one call to the Models API, which
reads nothing of a document and costs nothing. Never raises: every failure
is a result whose message says what to check, and never repeats the key or
what the API answered (that goes to the log).
"""

from __future__ import annotations

import logging

import anthropic

from domain.app_config import LLMHostProbeResult

logger = logging.getLogger(__name__)

_TIMEOUT = 10.0


class AnthropicProbe:
    """`LLMKeyProbe` over Anthropic's Models API."""

    async def probe(
        self, api_key: str | None, model_id: str, *, base_url: str | None = None
    ) -> LLMHostProbeResult:
        # Anthropic's address is its own: `base_url` is for "custom" (#468).
        if not api_key:
            return LLMHostProbeResult(reachable=False, error="No API key to check: enter one.")
        try:
            # No retry: the answer is for someone waiting on a button.
            async with anthropic.AsyncAnthropic(
                api_key=api_key, timeout=_TIMEOUT, max_retries=0
            ) as client:
                model = await client.models.retrieve(model_id)
        except anthropic.APIError as exc:
            logger.warning("Anthropic probe for %s failed: %s", model_id, type(exc).__name__)
            return LLMHostProbeResult(reachable=False, error=_explain(exc, model_id))
        return LLMHostProbeResult(reachable=True, models=[model.display_name or model.id])


def _explain(exc: anthropic.APIError, model_id: str) -> str:
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "Anthropic refused this API key."
    if isinstance(exc, anthropic.NotFoundError):
        return f"Anthropic does not know the model {model_id}."
    if isinstance(exc, anthropic.RateLimitError):
        return "This key is rate limited. Try again in a moment."
    if isinstance(exc, anthropic.APITimeoutError):
        return "Anthropic took too long to answer."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Anthropic could not be reached from the server."
    return "Anthropic could not check this key. See the server log."
