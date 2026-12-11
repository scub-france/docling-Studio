"""Anthropic chat adapter (#464): Claude as the model that words Ask's answers.

Implements the `ChatModel` port over the Messages API of the official SDK,
streamed. Chosen in Settings, or with `ASK_CHAT_MODEL=anthropic`; the key is
the one saved in Settings, else the SDK's to find in the environment of the
server (`ANTHROPIC_API_KEY`). It is handed to the SDK and never logged.

Unlike the Ollama adapter, this one sends what Ask read to a third party:
the passages, the outline of the document and the conversation leave the
machine with every question.

Every failure becomes a `ChatModelError` whose message names the model and
what a reader can do about it. What the API answered goes to the log.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import anthropic

from domain.ask import ANSWER_MAX_TOKENS, ChatModelError

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage

logger = logging.getLogger(__name__)

# The first piece of an answer comes within seconds; a long silence is a
# broken connection, not a model at work.
_TIMEOUT = anthropic.Timeout(120.0, connect=5.0)
# Current Claude models think before they answer, and their thinking counts
# against the same limit as the answer: room for it, so that it cannot use
# the answer's up.
_THINKING_TOKENS = 3072


class AnthropicChatModel:
    """`ChatModel` over Anthropic's Messages API."""

    def __init__(
        self, model_id: str, *, api_key: str | None = None, client: Any | None = None
    ) -> None:
        self._model_id = model_id
        # The key saved in Settings; without one the SDK looks in the
        # environment of the server.
        self._api_key = api_key
        # Built on the first question; a test hands its own.
        self._client = client

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def remote_provider(self) -> str | None:
        return "Anthropic"

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = anthropic.AsyncAnthropic(api_key=self._api_key, timeout=_TIMEOUT)
        return self._client

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        # `context_tokens` sizes the window of a local host; here the window
        # is the model's own. No sampling parameter either: current models
        # refuse them.
        request = _build_request(self._model_id, messages)
        try:
            async with self._get_client().messages.stream(**request) as reply:
                # Leaving the block closes the connection: when the caller
                # stops reading, the model stops writing.
                async for text in reply.text_stream:
                    if text:
                        yield text
                final = await reply.get_final_message()
        except anthropic.APIError as exc:
            raise self._explain(exc) from exc
        self._check_stop(final.stop_reason)

    def _check_stop(self, stop_reason: str | None) -> None:
        """An answer that ended for a reason the reader must know."""
        if stop_reason == "refusal":
            logger.warning("Anthropic model %s declined to answer", self._model_id)
            raise ChatModelError(f"The model {self._model_id} declined to answer this question.")
        if stop_reason == "model_context_window_exceeded":
            logger.warning("Anthropic model %s ran out of context", self._model_id)
            raise ChatModelError(
                f"The passages read are too long for the model {self._model_id}. "
                f"Ask about a smaller part of the document."
            )

    def _explain(self, exc: anthropic.APIError) -> ChatModelError:
        """The error a reader is shown: the model and what to do, never what
        the API said (it goes to the log) nor anything about the key."""
        model = self._model_id
        logger.warning("Anthropic chat for %s failed: %s: %s", model, type(exc).__name__, exc)
        if isinstance(exc, anthropic.APITimeoutError):
            return ChatModelError(f"The model {model} took too long to answer.")
        if isinstance(exc, anthropic.APIConnectionError):
            return ChatModelError(
                f"Anthropic could not be reached for the model {model}. "
                f"Check the network of the server."
            )
        if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
            return ChatModelError(
                f"Anthropic refused the API key for the model {model}. Check the key in Settings."
            )
        if isinstance(exc, anthropic.NotFoundError):
            return ChatModelError(
                f"Anthropic does not know the model {model}. Check the model in Settings."
            )
        if isinstance(exc, anthropic.RateLimitError):
            return ChatModelError(
                f"The model {model} is rate limited for this key. Ask again in a moment."
            )
        if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
            return ChatModelError(f"Anthropic is overloaded ({model}). Ask again in a moment.")
        return ChatModelError(f"The model {model} failed while answering. See the server log.")


def _build_request(model_id: str, messages: list[ChatMessage]) -> dict[str, Any]:
    """The Messages API request of a conversation: the system messages make
    the system prompt, the others alternate, each run of one role as one
    message."""
    system = "\n\n".join(m.content for m in messages if m.role == "system" and m.content.strip())
    turns: list[dict[str, str]] = []
    for message in messages:
        if message.role == "system" or not message.content.strip():
            continue
        if turns and turns[-1]["role"] == message.role:
            turns[-1]["content"] += f"\n\n{message.content}"
        else:
            turns.append({"role": message.role, "content": message.content})
    request: dict[str, Any] = {
        "model": model_id,
        "max_tokens": ANSWER_MAX_TOKENS + _THINKING_TOKENS,
        "messages": turns,
    }
    if system:
        request["system"] = system
    return request
