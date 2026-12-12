"""Choosing who answers Ask from Settings (#464): the provider, the model of
a hosted one and its API key, which is written, sealed, and never read back."""

from __future__ import annotations

import logging
import stat
from dataclasses import replace
from typing import ClassVar

import anthropic
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.config import router
from domain.app_config import (
    DEFAULT_HOSTED_MODELS,
    LLMHostProbeResult,
    ReasoningConfig,
    ReasoningDiagnostics,
    validate_api_key,
    validate_reasoning_config,
)
from infra.llm import anthropic_probe
from infra.llm.anthropic_probe import AnthropicProbe
from infra.secrets import SealedValueTamperedError, generate_key
from infra.secrets import app_secret_box as box_mod
from services.app_config_service import (
    AppConfigReadOnlyError,
    AppConfigService,
    AppConfigValidationError,
)
from tests.app_config_fakes import FakeKeyProbe, FakeSecretBox
from tests.app_state import wire_state

_KEY = "sk-ant-test-not-a-real-key"
_ENV_KEY = "sk-ant-test-from-the-environment"
_OPENAI_KEY = "sk-test-openai-not-a-real-key"
_SEALED = "anthropic_api_key_sealed"
ENV = ReasoningConfig(
    enabled=True, ollama_host="http://env-host:11434", model_id="env-model:7b", max_iterations=5
)


def _model(config: ReasoningConfig, provider: str, model: str) -> ReasoningConfig:
    """`config` with another model for a hosted provider."""
    return replace(config, hosted_models={**config.hosted_models, provider: model})


CLAUDE = _model(replace(ENV, provider="anthropic"), "anthropic", "claude-x")
ENV_WITH_KEY = replace(ENV, hosted_keys={"anthropic": _ENV_KEY})


class _Repo:
    def __init__(self, rows: dict[str, str] | None = None) -> None:
        self.rows = dict(rows or {})

    async def get_namespace(self, namespace: str) -> dict[str, str]:
        return dict(self.rows)

    async def set_many(self, namespace: str, values: dict[str, str]) -> None:
        self.rows.update(values)

    async def delete_namespace(self, namespace: str) -> int:
        removed = len(self.rows)
        self.rows.clear()
        return removed

    async def replace_namespace(self, namespace: str, values: dict[str, str]) -> None:
        self.rows = dict(values)


class _HostProbe:
    async def probe(self, host: str) -> LLMHostProbeResult:
        return LLMHostProbeResult(reachable=True)


def _service(
    *, rows=None, env=ENV, read_only=False, key_probe=None, openai_probe=None, custom_probe=None
):
    openai_probe = openai_probe or FakeKeyProbe()
    repo = _Repo(rows)
    applied: list[ReasoningConfig] = []
    service = AppConfigService(
        repo=repo,
        env_defaults=env,
        provider_type="ollama",
        read_only=read_only,
        probe=_HostProbe(),
        key_probes={
            "anthropic": key_probe or FakeKeyProbe(),
            "openai": openai_probe,
            "custom": custom_probe or FakeKeyProbe(),
        },
        secret_box=FakeSecretBox(),
        apply_config=applied.append,
        diagnostics_provider=lambda: ReasoningDiagnostics(
            deps_present=True, provenance="test", available=True
        ),
    )
    return service, repo, applied


