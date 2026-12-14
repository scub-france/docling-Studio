"""An OpenAI-compatible model as Ask's answer model (#464, #468): the adapter
and the key probe, for OpenAI and the providers that speak its protocol,
against a fake transport. No network, no real key."""

from __future__ import annotations

import json
import logging
from contextlib import aclosing
from dataclasses import replace

import httpx
import pytest

from bootstrap import factories
from domain.app_config import ReasoningConfig
from domain.ask import ANSWER_MAX_TOKENS, ChatMessage, ChatModelError
from domain.ports import ChatModel
from infra.llm.openai_chat import OPENAI_ENDPOINTS, OpenAIChatModel, build_custom_endpoint
from infra.llm.openai_probe import OpenAIProbe
from infra.settings import Settings, settings

_KEY = "sk-test-openai-not-a-real-key"
_MODEL = "gpt-test"
_CONFIG = ReasoningConfig(
    enabled=True, ollama_host="http://ollama:11434", model_id="qwen3:4b", max_iterations=5
)


def _sse(*pieces: str, finish: str = "stop") -> bytes:
    lines = [": keep-alive", ""]
    lines += [
        f"data: {json.dumps({'choices': [{'delta': {'role': 'assistant'}}]})}",
        "",
    ]
    for piece in pieces:
        lines += [f"data: {json.dumps({'choices': [{'delta': {'content': piece}}]})}", ""]
    lines += [
        f"data: {json.dumps({'choices': [{'delta': {}, 'finish_reason': finish}]})}",
        "",
        "data: [DONE]",
        "",
        # Anything after the end is not read.
        f"data: {json.dumps({'choices': [{'delta': {'content': 'after the end'}}]})}",
        "",
    ]
    return "\n".join(lines).encode()


