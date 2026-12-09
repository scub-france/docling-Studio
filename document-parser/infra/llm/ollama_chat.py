"""Ollama chat adapter (#462): the model that words Ask's answers.

Implements the `ChatModel` port over Ollama's `POST /api/chat`, streamed:
one JSON object per line, each carrying a piece of the reply. Nothing else
of Ollama is used, and no client library: the answer is text.

Every failure becomes a `ChatModelError` whose message a reader can act on
(the host does not answer, the model is not installed).
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

import httpx

from domain.ask import ChatModelError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from domain.ask import ChatMessage

logger = logging.getLogger(__name__)

_CHAT_PATH = "/api/chat"
_SHOW_PATH = "/api/show"
_SHOW_TIMEOUT = httpx.Timeout(5.0)
# A model is loaded on the first question after a start: the first piece can
# take a while, the following ones do not.
_TIMEOUT = httpx.Timeout(connect=5.0, read=300.0, write=30.0, pool=5.0)
# Ollama's default window is smaller than one turn of Ask (three sections of
# 1,200 tokens, the question, the conversation).
_CONTEXT_TOKENS = 8192
_THINK_OPEN, _THINK_CLOSE = "<think>", "</think>"


class OllamaChatModel:
    """httpx implementation of the `ChatModel` port for an Ollama host."""

    def __init__(
        self, host: str, model_id: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._host = host.rstrip("/")
        self._model_id = model_id
        self._transport = transport
        self._thinking: bool | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    async def _thinks(self) -> bool:
        """Whether the model is a reasoning one, as its host describes it.
        Asked once; a host that does not say counts as no."""
        if self._thinking is None:
            self._thinking = False
            try:
                async with httpx.AsyncClient(
                    timeout=_SHOW_TIMEOUT, transport=self._transport
                ) as client:
                    response = await client.post(
                        f"{self._host}{_SHOW_PATH}", json={"model": self._model_id}
                    )
                if response.status_code == 200:
                    capabilities = response.json().get("capabilities") or []
                    self._thinking = "thinking" in capabilities
            except (httpx.HTTPError, ValueError, AttributeError):
                logger.debug("Could not read the capabilities of %s", self._model_id)
        return self._thinking

    async def stream(
        self, messages: list[ChatMessage], *, json_schema: dict[str, Any] | None = None
    ) -> AsyncIterator[str]:
        payload: dict[str, Any] = {
            "model": self._model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            # An answer from excerpts, not a creation: the same question on
            # the same text should read the same.
            "options": {"temperature": 0, "num_ctx": _CONTEXT_TOKENS},
            # A reasoning model keeps its thinking apart when asked to think,
            # and some write it into the answer when asked not to: so it
            # thinks, and only `content` is read. Any other model is told not to.
            "think": await self._thinks(),
        }
        if json_schema is not None:
            payload["format"] = json_schema
        try:
            async for piece in self._post(payload):
                yield piece
        except _ThinkRefusedError:
            # An Ollama, or a model, that does not know the switch.
            del payload["think"]
            async for piece in self._post(payload):
                yield piece

    async def _post(self, payload: dict[str, Any]) -> AsyncIterator[str]:
        thinking = _ThinkingFilter()
        try:
            async with (
                httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport) as client,
                client.stream("POST", f"{self._host}{_CHAT_PATH}", json=payload) as response,
            ):
                if response.status_code != 200:
                    raise self._refuse(response.status_code, await response.aread(), payload)
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    chunk = _decode(line)
                    if chunk.get("error"):
                        raise ChatModelError(f"The model failed: {chunk['error']}")
                    text = thinking.feed((chunk.get("message") or {}).get("content") or "")
                    if text:
                        yield text
                    if chunk.get("done"):
                        break
        except httpx.TimeoutException as exc:
            raise ChatModelError(
                f"The model {self._model_id} took too long to answer on {self._host}."
            ) from exc
        except httpx.HTTPError as exc:
            logger.debug("Ollama chat failed on %s: %s", self._host, exc)
            raise ChatModelError(f"The model host {self._host} did not answer.") from exc

    def _refuse(self, status: int, body: bytes, payload: dict[str, Any]) -> Exception:
        detail = _read_error(body)
        if status == 400 and "think" in payload and "think" in detail.lower():
            return _ThinkRefusedError()
        if status == 404:
            return ChatModelError(
                f"The model {self._model_id} is not installed on {self._host}. "
                f"Pull it there, or choose another model in Settings."
            )
        return ChatModelError(f"The model host answered {status}: {detail or 'no detail'}")


class _ThinkRefusedError(Exception):
    """The host refused the request because of its `think` switch."""


class _ThinkingFilter:
    """Drops a `<think>…</think>` block opening the reply: a model that
    reasons aloud whatever it is told. Only the head is looked at; the same
    tags later in the text are text."""

    def __init__(self) -> None:
        self._head: str | None = ""

    def feed(self, piece: str) -> str:
        if self._head is None:
            return piece
        self._head += piece
        stripped = self._head.lstrip()
        if stripped.startswith(_THINK_OPEN):
            end = stripped.find(_THINK_CLOSE)
            if end < 0:
                return ""
            rest = stripped[end + len(_THINK_CLOSE) :].lstrip()
        elif _THINK_OPEN.startswith(stripped):
            return ""  # too short to tell yet
        else:
            rest = self._head
        self._head = None
        return rest


def _decode(line: str) -> dict[str, Any]:
    try:
        chunk = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ChatModelError("The model host sent a reply that is not an Ollama stream.") from exc
    if not isinstance(chunk, dict):
        raise ChatModelError("The model host sent a reply that is not an Ollama stream.")
    return chunk


def _read_error(body: bytes) -> str:
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return body.decode("utf-8", errors="replace").strip()[:200]
    return str(payload.get("error") or "") if isinstance(payload, dict) else ""
