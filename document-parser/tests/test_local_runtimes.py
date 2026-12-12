"""Local runtimes for Ask (#470): Tetra beside Ollama, and a model downloaded
from Settings through the runtime's `POST /api/pull`."""

from __future__ import annotations

import json
from dataclasses import replace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.config import router
from bootstrap import factories
from domain.app_config import (
    HOSTED_PROVIDERS,
    LOCAL_PROVIDERS,
    LLMHostProbeResult,
    PullProgress,
    ReasoningConfig,
    ReasoningDiagnostics,
    validate_reasoning_config,
)
from infra.llm.ollama_chat import OllamaChatModel
from infra.llm.ollama_pull import OllamaPuller
from services.app_config_service import (
    AppConfigReadOnlyError,
    AppConfigService,
    AppConfigValidationError,
)
from tests.app_config_fakes import FakeKeyProbe, FakeSecretBox
from tests.app_state import wire_state

ENV = ReasoningConfig(
    enabled=True, ollama_host="http://env-host:11434", model_id="env-model:7b", max_iterations=5
)
TETRA = replace(ENV, provider="tetra", tetra_host="http://gpu-box:11435", tetra_model="qwen3:8b")


class _Repo:
    def __init__(self, rows: dict[str, str] | None = None) -> None:
        self.rows = dict(rows or {})

    async def get_namespace(self, namespace: str) -> dict[str, str]:
        return dict(self.rows)

    async def delete_namespace(self, namespace: str) -> int:
        removed = len(self.rows)
        self.rows.clear()
        return removed

    async def replace_namespace(self, namespace: str, values: dict[str, str]) -> None:
        self.rows = dict(values)


class _HostProbe:
    async def probe(self, host: str) -> LLMHostProbeResult:
        return LLMHostProbeResult(reachable=True)


class _Puller:
    """Replays `steps` and records what it was asked for."""

    def __init__(self, steps: list[PullProgress] | None = None) -> None:
        self.steps = steps or [PullProgress(status="success")]
        self.calls: list[tuple[str, str]] = []

    async def pull(self, host: str, model: str):
        self.calls.append((host, model))
        for step in self.steps:
            yield step


def _service(*, rows=None, read_only=False, puller=None, with_puller=True):
    repo = _Repo(rows)
    applied: list[ReasoningConfig] = []
    service = AppConfigService(
        repo=repo,
        env_defaults=ENV,
        provider_type="ollama",
        read_only=read_only,
        probe=_HostProbe(),
        key_probes={"anthropic": FakeKeyProbe()},
        secret_box=FakeSecretBox(),
        apply_config=applied.append,
        diagnostics_provider=lambda: ReasoningDiagnostics(
            deps_present=True, provenance="test", available=True
        ),
        puller=(puller or _Puller()) if with_puller else None,
    )
    return service, repo, applied


async def _drain(steps) -> list[PullProgress]:
    return [step async for step in steps]


class TestTetraIsALocalRuntime:
    def test_it_is_local_not_hosted(self):
        assert LOCAL_PROVIDERS == ("ollama", "tetra")
        assert "tetra" not in HOSTED_PROVIDERS
        assert "ollama" not in HOSTED_PROVIDERS

    def test_its_address_is_checked_and_its_model_needed_when_in_use(self):
        assert validate_reasoning_config(TETRA) == []
        bad = replace(TETRA, tetra_host="gpu-box", tetra_model=" ")
        errors = validate_reasoning_config(bad)
        assert any("tetra_host" in error for error in errors)
        assert "tetra_model must not be empty" in errors
        # Not in use, an empty model is no error.
        assert (
            validate_reasoning_config(replace(bad, provider="ollama", tetra_host=ENV.tetra_host))
            == []
        )

    async def test_its_address_and_model_are_saved_and_read_back(self):
        service, repo, applied = _service()

        view = await service.update_reasoning(TETRA)

        assert repo.rows["tetra_host"] == "http://gpu-box:11435"
        assert repo.rows["tetra_model"] == "qwen3:8b"
        assert applied == [TETRA]
        assert view.sources["tetra_host"] == view.sources["tetra_model"] == "db"

    async def test_without_rows_the_defaults_hold(self):
        service, _, _ = _service()

        config = (await service.get_reasoning()).config

        assert (config.tetra_host, config.tetra_model) == ("http://localhost:11435", "qwen3:4b")

    def test_ask_answers_through_the_ollama_adapter_at_tetras_address(self, monkeypatch):
        monkeypatch.setattr(
            factories,
            "settings",
            replace(factories.settings, ask_chat_model="ollama", llm_provider_type="ollama"),
        )

        chat = factories.build_chat_model(TETRA)

        assert isinstance(chat, OllamaChatModel)
        assert chat.model_id == "qwen3:8b"
        assert chat._host == "http://gpu-box:11435"


class TestPullModelIsChecked:
    async def test_it_hands_the_stripped_request_to_the_puller(self):
        puller = _Puller([PullProgress(status="pulling", total=10, completed=4)])
        service, _, _ = _service(puller=puller)

        steps = await _drain(service.pull_model("tetra", " http://gpu-box:11435 ", " qwen3:4b "))

        assert puller.calls == [("http://gpu-box:11435", "qwen3:4b")]
        assert steps == [PullProgress(status="pulling", total=10, completed=4)]

    def test_refused_on_a_read_only_deployment(self):
        service, _, _ = _service(read_only=True)

        with pytest.raises(AppConfigReadOnlyError):
            service.pull_model("ollama", "http://localhost:11434", "qwen3:4b")

    @pytest.mark.parametrize(
        ("provider", "host", "model"),
        [
            ("anthropic", "http://localhost:11434", "qwen3:4b"),
            ("ollama", "localhost:11434", "qwen3:4b"),
            ("ollama", "http://localhost:11434", "  "),
            ("ollama", "http://localhost:11434", "m" * 201),
        ],
    )
    def test_refused_before_any_request(self, provider, host, model):
        puller = _Puller()
        service, _, _ = _service(puller=puller)

        with pytest.raises(AppConfigValidationError):
            service.pull_model(provider, host, model)
        assert puller.calls == []

    def test_refused_where_nothing_can_pull(self):
        service, _, _ = _service(with_puller=False)

        with pytest.raises(AppConfigValidationError):
            service.pull_model("ollama", "http://localhost:11434", "qwen3:4b")