def _model(handler, **kwargs) -> tuple[OpenAIChatModel, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    kwargs.setdefault("api_key", _KEY)
    model = OpenAIChatModel(_MODEL, transport=httpx.MockTransport(record), **kwargs)
    return model, seen


def _hosted(config: ReasoningConfig, provider: str, model: str, key: str | None = None):
    """`config` set to answer through a hosted provider."""
    return replace(
        config,
        provider=provider,
        hosted_models={**config.hosted_models, provider: model},
        hosted_keys={provider: key} if key else {},
    )


async def _read(model: OpenAIChatModel, messages=None) -> str:
    messages = messages or [ChatMessage("user", "What does page 2 say?")]
    return "".join([piece async for piece in model.stream(messages)])


class TestRequest:
    async def test_the_answer_is_handed_back_piece_by_piece(self):
        model, seen = _model(
            lambda request: httpx.Response(200, content=_sse("The page ", "says so."))
        )

        assert isinstance(model, ChatModel)
        assert (model.model_id, model.remote_provider) == (_MODEL, "OpenAI")
        assert await _read(model) == "The page says so."
        (request,) = seen
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == f"Bearer {_KEY}"

    async def test_what_is_sent(self):
        model, seen = _model(lambda request: httpx.Response(200, content=_sse("ok")))

        await _read(
            model,
            [
                ChatMessage("system", "Answer from the passages."),
                ChatMessage("user", "Question"),
                ChatMessage("assistant", "  "),
            ],
        )

        body = json.loads(seen[0].content)
        assert body["model"] == _MODEL
        assert body["stream"] is True
        assert body["messages"] == [
            {"role": "system", "content": "Answer from the passages."},
            {"role": "user", "content": "Question"},
        ]
        assert body["max_completion_tokens"] > ANSWER_MAX_TOKENS
        # Reasoning models refuse these.
        assert not {"temperature", "top_p", "max_tokens"} & set(body)

    async def test_a_reader_that_stops_reads_no_further(self):
        model, _ = _model(lambda request: httpx.Response(200, content=_sse("one", "two", "three")))

        async with aclosing(model.stream([ChatMessage("user", "q")])) as pieces:
            async for piece in pieces:
                assert piece == "one"
                break


class TestFailures:
    @pytest.mark.parametrize(
        ("status", "said"),
        [
            (401, "Check the key in Settings"),
            (403, "Check the key in Settings"),
            (404, "Check the model in Settings"),
            (429, "rate limited or out of quota"),
            (503, "overloaded"),
            (400, "See the server log"),
        ],
    )
    async def test_a_refused_request_names_the_model_and_what_to_do(self, status, said, caplog):
        body = {"error": {"message": "api said no"}}
        model, _ = _model(lambda request: httpx.Response(status, json=body))

        with (
            caplog.at_level(logging.WARNING, logger="infra.llm.openai_chat"),
            pytest.raises(ChatModelError) as raised,
        ):
            await _read(model)

        message = str(raised.value)
        assert _MODEL in message
        assert said in message
        # What the API said is for the log; the key is for nobody.
        assert "api said no" not in message
        assert "api said no" in caplog.text
        assert _KEY not in message
        assert _KEY not in caplog.text

    async def test_a_network_failure_and_a_timeout(self):
        def unreachable(request):
            raise httpx.ConnectError("no route", request=request)

        def slow(request):
            raise httpx.ReadTimeout("slow", request=request)

        with pytest.raises(ChatModelError, match="could not be reached"):
            await _read(_model(unreachable)[0])
        with pytest.raises(ChatModelError, match="took too long"):
            await _read(_model(slow)[0])

    async def test_a_filtered_answer_and_an_error_in_the_stream(self):
        filtered = _model(
            lambda request: httpx.Response(200, content=_sse(finish="content_filter"))
        )[0]
        broken = _model(
            lambda request: httpx.Response(
                200, content=b'data: {"error": {"message": "api said no"}}\n\n'
            )
        )[0]

        with pytest.raises(ChatModelError, match="declined to answer"):
            await _read(filtered)
        with pytest.raises(ChatModelError, match="failed while answering"):
            await _read(broken)

    async def test_lines_that_carry_no_text_are_skipped(self):
        content = b"\n".join(
            [
                b"event: ping",
                b"data: not json",
                b"data: []",
                b'data: {"choices": []}',
                b'data: {"choices": [{"delta": {"content": null}}]}',
                b'data: {"choices": [{"delta": {"content": "kept"}}]}',
                b"data: [DONE]",
            ]
        )
        model, _ = _model(lambda request: httpx.Response(200, content=content))

        assert await _read(model) == "kept"


class TestOtherProviders:
    """Mistral, Gemini, OpenRouter, Groq, DeepSeek and a server of one's own
    go through the same adapter (#468)."""

    @pytest.mark.parametrize(
        ("provider", "url", "name"),
        [
            ("mistral", "https://api.mistral.ai/v1/chat/completions", "Mistral AI"),
            (
                "gemini",
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                "Google",
            ),
            ("openrouter", "https://openrouter.ai/api/v1/chat/completions", "OpenRouter"),
            ("groq", "https://api.groq.com/openai/v1/chat/completions", "Groq"),
            ("deepseek", "https://api.deepseek.com/v1/chat/completions", "DeepSeek"),
        ],
    )
    async def test_each_answers_at_its_address_under_its_name(self, provider, url, name):
        model, seen = _model(
            lambda request: httpx.Response(200, content=_sse("ok")),
            endpoint=OPENAI_ENDPOINTS[provider],
        )

        assert await _read(model) == "ok"
        assert model.remote_provider == name
        assert str(seen[0].url) == url
        body = json.loads(seen[0].content)
        # Only OpenAI has moved to the new name of the length limit.
        assert body["max_tokens"] > ANSWER_MAX_TOKENS
        assert "max_completion_tokens" not in body

    async def test_errors_name_the_provider(self):
        model, _ = _model(
            lambda request: httpx.Response(401, json=[{"error": {"message": "no"}}]),
            endpoint=OPENAI_ENDPOINTS["mistral"],
        )

        with pytest.raises(ChatModelError, match="Mistral AI refused the API key"):
            await _read(model)

    async def test_a_server_of_ones_own_is_named_by_its_host_and_may_need_no_key(self):
        model, seen = _model(
            lambda request: httpx.Response(200, content=_sse("ok")),
            endpoint=build_custom_endpoint("http://llm.internal:8000/v1/"),
            api_key=None,
        )

        assert await _read(model) == "ok"
        assert model.remote_provider == "llm.internal"
        assert str(seen[0].url) == "http://llm.internal:8000/v1/chat/completions"
        assert "authorization" not in seen[0].headers


class TestWiring:
    @staticmethod
    def _with(monkeypatch, **changes):
        monkeypatch.setattr(factories, "settings", replace(settings, **changes))

    def test_openai_is_built_from_the_config_and_its_key(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")
        config = _hosted(_CONFIG, "openai", "gpt-x", _KEY)

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            model = factories.build_chat_model(config)

        assert isinstance(model, OpenAIChatModel)
        assert (model.model_id, model.remote_provider) == ("gpt-x", "OpenAI")
        assert "leave this machine" in caplog.text
        assert _KEY not in caplog.text
        assert _KEY not in repr(config)

    @pytest.mark.parametrize("provider", ["mistral", "gemini", "openrouter", "groq", "deepseek"])
    def test_each_compatible_provider_is_built(self, monkeypatch, provider):
        self._with(monkeypatch, ask_chat_model="ollama")

        model = factories.build_chat_model(_hosted(_CONFIG, provider, "some/model", _KEY))

        assert isinstance(model, OpenAIChatModel)
        assert model.remote_provider == OPENAI_ENDPOINTS[provider].name

    def test_without_a_key_ask_has_no_model(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            assert factories.build_chat_model(replace(_CONFIG, provider="mistral")) is None

        assert "has no API key" in caplog.text

    def test_a_server_of_ones_own_needs_an_address_and_a_model_not_a_key(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")
        custom = _hosted(_CONFIG, "custom", "local-model")

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            assert factories.build_chat_model(custom) is None
        model = factories.build_chat_model(replace(custom, custom_base_url="http://llm:8000/v1"))

        assert "no address or no model" in caplog.text
        assert isinstance(model, OpenAIChatModel)
        assert model.remote_provider == "llm"

    def test_the_environment_seeds_every_provider_key(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", f" {_KEY} ")
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
        monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
        # The keys are read with the other settings, then handed to the wiring.
        keys = Settings.from_env().hosted_api_keys
        self._with(
            monkeypatch, ask_chat_model="openai", ask_openai_model="gpt-x", hosted_api_keys=keys
        )

        seeded = factories.build_env_reasoning_config()

        assert (seeded.provider, seeded.hosted_model("openai")) == ("openai", "gpt-x")
        assert seeded.hosted_key("openai") == _KEY
        assert seeded.hosted_key("openrouter") == "sk-or-test"
        assert seeded.hosted_key("mistral") is None
        assert seeded.hosted_model("mistral") == "mistral-medium-latest"

    def test_the_model_name_is_read_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("ASK_CHAT_MODEL", "openai")
        monkeypatch.setenv("ASK_OPENAI_MODEL", " gpt-y ")

        loaded = Settings.from_env()

        assert (loaded.ask_chat_model, loaded.ask_openai_model) == ("openai", "gpt-y")

    def test_any_hosted_provider_can_be_named_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("ASK_CHAT_MODEL", "openrouter")

        assert Settings.from_env().ask_chat_model == "openrouter"


def _models(*ids: str) -> dict:
    return {"object": "list", "data": [{"id": i, "object": "model"} for i in ids]}


class TestTheProbe:
    @staticmethod
    def _probe(handler, endpoint=OPENAI_ENDPOINTS["openai"]):
        seen: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        return OpenAIProbe(endpoint, transport=httpx.MockTransport(record)), seen

    async def test_an_accepted_key_names_the_model(self):
        probe, seen = self._probe(lambda request: httpx.Response(200, json=_models(_MODEL)))

        result = await probe.probe(_KEY, _MODEL)

        assert (result.reachable, result.models, result.error) == (True, [_MODEL], None)
        assert str(seen[0].url) == "https://api.openai.com/v1/models"
        assert seen[0].headers["authorization"] == f"Bearer {_KEY}"

    async def test_a_model_with_a_slash_is_looked_up_in_the_list(self):
        probe, _ = self._probe(
            lambda request: httpx.Response(200, json=_models("openai/gpt-oss-120b")),
            OPENAI_ENDPOINTS["groq"],
        )

        assert (await probe.probe(_KEY, "openai/gpt-oss-120b")).reachable
        missing = await probe.probe(_KEY, "meta/unknown")
        assert missing.reachable is False
        assert "does not offer the model meta/unknown" in missing.error

    async def test_gemini_lists_its_models_with_a_prefix(self):
        probe, seen = self._probe(
            lambda request: httpx.Response(200, json=_models("models/gemini-flash-latest")),
            OPENAI_ENDPOINTS["gemini"],
        )

        assert (await probe.probe(_KEY, "gemini-flash-latest")).reachable
        assert str(seen[0].url).endswith("/v1beta/openai/models")

    async def test_openrouter_checks_the_key_on_its_own_route(self):
        def answer(request):
            if request.url.path.endswith("/key"):
                return httpx.Response(401, json={"error": {"message": "no"}})
            return httpx.Response(200, json=_models("openrouter/auto"))

        probe, seen = self._probe(answer, OPENAI_ENDPOINTS["openrouter"])

        result = await probe.probe(_KEY, "openrouter/auto")

        assert result.reachable is False
        assert "OpenRouter refused this API key" in result.error
        assert [request.url.path for request in seen] == ["/api/v1/key"]

    async def test_a_server_of_ones_own_is_checked_at_the_address_given(self):
        probe, seen = self._probe(lambda request: httpx.Response(200, json=_models("m")), None)

        result = await probe.probe(None, "m", base_url="http://llm:8000/v1")

        assert result.reachable
        assert str(seen[0].url) == "http://llm:8000/v1/models"
        assert "authorization" not in seen[0].headers

    async def test_an_address_without_a_model_list_is_said(self):
        probe, _ = self._probe(lambda request: httpx.Response(404), None)

        result = await probe.probe(None, "m", base_url="http://llm:8000")

        assert result.reachable is False
        assert "check the address" in result.error

    async def test_an_empty_list_says_nothing_against_the_model(self):
        probe, _ = self._probe(lambda request: httpx.Response(200, json={"data": []}))

        assert (await probe.probe(_KEY, _MODEL)).reachable

    @pytest.mark.parametrize(
        ("status", "said"),
        [
            (401, "OpenAI refused this API key"),
            (403, "OpenAI refused this API key"),
            (429, "rate limited or out of quota"),
            (500, "See the server log"),
        ],
    )
    async def test_a_refusal_is_a_result_that_says_what_to_check(self, status, said, caplog):
        body = {"error": {"message": "api said no"}}
        probe, _ = self._probe(lambda request: httpx.Response(status, json=body))

        with caplog.at_level(logging.WARNING, logger="infra.llm.openai_probe"):
            result = await probe.probe(_KEY, _MODEL)

        assert result.reachable is False
        assert said in result.error
        assert "api said no" not in result.error
        assert _KEY not in result.error
        assert _KEY not in caplog.text

    async def test_a_network_failure_is_a_result(self):
        def unreachable(request):
            raise httpx.ConnectError("no route", request=request)

        result = await self._probe(unreachable)[0].probe(_KEY, _MODEL)

        assert (result.reachable, "could not be reached" in result.error) == (False, True)
