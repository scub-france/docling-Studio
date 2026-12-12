"""OpenAI-compatible chat adapter (#464, #468): the model that words Ask's
answers, run by OpenAI or by any provider that speaks its protocol.

Implements the `ChatModel` port over the Chat Completions API, streamed as
server-sent events: one `data:` line per piece of the reply, `[DONE]` at the
end. No client library, as for Ollama: the answer is text.

OpenAI, Mistral, Gemini, OpenRouter, Groq and DeepSeek differ only by their
address, the name of the length limit and how a key is checked: an
`OpenAIEndpoint` each. The "custom" provider is one at an address the admin
types (LM Studio, vLLM, a company proxy).

Like the Anthropic adapter, this one sends what Ask read to a third party:
the passages, the outline of the document and the conversation leave the
machine with every question. Every failure becomes a `ChatModelError` whose
message names the provider, the model and what a reader can do. What the API
answered goes to the log; the key goes nowhere but the request's header.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import httpx

from domain.ask import ANSWER_MAX_TOKENS, ChatModelError

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage

logger = logging.getLogger(__name__)

OPENAI_BASE_URL = "https://api.openai.com/v1"
_CHAT_PATH = "/chat/completions"
_TIMEOUT = httpx.Timeout(connect=5.0, read=120.0, write=30.0, pool=5.0)
# A reasoning model thinks before it answers, and its thinking counts against
# the same limit as the answer: room for it.
_THINKING_TOKENS = 3072
_DONE = "[DONE]"


@dataclass(frozen=True)
class OpenAIEndpoint:
    """Where an OpenAI-compatible provider answers, and its differences.

    `name` is who runs the model, as the interface says it ("your passages
    are sent to …"). `length_param` is the name of the length limit: OpenAI
    has moved to `max_completion_tokens`, the others keep `max_tokens` and
    some refuse the new name. `key_path` is a route that checks the key when
    `/models` answers without one (OpenRouter's is public).
    """

    name: str
    base_url: str
    length_param: str = "max_tokens"
    key_path: str | None = None


# The providers Settings offers by name (#468), by their `AskProvider` id.
OPENAI_ENDPOINTS: dict[str, OpenAIEndpoint] = {
    "openai": OpenAIEndpoint("OpenAI", OPENAI_BASE_URL, "max_completion_tokens"),
    "mistral": OpenAIEndpoint("Mistral AI", "https://api.mistral.ai/v1"),
    "gemini": OpenAIEndpoint("Google", "https://generativelanguage.googleapis.com/v1beta/openai"),
    "openrouter": OpenAIEndpoint("OpenRouter", "https://openrouter.ai/api/v1", key_path="/key"),
    "groq": OpenAIEndpoint("Groq", "https://api.groq.com/openai/v1"),
    "deepseek": OpenAIEndpoint("DeepSeek", "https://api.deepseek.com/v1"),
}


def custom_endpoint(base_url: str) -> OpenAIEndpoint:
    """The "custom" provider at `base_url`, named by its host: that is
    where the passages go."""
    return OpenAIEndpoint(urlparse(base_url).hostname or base_url, base_url)


class OpenAIChatModel:
    """`ChatModel` over an OpenAI-compatible Chat Completions API."""

    def __init__(
        self,
        model_id: str,
        api_key: str | None,
        *,
        endpoint: OpenAIEndpoint = OPENAI_ENDPOINTS["openai"],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._model_id = model_id
        self._api_key = api_key
        self._endpoint = endpoint
        self._base_url = endpoint.base_url.rstrip("/")
        self._transport = transport

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def remote_provider(self) -> str | None:
        return self._endpoint.name

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        # `context_tokens` sizes the window of a local host; here the window
        # is the model's own. No sampling parameter: reasoning models refuse
        # any but the default.
        payload: dict[str, Any] = {
            "model": self._model_id,
            "messages": [
                {"role": m.role, "content": m.content} for m in messages if m.content.strip()
            ],
            "stream": True,
            self._endpoint.length_param: ANSWER_MAX_TOKENS + _THINKING_TOKENS,
        }
        headers = auth_headers(self._api_key)
        name = self._endpoint.name
        try:
            # Leaving the block closes the connection: when the caller stops
            # reading, the model stops writing.
            async with (
                httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client,
                client.stream(
                    "POST", f"{self._base_url}{_CHAT_PATH}", json=payload, headers=headers
                ) as response,
            ):
                if response.status_code != 200:
                    raise self._refuse(response.status_code, await response.aread())
                async for line in response.aiter_lines():
                    piece = self._read_line(line)
                    if piece is _DONE:
                        break
                    if piece:
                        yield piece
        except httpx.TimeoutException as exc:
            logger.warning("%s model %s timed out", name, self._model_id)
            raise ChatModelError(f"The model {self._model_id} took too long to answer.") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            logger.warning("%s chat for %s failed: %s", name, self._model_id, type(exc).__name__)
            raise ChatModelError(
                f"{name} could not be reached for the model {self._model_id}. "
                f"Check the network of the server."
            ) from exc

    def _read_line(self, line: str) -> str | None:
        """The text of one line of the stream; `_DONE` at its end, None for a
        line that carries no text (a comment, a role, an empty delta)."""
        if not line.startswith("data:"):
            return None
        data = line[len("data:") :].strip()
        if data == _DONE:
            return _DONE
        try:
            chunk = json.loads(data)
        except ValueError:
            return None
        if not isinstance(chunk, dict):
            return None
        if chunk.get("error"):
            logger.warning(
                "%s model %s failed while answering", self._endpoint.name, self._model_id
            )
            raise ChatModelError(
                f"The model {self._model_id} failed while answering. See the server log."
            )
        choices = chunk.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return None
        choice = choices[0]
        if choice.get("finish_reason") == "content_filter":
            raise ChatModelError(f"The model {self._model_id} declined to answer this question.")
        delta = choice.get("delta") or {}
        content = delta.get("content") if isinstance(delta, dict) else None
        return content if isinstance(content, str) else None

    def _refuse(self, status: int, body: bytes) -> ChatModelError:
        """The error a reader is shown for a refused request: the provider,
        the model and what to do, never what the API said (it goes to the
        log, cut short)."""
        model, name = self._model_id, self._endpoint.name
        logger.warning("%s answered %s for %s: %s", name, status, model, read_error(body))
        if status in (401, 403):
            return ChatModelError(
                f"{name} refused the API key for the model {model}. Check the key in Settings."
            )
        if status == 404:
            return ChatModelError(
                f"{name} does not know the model {model}, or this key cannot use it. "
                f"Check the model in Settings."
            )
        if status == 429:
            return ChatModelError(
                f"The model {model} is rate limited or out of quota for this key. "
                f"Ask again in a moment, or check the account's billing."
            )
        if status >= 500:
            return ChatModelError(f"{name} is overloaded ({model}). Ask again in a moment.")
        return ChatModelError(f"The model {model} failed while answering. See the server log.")


def auth_headers(api_key: str | None) -> dict[str, str]:
    """The header that carries the key; none for a server that needs none."""
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def read_error(body: bytes) -> str:
    """The message of an OpenAI-style error body, cut short, for the log.
    Gemini wraps it in a list."""
    try:
        parsed = json.loads(body)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]
        detail = parsed.get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        detail = ""
    return str(detail)[:200] or "no detail"