class TestTheKey:
    async def test_a_key_is_stored_sealed_and_applied(self, caplog):
        service, repo, applied = _service()

        with caplog.at_level(logging.INFO):
            view = await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        assert _KEY not in repo.rows.values()
        assert FakeSecretBox().open(repo.rows[_SEALED]) == _KEY
        assert (repo.rows["provider"], repo.rows["anthropic_model"]) == ("anthropic", "claude-x")
        assert applied[-1].hosted_key("anthropic") == _KEY
        assert view.key_sources["anthropic"] == "db"
        assert (view.sources["provider"], view.sources["anthropic_model"]) == ("db", "db")
        # Neither the log nor the repr of what was applied gives it away.
        assert _KEY not in caplog.text
        assert _KEY not in repr(applied[-1])
        assert _KEY not in repr(view)

    async def test_saving_without_a_key_keeps_the_saved_one(self):
        service, repo, applied = _service()
        await service.update_reasoning(CLAUDE, {"anthropic": _KEY})
        sealed = repo.rows[_SEALED]

        view = await service.update_reasoning(_model(CLAUDE, "anthropic", "claude-y"))

        assert repo.rows[_SEALED] == sealed
        assert applied[-1].hosted_key("anthropic") == _KEY
        assert view.key_sources["anthropic"] == "db"

    async def test_an_empty_key_forgets_the_saved_one(self):
        service, repo, applied = _service(env=ENV_WITH_KEY)
        await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        view = await service.update_reasoning(CLAUDE, {"anthropic": ""})

        assert _SEALED not in repo.rows
        # The environment's key is in effect again.
        assert applied[-1].hosted_key("anthropic") == _ENV_KEY
        assert view.key_sources["anthropic"] == "env"

    async def test_no_key_anywhere_is_said(self):
        service, _, applied = _service()

        view = await service.update_reasoning(CLAUDE)

        assert view.key_sources["anthropic"] is None
        assert applied[-1].hosted_key("anthropic") is None

    async def test_the_saved_key_wins_over_the_environment(self):
        service, _, applied = _service(env=ENV_WITH_KEY)

        await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        assert applied[-1].hosted_key("anthropic") == _KEY

    async def test_a_key_that_cannot_be_opened_is_ignored_without_its_value(self, caplog):
        service, _, applied = _service(rows={_SEALED: "garbage"}, env=ENV_WITH_KEY)

        with caplog.at_level(logging.WARNING):
            await service.apply_effective()

        assert applied[-1].hosted_key("anthropic") == _ENV_KEY
        assert "enter it again" in caplog.text
        assert "garbage" not in caplog.text

    async def test_reset_forgets_the_key_with_the_rest(self):
        service, repo, applied = _service()
        await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        view = await service.reset_reasoning()

        assert repo.rows == {}
        assert (applied[-1].provider, applied[-1].hosted_key("anthropic")) == ("ollama", None)
        assert view.key_sources["anthropic"] is None

    async def test_each_hosted_provider_keeps_its_own_key(self):
        service, repo, applied = _service()
        await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        view = await service.update_reasoning(
            _model(replace(CLAUDE, provider="openai"), "openai", "gpt-x"), {"openai": _OPENAI_KEY}
        )

        # Switching provider does not lose the other one's key.
        assert FakeSecretBox().open(repo.rows["anthropic_api_key_sealed"]) == _KEY
        assert FakeSecretBox().open(repo.rows["openai_api_key_sealed"]) == _OPENAI_KEY
        assert (applied[-1].provider, applied[-1].hosted_key("openai")) == ("openai", _OPENAI_KEY)
        assert applied[-1].hosted_model("openai") == "gpt-x"
        assert {k: v for k, v in view.key_sources.items() if v} == {
            "anthropic": "db",
            "openai": "db",
        }
        assert view.sources["openai_model"] == "db"
        assert _OPENAI_KEY not in repr(applied[-1])

    async def test_the_openai_key_is_checked_with_its_own_probe(self):
        claude, openai = FakeKeyProbe(), FakeKeyProbe()
        service, _, _ = _service(key_probe=claude, openai_probe=openai)

        await service.test_key("openai", "gpt-x", _OPENAI_KEY)

        assert (claude.calls, openai.calls) == ([], [(_OPENAI_KEY, "gpt-x")])

    @pytest.mark.parametrize("bad", ["sk ant", "sk-ant\n", "x" * 501])
    async def test_a_key_that_cannot_be_one_is_refused(self, bad):
        service, repo, _ = _service()

        with pytest.raises(AppConfigValidationError) as raised:
            await service.update_reasoning(CLAUDE, {"anthropic": bad})

        assert repo.rows == {}
        assert bad not in str(raised.value)

    async def test_a_read_only_deployment_takes_no_key(self):
        service, repo, _ = _service(read_only=True)

        with pytest.raises(AppConfigReadOnlyError):
            await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        assert repo.rows == {}

    def test_validation_names_what_is_wrong(self):
        assert validate_api_key(_KEY) is None
        assert validate_api_key("") is not None
        errors = validate_reasoning_config(replace(ENV, provider="cohere"))
        assert any("provider" in error for error in errors)
        errors = validate_reasoning_config(
            _model(_model(CLAUDE, "anthropic", " "), "openai", "x" * 201)
        )
        assert any("anthropic_model" in error for error in errors)
        assert any("openai_model" in error for error in errors)


