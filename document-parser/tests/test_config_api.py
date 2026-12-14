"""Tests for `api.config` — the HTTP layer over `AppConfigService` (#317).

Wires the real service (so the router → service path and the status-code
mapping are exercised) backed by in-memory fakes, and asserts the camelCase
wire contract: config values, per-field sources keyed camelCase, diagnostics,
and the 400/403 refusals.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.config import router
from api.errors import install_error_handlers
from domain.app_config import (
    HOSTED_PROVIDERS,
    AskModelConfig,
    AskModelDiagnostics,
    LLMHostProbeResult,
)
from tests.app_config_fakes import (
    FakeAppSettingsRepo,
    FakeHostProbe,
    FakeKeyProbe,
    build_app_config_service,
)
from tests.app_state import wire_state

ENV = AskModelConfig(
    enabled=False,
    ollama_host="http://env-host:11434",
    ollama_model="env-model:7b",
)


def _make_client(
    *,
    rows: dict[str, str] | None = None,
    read_only: bool = False,
    probe_result: LLMHostProbeResult | None = None,
    key_probe: FakeKeyProbe | None = None,
    env: AskModelConfig | None = None,
) -> tuple[TestClient, list[AskModelConfig], FakeAppSettingsRepo]:
    built = build_app_config_service(
        rows=rows,
        env_defaults=env or ENV,
        read_only=read_only,
        probe=FakeHostProbe(probe_result or LLMHostProbeResult(reachable=True, models=["m:7b"])),
        key_probes={"anthropic": key_probe or FakeKeyProbe(), "openai": FakeKeyProbe()},
        diagnostics_provider=lambda: AskModelDiagnostics(
            provenance="sections ranked lexically (BM25)", available=True
        ),
    )
    app = FastAPI()
    install_error_handlers(app)
    app.include_router(router)
    wire_state(app, app_config_service=built.service)
    return TestClient(app), built.applied, built.repo


_VALID_BODY = {
    "enabled": True,
    "provider": "ollama",
    "ollamaHost": "http://new-host:11434",
    "ollamaModel": "new-model:8b",
    "tetraHost": "http://localhost:11435",
    "tetraModel": "qwen3:4b",
    "customBaseUrl": "",
}


class TestGetConfig:
    def test_env_only_wire_shape(self):
        client, _, _ = _make_client()

        resp = client.get("/api/config/ask")

        assert resp.status_code == 200
        body = resp.json()
        assert body["enabled"] is False
        assert body["ollamaHost"] == "http://env-host:11434"
        assert body["ollamaModel"] == "env-model:7b"
        assert body["sources"] == {
            "enabled": "env",
            "ollamaHost": "env",
            "ollamaModel": "env",
            "provider": "env",
            "customBaseUrl": "env",
            "tetraHost": "env",
            "tetraModel": "env",
        }
        assert body["customBaseUrl"] == ""
        assert {name: hosted["modelSource"] for name, hosted in body["hosted"].items()} == {
            name: "env" for name in HOSTED_PROVIDERS
        }
        assert body["readOnly"] is False
        assert body["diagnostics"] == {
            "provenance": "sections ranked lexically (BM25)",
            "available": True,
        }
        # Gone in 0.7.5: what only the removed reasoning agent read.
        assert not {"maxIterations", "providerType", "modelId"} & body.keys()

    def test_read_only_flag_surfaces_on_get(self):
        client, _, _ = _make_client(read_only=True)

        resp = client.get("/api/config/ask")

        assert resp.status_code == 200
        assert resp.json()["readOnly"] is True


class TestPutConfig:
    def test_happy_path_persists_and_rebuilds(self):
        client, applied, repo = _make_client()

        resp = client.put("/api/config/ask", json=_VALID_BODY)

        assert resp.status_code == 200
        body = resp.json()
        assert body["enabled"] is True
        assert body["ollamaModel"] == "new-model:8b"
        # The custom provider's address is empty: not saved.
        assert all(
            source == "db" for name, source in body["sources"].items() if name != "customBaseUrl"
        )
        assert repo.rows["ollama_host"] == "http://new-host:11434"
        assert applied == [
            AskModelConfig(
                enabled=True,
                ollama_host="http://new-host:11434",
                ollama_model="new-model:8b",
            )
        ]

    def test_invalid_host_is_400(self):
        client, applied, _ = _make_client()

        resp = client.put("/api/config/ask", json={**_VALID_BODY, "ollamaHost": "nope"})

        assert resp.status_code == 400
        assert "http" in resp.json()["detail"]
        assert applied == []

    @pytest.mark.parametrize(
        "field", ["provider", "ollamaModel", "tetraHost", "tetraModel", "customBaseUrl"]
    )
    def test_missing_field_is_422(self, field):
        body = {k: v for k, v in _VALID_BODY.items() if k != field}
        client, _, _ = _make_client()

        resp = client.put("/api/config/ask", json=body)

        assert resp.status_code == 422

    def test_read_only_is_403(self):
        client, applied, repo = _make_client(read_only=True)

        resp = client.put("/api/config/ask", json=_VALID_BODY)

        assert resp.status_code == 403
        assert repo.rows == {}
        assert applied == []


class TestDeleteConfig:
    def test_reset_returns_env_sources_and_rebuilds(self):
        client, applied, repo = _make_client(rows={"enabled": "true", "ollama_model": "db:8b"})

        resp = client.delete("/api/config/ask")

        assert resp.status_code == 200
        body = resp.json()
        assert body["enabled"] is False
        assert body["ollamaModel"] == "env-model:7b"
        assert all(source == "env" for source in body["sources"].values())
        assert repo.rows == {}
        assert applied == [ENV]

    def test_read_only_is_403(self):
        client, _, repo = _make_client(rows={"enabled": "true"}, read_only=True)

        resp = client.delete("/api/config/ask")

        assert resp.status_code == 403
        assert repo.rows == {"enabled": "true"}


class TestProbe:
    def test_reachable_host_returns_models(self):
        client, _, _ = _make_client(
            probe_result=LLMHostProbeResult(reachable=True, models=["a:7b", "b:8b"])
        )

        resp = client.post("/api/config/ask/test", json={"host": "http://h:11434"})

        assert resp.status_code == 200
        assert resp.json() == {"reachable": True, "models": ["a:7b", "b:8b"], "error": None}

    def test_unreachable_host_is_200_not_500(self):
        client, _, _ = _make_client(
            probe_result=LLMHostProbeResult(reachable=False, error="connection refused")
        )

        resp = client.post("/api/config/ask/test", json={"host": "http://down:11434"})

        assert resp.status_code == 200
        assert resp.json() == {"reachable": False, "models": [], "error": "connection refused"}

    def test_malformed_url_is_400(self):
        client, _, _ = _make_client()

        resp = client.post("/api/config/ask/test", json={"host": "not-a-url"})

        assert resp.status_code == 400

    def test_read_only_is_403(self):
        client, _, _ = _make_client(read_only=True)

        resp = client.post("/api/config/ask/test", json={"host": "http://h:11434"})

        assert resp.status_code == 403
