"""An OpenAI model as Ask's answer model (#464): the adapter and the key
probe, against a fake transport. No network, no real key."""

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
from infra.llm.openai_chat import OpenAIChatModel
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


def _model(handler) -> tuple[OpenAIChatModel, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return OpenAIChatModel(_MODEL, _KEY, transport=httpx.MockTransport(record)), seen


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


class TestWiring:
    @staticmethod
    def _with(monkeypatch, **changes):
        monkeypatch.setattr(factories, "settings", replace(settings, **changes))

    def test_openai_is_built_from_the_config_and_its_key(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")
        config = replace(_CONFIG, provider="openai", openai_model="gpt-x", openai_api_key=_KEY)

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            model = factories.build_chat_model(config)

        assert isinstance(model, OpenAIChatModel)
        assert (model.model_id, model.remote_provider) == ("gpt-x", "OpenAI")
        assert "leave this machine" in caplog.text
        assert _KEY not in caplog.text
        assert _KEY not in repr(config)

    def test_without_a_key_ask_has_no_model(self, monkeypatch, caplog):
        self._with(monkeypatch, ask_chat_model="ollama")

        with caplog.at_level(logging.WARNING, logger=factories.__name__):
            assert factories.build_chat_model(replace(_CONFIG, provider="openai")) is None

        assert "has no API key" in caplog.text

    def test_the_environment_seeds_openai(self, monkeypatch):
        self._with(monkeypatch, ask_chat_model="openai", ask_openai_model="gpt-x")
        monkeypatch.setenv("OPENAI_API_KEY", f" {_KEY} ")

        seeded = factories.build_env_reasoning_config()

        assert (seeded.provider, seeded.openai_model, seeded.openai_api_key) == (
            "openai",
            "gpt-x",
            _KEY,
        )

    def test_the_model_name_is_read_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("ASK_CHAT_MODEL", "openai")
        monkeypatch.setenv("ASK_OPENAI_MODEL", " gpt-y ")

        loaded = Settings.from_env()

        assert (loaded.ask_chat_model, loaded.ask_openai_model) == ("openai", "gpt-y")


class TestTheProbe:
    @staticmethod
    def _probe(handler) -> tuple[OpenAIProbe, list[httpx.Request]]:
        seen: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        return OpenAIProbe(transport=httpx.MockTransport(record)), seen

    async def test_an_accepted_key_names_the_model(self):
        probe, seen = self._probe(lambda request: httpx.Response(200, json={"id": _MODEL}))

        result = await probe.probe(_KEY, _MODEL)

        assert (result.reachable, result.models, result.error) == (True, [_MODEL], None)
        assert str(seen[0].url) == f"https://api.openai.com/v1/models/{_MODEL}"
        assert seen[0].headers["authorization"] == f"Bearer {_KEY}"

    @pytest.mark.parametrize(
        ("status", "said"),
        [
            (401, "refused this API key"),
            (404, f"does not know the model {_MODEL}"),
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