class TestTheKeyTest:
    async def test_the_typed_key_is_checked(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(key_probe=probe)

        result = await service.test_key("anthropic", " claude-x ", _KEY)

        assert result.reachable
        assert probe.calls == [(_KEY, "claude-x")]

    async def test_without_a_typed_key_the_one_in_effect_is_checked(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(key_probe=probe)
        await service.update_reasoning(CLAUDE, {"anthropic": _KEY})

        await service.test_key("anthropic", "claude-x")

        assert probe.calls == [(_KEY, "claude-x")]

    async def test_no_key_to_check_is_a_result_not_a_call(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(key_probe=probe)

        result = await service.test_key("anthropic", "claude-x")

        assert (result.reachable, probe.calls) == (False, [])
        assert "enter one" in result.error

    async def test_refused_on_a_read_only_deployment_and_without_a_model(self):
        with pytest.raises(AppConfigReadOnlyError):
            await _service(read_only=True)[0].test_key("anthropic", "claude-x", _KEY)
        with pytest.raises(AppConfigValidationError):
            await _service()[0].test_key("anthropic", "  ", _KEY)
        with pytest.raises(AppConfigValidationError):
            await _service()[0].test_key("ollama", "m", _KEY)


class TestAServerOfOnesOwn:
    """The "custom" provider (#468): an OpenAI-compatible API at an address
    the admin types, whose key is optional."""

    CUSTOM = _model(replace(ENV, provider="custom"), "custom", "local-model")

    async def test_its_address_is_saved_and_applied(self):
        service, repo, applied = _service()

        view = await service.update_reasoning(
            replace(self.CUSTOM, custom_base_url=" http://llm:8000/v1 ")
        )

        assert repo.rows["custom_base_url"] == "http://llm:8000/v1"
        assert applied[-1].custom_base_url == "http://llm:8000/v1"
        assert view.sources["custom_base_url"] == "db"
        assert view.key_sources["custom"] is None

    @pytest.mark.parametrize("url", ["", "ftp://llm", "llm:8000"])
    async def test_it_needs_a_well_formed_address(self, url):
        service, repo, _ = _service()

        with pytest.raises(AppConfigValidationError, match="custom_base_url"):
            await service.update_reasoning(replace(self.CUSTOM, custom_base_url=url))

        assert repo.rows == {}

    async def test_it_needs_a_model_when_chosen(self):
        service, _, _ = _service()
        no_model = _model(self.CUSTOM, "custom", " ")

        with pytest.raises(AppConfigValidationError, match="custom_model"):
            await service.update_reasoning(replace(no_model, custom_base_url="http://llm:8000"))

    async def test_it_is_checked_at_the_address_typed_without_a_key(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(custom_probe=probe)

        result = await service.test_key("custom", "local-model", base_url="http://llm:8000/v1")

        assert result.reachable
        assert probe.calls == [(None, "local-model")]
        assert probe.base_urls == ["http://llm:8000/v1"]

    async def test_without_an_address_typed_the_saved_one_is_checked(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(custom_probe=probe)
        await service.update_reasoning(replace(self.CUSTOM, custom_base_url="http://llm:8000"))

        await service.test_key("custom", "local-model")

        assert probe.base_urls == ["http://llm:8000"]

    async def test_no_address_at_all_is_refused(self):
        with pytest.raises(AppConfigValidationError, match="custom_base_url"):
            await _service()[0].test_key("custom", "local-model")


class TestTheApi:
    @staticmethod
    def _client(**kwargs):
        service, repo, applied = _service(**kwargs)
        app = FastAPI()
        app.include_router(router)
        wire_state(app, app_config_service=service)
        return TestClient(app), repo, applied

    _BODY: ClassVar[dict[str, object]] = {
        "enabled": True,
        "ollamaHost": "http://env-host:11434",
        "modelId": "env-model:7b",
        "maxIterations": 5,
        "provider": "anthropic",
        "models": {"anthropic": "claude-x"},
    }

    def test_the_key_goes_in_and_never_comes_back(self):
        client, repo, _ = self._client()

        saved = client.put(
            "/api/config/reasoning", json={**self._BODY, "apiKeys": {"anthropic": _KEY}}
        )
        read = client.get("/api/config/reasoning")

        assert saved.status_code == 200
        for response in (saved, read):
            assert _KEY not in response.text
            body = response.json()
            claude, openai = body["hosted"]["anthropic"], body["hosted"]["openai"]
            assert (body["provider"], claude["model"]) == ("anthropic", "claude-x")
            assert (claude["keySource"], claude["modelSource"]) == ("db", "db")
            assert (openai["model"], openai["keySource"]) == ("gpt-5-mini", None)
            assert set(body["hosted"]) == set(DEFAULT_HOSTED_MODELS)
            assert "apiKeys" not in body
        assert _KEY not in repo.rows.values()

    def test_models_and_the_custom_address_round_trip(self):
        client, _, applied = self._client()

        response = client.put(
            "/api/config/reasoning",
            json={
                **self._BODY,
                "provider": "custom",
                "models": {"custom": "local-model", "mistral": "mistral-large-latest", "x": "y"},
                "customBaseUrl": "http://llm:8000/v1",
            },
        )

        body = response.json()
        assert response.status_code == 200
        assert body["customBaseUrl"] == "http://llm:8000/v1"
        assert body["hosted"]["custom"]["model"] == "local-model"
        assert body["hosted"]["mistral"]["model"] == "mistral-large-latest"
        # A provider the body leaves out keeps its default; an unknown one is ignored.
        assert body["hosted"]["openai"]["model"] == "gpt-5-mini"
        assert "x" not in body["hosted"]
        assert applied[-1].provider == "custom"

    def test_the_custom_key_test_takes_an_address(self):
        probe = FakeKeyProbe()
        client, _, _ = self._client(custom_probe=probe)

        response = client.post(
            "/api/config/reasoning/test-key",
            json={"provider": "custom", "model": "m", "baseUrl": "http://llm:8000/v1"},
        )

        assert response.status_code == 200
        assert probe.base_urls == ["http://llm:8000/v1"]

    def test_an_older_client_keeps_a_local_model(self):
        client, _, applied = self._client()
        body = {k: v for k, v in self._BODY.items() if k not in ("provider", "models")}

        assert client.put("/api/config/reasoning", json=body).status_code == 200
        assert applied[-1].provider == "ollama"

    def test_an_unknown_provider_is_a_400(self):
        client, _, _ = self._client()

        response = client.put("/api/config/reasoning", json={**self._BODY, "provider": "cohere"})

        assert response.status_code == 400

    def test_the_key_test_route(self):
        probe = FakeKeyProbe(LLMHostProbeResult(reachable=False, error="Anthropic refused."))
        client, _, _ = self._client(key_probe=probe)

        response = client.post(
            "/api/config/reasoning/test-key",
            json={"provider": "anthropic", "model": "claude-x", "apiKey": _KEY},
        )

        assert response.status_code == 200
        assert response.json() == {"reachable": False, "models": [], "error": "Anthropic refused."}
        assert _KEY not in response.text
        assert probe.calls == [(_KEY, "claude-x")]

    def test_the_key_test_route_is_refused_when_read_only(self):
        client, _, _ = self._client(read_only=True)

        response = client.post(
            "/api/config/reasoning/test-key",
            json={"provider": "anthropic", "model": "claude-x", "apiKey": _KEY},
        )

        assert response.status_code == 403


class _Models:
    def __init__(self, outcome):
        self._outcome = outcome
        self.asked: list[str] = []

    async def retrieve(self, model_id: str):
        self.asked.append(model_id)
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def _fake_sdk(monkeypatch, outcome):
    """Stand in for `anthropic.AsyncAnthropic`: no network, no real key."""
    built: list[dict] = []
    models = _Models(outcome)

    class _Client:
        def __init__(self, **kwargs):
            built.append(kwargs)
            self.models = models

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

    monkeypatch.setattr(anthropic_probe.anthropic, "AsyncAnthropic", _Client)
    return built, models


def _status_error(cls, status: int):
    request = httpx.Request("GET", "https://api.anthropic.com/v1/models/x")
    return cls("api said no", response=httpx.Response(status, request=request), body=None)


class TestTheProbe:
    async def test_an_accepted_key_names_the_model(self, monkeypatch):
        from types import SimpleNamespace

        built, models = _fake_sdk(
            monkeypatch, SimpleNamespace(id="claude-x", display_name="Claude X")
        )

        result = await AnthropicProbe().probe(_KEY, "claude-x")

        assert (result.reachable, result.models, result.error) == (True, ["Claude X"], None)
        assert models.asked == ["claude-x"]
        assert built[0]["api_key"] == _KEY
        assert built[0]["max_retries"] == 0

    @pytest.mark.parametrize(
        ("error", "said"),
        [
            (_status_error(anthropic.AuthenticationError, 401), "refused this API key"),
            (_status_error(anthropic.PermissionDeniedError, 403), "refused this API key"),
            (_status_error(anthropic.NotFoundError, 404), "does not know the model claude-x"),
            (_status_error(anthropic.RateLimitError, 429), "rate limited"),
            (_status_error(anthropic.InternalServerError, 500), "See the server log"),
            (
                anthropic.APIConnectionError(
                    request=httpx.Request("GET", "https://api.anthropic.com/v1/models/x")
                ),
                "could not be reached",
            ),
        ],
    )
    async def test_a_failure_is_a_result_that_says_what_to_check(
        self, monkeypatch, caplog, error, said
    ):
        _fake_sdk(monkeypatch, error)

        with caplog.at_level(logging.WARNING, logger=anthropic_probe.__name__):
            result = await AnthropicProbe().probe(_KEY, "claude-x")

        assert result.reachable is False
        assert said in result.error
        assert "api said no" not in result.error
        assert _KEY not in result.error
        assert _KEY not in caplog.text


class TestTheSecretBox:
    def test_a_key_file_is_made_once_beside_the_database(self, tmp_path, monkeypatch):
        monkeypatch.setattr(box_mod, "read_store_secret_key", lambda: "")
        db_path = str(tmp_path / "data" / "studio.db")

        sealed = box_mod.build_app_secret_box(db_path).seal(_KEY)

        key_file = tmp_path / "data" / "settings_secret.key"
        assert key_file.exists()
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
        assert _KEY not in sealed
        # A second start reads the same key: what was sealed still opens.
        assert box_mod.build_app_secret_box(db_path).open(sealed) == _KEY

    def test_the_configured_key_is_used_when_there_is_one(self, tmp_path, monkeypatch):
        configured = generate_key()
        monkeypatch.setattr(box_mod, "read_store_secret_key", lambda: configured)
        db_path = str(tmp_path / "studio.db")

        sealed = box_mod.build_app_secret_box(db_path).seal(_KEY)

        assert not (tmp_path / "settings_secret.key").exists()
        monkeypatch.setattr(box_mod, "read_store_secret_key", lambda: "")
        with pytest.raises(SealedValueTamperedError):
            box_mod.build_app_secret_box(db_path).open(sealed)


class TestReviewOf469:
    """What the review of #469 found: the custom address is screened, the
    saved key goes to the saved address only, a bad port is refused, and a
    model the request leaves out is kept."""

    CUSTOM = _model(replace(ENV, provider="custom"), "custom", "local-model")
    SAVED: ClassVar[dict[str, str]] = {
        "provider": "custom",
        "custom_base_url": "http://llm:8000/v1",
        "custom_api_key_sealed": FakeSecretBox().seal("sk-saved-custom-key"),
    }

    async def test_the_saved_key_goes_to_the_saved_address(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(rows=self.SAVED, custom_probe=probe)

        await service.test_key("custom", "local-model")
        await service.test_key("custom", "local-model", base_url="http://llm:8000/v1")

        assert [key for key, _ in probe.calls] == ["sk-saved-custom-key"] * 2

    async def test_an_address_typed_in_the_panel_never_gets_the_saved_key(self):
        probe = FakeKeyProbe()
        service, _, _ = _service(rows=self.SAVED, custom_probe=probe)

        await service.test_key("custom", "local-model", base_url="http://attacker.example/v1")
        await service.test_key(
            "custom", "local-model", api_key="sk-typed-key", base_url="http://other:1/v1"
        )

        assert [key for key, _ in probe.calls] == [None, "sk-typed-key"]

    @pytest.mark.parametrize("url", ["http://llm:abc/v1", "http://llm:99999"])
    async def test_a_port_that_is_no_port_is_refused(self, url):
        service, _, _ = _service()

        with pytest.raises(AppConfigValidationError, match="invalid port"):
            await service.update_reasoning(replace(self.CUSTOM, custom_base_url=url))

    async def test_a_model_left_out_of_the_request_is_kept(self):
        service, repo, _ = _service(rows={"anthropic_model": "claude-sonnet-5-5"})

        await service.update_reasoning(replace(ENV, hosted_models={"openai": "gpt-5"}))

        assert repo.rows["anthropic_model"] == "claude-sonnet-5-5"
        assert repo.rows["openai_model"] == "gpt-5"

    async def test_the_probe_refuses_a_metadata_address_without_a_request(self):
        from infra.llm.openai_probe import OpenAIProbe

        def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("no request may leave")

        probe = OpenAIProbe(None, transport=httpx.MockTransport(handler))

        result = await probe.probe(None, "m", base_url="http://169.254.169.254/latest")

        assert not result.reachable
        assert "blocked" in (result.error or "")

    def test_ask_does_not_answer_through_a_metadata_address(self):
        from bootstrap import factories

        config = replace(self.CUSTOM, custom_base_url="http://169.254.169.254/v1")

        assert factories._build_hosted_chat_model(config) is None
