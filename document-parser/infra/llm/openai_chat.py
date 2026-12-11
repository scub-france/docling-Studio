"""OpenAI chat adapter (#464): an OpenAI model as the one that words Ask's answers.

Implements the `ChatModel` port over the Chat Completions API, streamed as
server-sent events: one `data:` line per piece of the reply, `[DONE]` at the
end. No client library, as for Ollama: the answer is text.

Chosen in Settings (or `ASK_CHAT_MODEL=openai`), with the key saved there or
`OPENAI_API_KEY`. Like the Anthropic adapter, this one sends what Ask read to
a third party: the passages, the outline of the document and the
conversation leave the machine with every question.

Every failure becomes a `ChatModelError` whose message names the model and
what a reader can do. What the API answered goes to the log; the key goes
nowhere but the request's header.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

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


class OpenAIChatModel:
    """`ChatModel` over OpenAI's Chat Completions API."""

    def __init__(
        self,
        model_id: str,
        api_key: str,
        *,
        base_url: str = OPENAI_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._model_id = model_id
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def remote_provider(self) -> str | None:
        return "OpenAI"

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
            "max_completion_tokens": ANSWER_MAX_TOKENS + _THINKING_TOKENS,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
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
            logger.warning("OpenAI model %s timed out", self._model_id)
            raise ChatModelError(f"The model {self._model_id} took too long to answer.") from exc
        except httpx.HTTPError as exc:
            logger.warning("OpenAI chat for %s failed: %s", self._model_id, type(exc).__name__)
            raise ChatModelError(
                f"OpenAI could not be reached for the model {self._model_id}. "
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
            logger.warning("OpenAI model %s failed while answering", self._model_id)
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
        """The error a reader is shown for a refused request: the model and
        what to do, never what the API said (it goes to the log, cut short)."""
        model = self._model_id
        logger.warning("OpenAI answered %s for %s: %s", status, model, read_error(body))
        if status in (401, 403):
            return ChatModelError(
                f"OpenAI refused the API key for the model {model}. Check the key in Settings."
            )
        if status == 404:
            return ChatModelError(
                f"OpenAI does not know the model {model}, or this key cannot use it. "
                f"Check the model in Settings."
            )
        if status == 429:
            return ChatModelError(
                f"The model {model} is rate limited or out of quota for this key. "
                f"Ask again in a moment, or check the account's billing."
            )
        if status >= 500:
            return ChatModelError(f"OpenAI is overloaded ({model}). Ask again in a moment.")
        return ChatModelError(f"The model {model} failed while answering. See the server log.")


def read_error(body: bytes) -> str:
    """The message of an OpenAI error body, cut short, for the log."""
    try:
        detail = json.loads(body).get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        detail = ""
    return str(detail)[:200] or "no detail"
