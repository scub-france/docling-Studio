"""Ollama chat adapter (#462): the model that words Ask's answers.

Implements the `ChatModel` port over Ollama's `POST /api/chat`, streamed:
one JSON object per line, each carrying a piece of the reply. Nothing else
of Ollama is used, and no client library: the answer is text.

Every failure becomes a `ChatModelError` whose message a reader can act on
(the host does not answer, the model is not installed). The message names
the model and nothing else: where the host is and what it answered go to
the log, not to a browser.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import aclosing
from typing import TYPE_CHECKING, Any

import httpx

from domain.ask import ANSWER_MAX_TOKENS, ChatModelError

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage

logger = logging.getLogger(__name__)

_CHAT_PATH = "/api/chat"
_SHOW_PATH = "/api/show"
_SHOW_TIMEOUT = httpx.Timeout(5.0)
# A model is loaded on the first question after a start: the first piece can
# take a while, the following ones do not.
_TIMEOUT = httpx.Timeout(connect=5.0, read=300.0, write=30.0, pool=5.0)
# Ollama's default window is smaller than one turn of Ask (three sections of
# 1,200 tokens, the outline, the question, the conversation). What a caller
# that does not size its own is given.
_CONTEXT_TOKENS = 8192
# What a reasoning model may spend thinking before it answers: its thinking
# counts against the same limit as its answer, and must not use it up.
_THINKING_TOKENS = 2048
_THINK_OPEN, _THINK_CLOSE = "<think>", "</think>"
# Sampling temperature of every answer (see `stream`). ASK_TEMPERATURE
# overrides it: a host that only decodes greedily refuses anything but 0.
_DEFAULT_TEMPERATURE = 0.6


def _read_temperature() -> float:
    """ASK_TEMPERATURE, or the default when it is unset or not a number: a
    mistyped value must not keep the app from starting."""
    raw = os.environ.get("ASK_TEMPERATURE")
    if raw is None:
        return _DEFAULT_TEMPERATURE
    try:
        return float(raw)
    except ValueError:
        logger.warning("ASK_TEMPERATURE=%r is not a number, using %s", raw, _DEFAULT_TEMPERATURE)
        return _DEFAULT_TEMPERATURE


_TEMPERATURE = _read_temperature()


class OllamaChatModel:
    """httpx implementation of the `ChatModel` port for an Ollama host."""

    def __init__(
        self, host: str, model_id: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._host = host.rstrip("/")
        self._model_id = model_id
        self._transport = transport
        self._thinking: bool | None = None
        # One question to the host at a time about what the model is.
        self._probe = asyncio.Lock()

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def remote_provider(self) -> str | None:
        return None

    async def _thinks(self) -> bool:
        """Whether the model is a reasoning one, as its host describes it.

        Kept once the host has said; a host that does not answer, or answers
        an error, counts as no for this call and is asked again at the next:
        a model still loading must not be taken for a plain one for good.
        Calls arriving together share one question."""
        if self._thinking is not None:
            return self._thinking
        async with self._probe:
            if self._thinking is not None:
                return self._thinking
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
                    return self._thinking
            except (httpx.HTTPError, ValueError, AttributeError):
                logger.debug("Could not read the capabilities of %s", self._model_id)
        return False

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        thinks = await self._thinks()
        room = _THINKING_TOKENS if thinks else 0
        payload: dict[str, Any] = {
            "model": self._model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "options": {
                # Not 0: at temperature 0 a reasoning model can loop for good on
                # an odd passage (Inkling 2 Mini repeated one line over a
                # mis-extracted "§" until it ran out of tokens). A little
                # randomness lets it out; the same question may read a little
                # differently from one ask to the next.
                "temperature": _TEMPERATURE,
                "num_ctx": (context_tokens or _CONTEXT_TOKENS) + room,
                # A model that never stops is stopped by its host.
                "num_predict": ANSWER_MAX_TOKENS + room,
            },
            # A reasoning model keeps its thinking apart when asked to think,
            # and some write it into the answer when asked not to: so it
            # thinks, and only `content` is read. Any other model is told not to.
            "think": thinks,
        }
        try:
            # Closed with the caller's: the request to the host ends when
            # nobody reads the reply any more.
            async with aclosing(self._post(payload)) as pieces:
                async for piece in pieces:
                    yield piece
        except _ThinkRefusedError:
            # An Ollama, or a model, that does not know the switch.
            del payload["think"]
            async with aclosing(self._post(payload)) as pieces:
                async for piece in pieces:
                    yield piece

    async def _post(self, payload: dict[str, Any]) -> AsyncGenerator[str, None]:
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
                    chunk = self._decode(line)
                    if chunk.get("error"):
                        logger.warning(
                            "Ollama model %s failed on %s: %s",
                            self._model_id,
                            self._host,
                            chunk["error"],
                        )
                        raise ChatModelError(
                            f"The model {self._model_id} failed while answering. "
                            f"See the server log."
                        )
                    text = thinking.feed((chunk.get("message") or {}).get("content") or "")
                    if text:
                        yield text
                    if chunk.get("done"):
                        break
        except httpx.TimeoutException as exc:
            logger.warning("Ollama model %s timed out on %s", self._model_id, self._host)
            raise ChatModelError(f"The model {self._model_id} took too long to answer.") from exc
        except httpx.HTTPError as exc:
            logger.warning("Ollama chat for %s failed on %s: %s", self._model_id, self._host, exc)
            raise ChatModelError(
                f"The host of the model {self._model_id} did not answer. "
                f"Check the model host in Settings."
            ) from exc

    def _refuse(self, status: int, body: bytes, payload: dict[str, Any]) -> Exception:
        detail = _read_error(body)
        if status == 400 and "think" in payload and "think" in detail.lower():
            return _ThinkRefusedError()
        logger.warning(
            "Ollama answered %s for %s on %s: %s",
            status,
            self._model_id,
            self._host,
            detail or "no detail",
        )
        if status == 404:
            return ChatModelError(
                f"The model {self._model_id} is not installed on the model host. "
                f"Pull it there, or choose another model in Settings."
            )
        return ChatModelError(
            f"The model host refused the request for {self._model_id} (HTTP {status}). "
            f"See the server log."
        )

    def _decode(self, line: str) -> dict[str, Any]:
        try:
            chunk = json.loads(line)
        except json.JSONDecodeError:
            chunk = None
        if not isinstance(chunk, dict):
            logger.warning(
                "Not an Ollama stream from %s for %s: %.200s", self._host, self._model_id, line
            )
            raise ChatModelError(
                f"The host of the model {self._model_id} sent a reply that is not an Ollama stream."
            )
        return chunk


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


def _read_error(body: bytes) -> str:
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return body.decode("utf-8", errors="replace").strip()[:200]
    return str(payload.get("error") or "") if isinstance(payload, dict) else ""
