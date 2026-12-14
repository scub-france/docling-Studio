"""Claude as Ask's answer model (#464): the adapter, without the network.

A fake client stands for the SDK's: no key, no call. What is checked is what
the adapter sends, what it hands back, and what a reader is told when the
API fails.
"""

from __future__ import annotations

import logging
from contextlib import aclosing
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from bootstrap import factories
from domain.app_config import ReasoningConfig
from domain.ask import ANSWER_MAX_TOKENS, ChatMessage, ChatModelError
from domain.ports import ChatModel
from infra.llm.anthropic_chat import AnthropicChatModel
from infra.settings import Settings, settings
from tests.app_state import state_override

_MODEL = "claude-test"
_CONFIG = ReasoningConfig(
    enabled=True, ollama_host="http://ollama:11434", model_id="qwen3:4b", max_iterations=5
)
_KEY = "sk-ant-test-not-a-real-key"


class _Reply:
    """What `messages.stream(...)` gives: an async context with the text."""

    def __init__(self, pieces, stop_reason="end_turn", error=None):
        self._pieces = pieces
        self._stop_reason = stop_reason
        self._error = error
        self.closed = False

    async def __aenter__(self):
        if self._error is not None:
            raise self._error
        return self

    async def __aexit__(self, *exc_info):
        self.closed = True
        return False

    @property
    def text_stream(self):
        async def pieces():
            for piece in self._pieces:
                yield piece

        return pieces()

    async def get_final_message(self):
        return SimpleNamespace(stop_reason=self._stop_reason)


class _Client:
    def __init__(self, reply: _Reply):
        self.reply = reply
        self.requests: list[dict] = []
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **request):
        self.requests.append(request)
        return self.reply


def _model(reply: _Reply) -> tuple[AnthropicChatModel, _Client]:
    client = _Client(reply)
    return AnthropicChatModel(_MODEL, client=client), client


async def _read(model: AnthropicChatModel, messages=None) -> str:
    messages = messages or [ChatMessage("user", "What does page 2 say?")]
    return "".join([piece async for piece in model.stream(messages)])


def _status_error(cls, status: int):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("api said no", response=httpx.Response(status, request=request), body=None)


class TestRequest:
    async def test_the_answer_is_handed_back_piece_by_piece(self):
        model, _ = _model(_Reply(["The page ", "", "says so."]))

        assert isinstance(model, ChatModel)
        assert model.model_id == _MODEL
        assert await _read(model) == "The page says so."

    async def test_system_messages_make_the_system_prompt(self):
        model, client = _model(_Reply(["ok"]))

        await _read(
            model,
            [
                ChatMessage("system", "Answer from the passages."),
                ChatMessage("user", "First question"),
                ChatMessage("assistant", "First answer"),
                ChatMessage("system", "Quote exactly."),
                ChatMessage("user", "Passages"),
                ChatMessage("user", "Second question"),
                ChatMessage("assistant", "   "),
            ],
        )

        (request,) = client.requests
        assert request["system"] == "Answer from the passages.\n\nQuote exactly."
        assert request["messages"] == [
            {"role": "user", "content": "First question"},
            {"role": "assistant", "content": "First answer"},
            {"role": "user", "content": "Passages\n\nSecond question"},
        ]

    async def test_no_sampling_parameter_and_room_to_think(self):
        model, client = _model(_Reply(["ok"]))

        await _read(model)

        (request,) = client.requests
        assert request["model"] == _MODEL
        assert request["max_tokens"] > ANSWER_MAX_TOKENS
        # Current models answer 400 to any of these.
        assert not {"temperature", "top_p", "top_k", "thinking"} & set(request)
        assert "system" not in request

    async def test_a_reader_that_stops_closes_the_request(self):
        reply = _Reply(["one", "two", "three"])
        model, _ = _model(reply)

        async with aclosing(model.stream([ChatMessage("user", "q")])) as pieces:
            async for piece in pieces:
                assert piece == "one"
                break

        assert reply.closed