def _transport(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def _ndjson(*lines: dict) -> bytes:
    return b"".join(json.dumps(line).encode() + b"\n" for line in lines)


class TestOllamaPuller:
    async def test_streams_the_runtimes_steps(self):
        seen: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append({"url": str(request.url), "body": json.loads(request.content)})
            return httpx.Response(
                200,
                content=_ndjson(
                    {"status": "pulling manifest"},
                    {
                        "status": "pulling 5e1b",
                        "digest": "sha256:5e1b",
                        "total": 100,
                        "completed": 40,
                    },
                    {"status": "success"},
                ),
            )

        puller = OllamaPuller(transport=_transport(handler))

        steps = await _drain(puller.pull("http://localhost:11435/", "qwen3:4b"))

        assert seen == [
            {
                "url": "http://localhost:11435/api/pull",
                "body": {"model": "qwen3:4b", "stream": True},
            }
        ]
        assert steps == [
            PullProgress(status="pulling manifest"),
            PullProgress(status="pulling 5e1b", total=100, completed=40),
            PullProgress(status="success"),
        ]

    async def test_an_error_line_ends_the_stream(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                content=_ndjson(
                    {"status": "pulling manifest"},
                    {"error": "pull model manifest: file does not exist"},
                    {"status": "never read"},
                ),
            )

        steps = await _drain(OllamaPuller(transport=_transport(handler)).pull("http://h:1", "x"))

        assert steps[-1] == PullProgress(
            status="error", error="pull model manifest: file does not exist"
        )
        assert len(steps) == 2

    async def test_a_refusal_says_the_runtimes_reason(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                404,
                json={"error": "model 'llama3' is not in the llvq library, which pulls qwen3:4b"},
            )

        steps = await _drain(
            OllamaPuller(transport=_transport(handler)).pull("http://h:1", "llama3")
        )

        assert steps == [
            PullProgress(
                status="error",
                error="model 'llama3' is not in the llvq library, which pulls qwen3:4b",
            )
        ]

    async def test_a_runtime_that_does_not_answer_is_an_error_step(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused")

        steps = await _drain(OllamaPuller(transport=_transport(handler)).pull("http://h:1", "x"))

        assert steps == [PullProgress(status="error", error="Connection refused")]

    async def test_a_metadata_address_is_refused_without_a_request(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise AssertionError("no request may leave")

        puller = OllamaPuller(transport=_transport(handler))

        steps = await _drain(puller.pull("http://169.254.169.254", "x"))

        assert len(steps) == 1
        assert steps[0].error is not None


def _client(*, read_only=False, puller=None, admin_token=None):
    service, _, _ = _service(read_only=read_only, puller=puller)
    app = FastAPI()
    app.include_router(router)
    wire_state(app, app_config_service=service, admin_token=admin_token)
    return TestClient(app)


class TestPullRoute:
    def test_streams_ndjson_steps_in_camel_case(self):
        puller = _Puller(
            [
                PullProgress(status="pulling", total=8, completed=2),
                PullProgress(status="success"),
            ]
        )
        client = _client(puller=puller)

        resp = client.post(
            "/api/config/reasoning/pull",
            json={"provider": "tetra", "host": "http://localhost:11435", "model": "qwen3:4b"},
        )

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/x-ndjson")
        assert resp.headers["x-accel-buffering"] == "no"
        lines = [json.loads(line) for line in resp.text.splitlines()]
        assert lines == [
            {"status": "pulling", "total": 8, "completed": 2, "error": None},
            {"status": "success", "total": None, "completed": None, "error": None},
        ]
        assert puller.calls == [("http://localhost:11435", "qwen3:4b")]

    def test_a_hosted_provider_is_a_400(self):
        resp = _client().post(
            "/api/config/reasoning/pull",
            json={"provider": "openai", "host": "http://localhost:11434", "model": "m"},
        )

        assert resp.status_code == 400

    def test_a_read_only_deployment_is_a_403(self):
        resp = _client(read_only=True).post(
            "/api/config/reasoning/pull",
            json={"provider": "ollama", "host": "http://localhost:11434", "model": "m"},
        )

        assert resp.status_code == 403

    def test_it_needs_the_admin_token_when_the_server_has_one(self):
        puller = _Puller()
        client = _client(puller=puller, admin_token="test-admin-token-0123456789")
        body = {"provider": "ollama", "host": "http://localhost:11434", "model": "m"}

        refused = client.post("/api/config/reasoning/pull", json=body)
        allowed = client.post(
            "/api/config/reasoning/pull",
            json=body,
            headers={"X-Admin-Token": "test-admin-token-0123456789"},
        )

        assert refused.status_code == 401
        assert allowed.status_code == 200
        assert len(puller.calls) == 1

    def test_the_config_carries_tetra(self):
        body = _client().get("/api/config/reasoning").json()

        assert body["tetraHost"] == "http://localhost:11435"
        assert body["tetraModel"] == "qwen3:4b"
        assert body["sources"]["tetraHost"] == "env"
