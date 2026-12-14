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
from infra.llm.provider_errors import CHECK_WORDING, classify_anthropic_error, describe_failure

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
            error = describe_failure(
                classify_anthropic_error(exc), CHECK_WORDING, name="Anthropic", model=model_id
            )
            return LLMHostProbeResult(reachable=False, error=error)
        return LLMHostProbeResult(reachable=True, models=[model.display_name or model.id])