class TestFailures:
    @pytest.mark.parametrize(
        ("error", "said"),
        [
            (_status_error(anthropic.AuthenticationError, 401), "Check the key in Settings"),
            (_status_error(anthropic.PermissionDeniedError, 403), "Check the key in Settings"),
            (_status_error(anthropic.NotFoundError, 404), "Check the model in Settings"),
            (_status_error(anthropic.RateLimitError, 429), "rate limited"),
            (_status_error(anthropic.InternalServerError, 529), "overloaded"),
            (_status_error(anthropic.BadRequestError, 400), "See the server log"),
            (
                anthropic.APIConnectionError(
                    request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")
                ),
                "could not be reached",
            ),
            (
                anthropic.APITimeoutError(
                    request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")
                ),
                "took too long",
            ),
        ],
    )
    async def test_an_api_error_names_the_model_and_what_to_do(self, error, said, caplog):
        model, _ = _model(_Reply([], error=error))

        with (
            caplog.at_level(logging.WARNING, logger="infra.llm.anthropic_chat"),
            pytest.raises(ChatModelError) as raised,
        ):
            await _read(model)

        message = str(raised.value)
        assert _MODEL in message
        assert said in message
        # What the API said is for the log, not for the reader.
        assert "api said no" not in message
        assert type(error).__name__ in caplog.text

    @pytest.mark.parametrize(
        ("stop_reason", "said"),
        [("refusal", "declined to answer"), ("model_context_window_exceeded", "too long")],
    )
    async def test_an_answer_cut_for_a_reason_says_it(self, stop_reason, said):
        model, _ = _model(_Reply(["partial"], stop_reason=stop_reason))

        with pytest.raises(ChatModelError, match=said):
            await _read(model)

    @pytest.mark.parametrize("stop_reason", ["end_turn", "max_tokens", None])
    async def test_an_ordinary_end_is_an_answer(self, stop_reason):
        model, _ = _model(_Reply(["done"], stop_reason=stop_reason))

        assert await _read(model) == "done"


class TestWiring:
    @staticmethod
    def _with(monkeypatch, **changes):
        monkeypatch.setattr(factories, "settings", replace(settings, **changes))

    def test_claude_is_built_from_the_config_and_its_key(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")
        config = replace(
            _CONFIG,
            provider="anthropic",
            hosted_models={**_CONFIG.hosted_models, "anthropic": "claude-x"},
            hosted_keys={"anthropic": _KEY},
        )

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            model = factories.build_chat_model(config)

        assert isinstance(model, AnthropicChatModel)
        assert (model.model_id, model.remote_provider, model._api_key) == (
            "claude-x",
            "Anthropic",
            _KEY,
        )
        assert "leave this machine" in caplog.text
        assert _KEY not in caplog.text
        assert _KEY not in repr(config)

    def test_without_a_key_ask_has_no_model(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            model = factories.build_chat_model(replace(_CONFIG, provider="anthropic"))

        assert model is None
        assert "has no API key" in caplog.text

    def test_answers_turned_off_build_nothing(self, monkeypatch):
        self._with(monkeypatch, ask_chat_model="ollama")
        config = replace(
            _CONFIG, enabled=False, provider="anthropic", hosted_keys={"anthropic": _KEY}
        )

        assert factories.build_chat_model(config) is None

    def test_the_local_model_is_not_remote(self, monkeypatch):
        self._with(monkeypatch, ask_chat_model="ollama", llm_provider_type="ollama")

        assert factories.build_chat_model(_CONFIG).remote_provider is None

    @pytest.mark.parametrize(
        ("chat_model", "key", "expected"),
        [
            ("anthropic", _KEY, ("anthropic", "claude-x", _KEY)),
            ("ollama", "  ", ("ollama", "claude-x", None)),
            ("openai", "", ("openai", "claude-x", None)),
        ],
    )
    def test_the_environment_seeds_the_provider_the_model_and_the_key(
        self, monkeypatch, chat_model, key, expected
    ):
        monkeypatch.setenv("ANTHROPIC_API_KEY", key)
        # The key is read with the other settings, then handed to the wiring.
        keys = Settings.from_env().hosted_api_keys
        self._with(
            monkeypatch,
            ask_chat_model=chat_model,
            ask_anthropic_model="claude-x",
            hosted_api_keys=keys,
        )

        seeded = factories.build_env_reasoning_config()

        assert (
            seeded.provider,
            seeded.hosted_model("anthropic"),
            seeded.hosted_key("anthropic"),
        ) == expected

    def test_the_model_name_is_read_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("ASK_CHAT_MODEL", "anthropic")
        monkeypatch.setenv("ASK_ANTHROPIC_MODEL", " claude-haiku-5-5 ")

        loaded = Settings.from_env()

        assert (loaded.ask_chat_model, loaded.ask_anthropic_model) == (
            "anthropic",
            "claude-haiku-5-5",
        )

    def test_the_default_model_is_set(self, monkeypatch):
        monkeypatch.delenv("ASK_ANTHROPIC_MODEL", raising=False)

        assert Settings.from_env().ask_anthropic_model == "claude-opus-5-5"


class TestHealth:
    @pytest.mark.parametrize("remote", ["Anthropic", "OpenAI", None])
    def test_health_says_who_what_ask_reads_is_sent_to(self, remote):
        from main import app

        client = TestClient(app)
        with state_override(app, ask_service=MagicMock(level="answer", remote_provider=remote)):
            data = client.get("/api/health").json()

        assert data["askRemote"] == remote

    def test_health_says_nothing_is_sent_while_ask_is_off(self):
        from main import app

        with state_override(app, ask_service=None):
            assert TestClient(app).get("/api/health").json()["askRemote"] is None
