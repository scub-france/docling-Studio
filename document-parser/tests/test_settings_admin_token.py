"""Settings behind an admin token (#466).

With `ADMIN_TOKEN` set on the server, every write to the runtime settings
(Ask, MCP, the API keys saved there, and the buttons that make the server
call out) needs that token in `X-Admin-Token`. Reads still answer, read-only
and marked locked. Without a token, Settings is open, as before.
"""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.config import router
from bootstrap.factories import warn_if_settings_exposed
from domain.app_config import LLMHostProbeResult, ReasoningConfig, ReasoningDiagnostics
from domain.mcp_config import McpRuntimeConfig, McpServerStatus
from infra.settings import Settings
from main import app as main_app
from services.app_config_service import AppConfigService
from services.mcp_config_service import McpConfigService
from tests.app_config_fakes import FakeAppSettingsRepo, FakeKeyProbe, FakeSecretBox
from tests.app_state import state_override, wire_state

TOKEN = "test-admin-token-0123456789"
HEADER = {"X-Admin-Token": TOKEN}
KEY = "sk-test-openai-not-a-real-key"

REASONING_ENV = ReasoningConfig(
    enabled=True, ollama_host="http://env-host:11434", model_id="env-model:7b", max_iterations=5
)
REASONING_BODY = {
    "enabled": True,
    "ollamaHost": "http://env-host:11434",
    "modelId": "env-model:7b",
    "maxIterations": 5,
    "provider": "openai",
    "apiKeys": {"openai": KEY},
}
MCP_BODY = {"maxRounds": 3, "maxReadTokens": 1500, "studioBaseUrl": "", "enabled": False}


class _HostProbe:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def probe(self, host: str) -> LLMHostProbeResult:
        self.calls.append(host)
        return LLMHostProbeResult(reachable=True)


def _client(*, token: str | None, read_only: bool = False):
    reasoning_repo, mcp_repo = FakeAppSettingsRepo(), FakeAppSettingsRepo()
    host_probe, key_probe = _HostProbe(), FakeKeyProbe()

    async def status() -> McpServerStatus:
        return McpServerStatus(
            enabled=True,
            path="/mcp",
            allowed_hosts=(),
            apps_enabled=False,
            citation_card=False,
            tools=(),
            prompts=(),
        )

    reasoning = AppConfigService(
        repo=reasoning_repo,
        env_defaults=REASONING_ENV,
        provider_type="ollama",
        read_only=read_only,
        probe=host_probe,
        key_probes={"anthropic": key_probe, "openai": key_probe},
        secret_box=FakeSecretBox(),
        apply_config=lambda config: None,
        diagnostics_provider=lambda: ReasoningDiagnostics(
            deps_present=True, provenance="test", available=True
        ),
    )
    mcp = McpConfigService(
        repo=mcp_repo,
        env_defaults=McpRuntimeConfig(max_rounds=5, max_read_tokens=4000, studio_base_url=""),
        read_only=read_only,
        apply_config=lambda config: None,
        status_provider=status,
        mounted=True,
    )
    app = FastAPI()
    app.include_router(router)
    wire_state(app, app_config_service=reasoning, mcp_config_service=mcp, admin_token=token)
    return TestClient(app), reasoning_repo, mcp_repo, host_probe, key_probe


# Every route that changes Settings or makes the server call out.
WRITES = [
    ("put", "/api/config/reasoning", REASONING_BODY),
    ("delete", "/api/config/reasoning", None),
    ("post", "/api/config/reasoning/test", {"host": "http://attacker.example:11434"}),
    ("post", "/api/config/reasoning/test-key", {"provider": "openai", "model": "m", "apiKey": KEY}),
    ("put", "/api/config/mcp", MCP_BODY),
    ("delete", "/api/config/mcp", None),
]


def _send(client: TestClient, method: str, url: str, body, headers=None):
    kwargs = {"headers": headers or {}}
    if body is not None:
        kwargs["json"] = body
    return client.request(method.upper(), url, **kwargs)


class TestWithAToken:
    @pytest.mark.parametrize(("method", "url", "body"), WRITES)
    @pytest.mark.parametrize("headers", [{}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}])
    def test_a_write_without_the_token_is_refused_and_changes_nothing(
        self, method, url, body, headers
    ):
        client, reasoning_repo, mcp_repo, host_probe, key_probe = _client(token=TOKEN)

        response = _send(client, method, url, body, headers)

        assert response.status_code == 401
        assert "locked" in response.json()["detail"]
        assert TOKEN not in response.text
        assert (reasoning_repo.rows, mcp_repo.rows) == ({}, {})
        # Nothing was called out either.
        assert (host_probe.calls, key_probe.calls) == ([], [])

    @pytest.mark.parametrize(("method", "url", "body"), WRITES)
    def test_a_write_with_the_token_goes_through(self, method, url, body):
        client, *_ = _client(token=TOKEN)

        assert _send(client, method, url, body, HEADER).status_code == 200

    def test_the_key_is_saved_with_the_token(self):
        client, reasoning_repo, *_ = _client(token=TOKEN)

        client.put("/api/config/reasoning", json=REASONING_BODY, headers=HEADER)

        assert reasoning_repo.rows["provider"] == "openai"
        assert "openai_api_key_sealed" in reasoning_repo.rows

    @pytest.mark.parametrize("url", ["/api/config/reasoning", "/api/config/mcp"])
    def test_reads_answer_locked_and_read_only_without_the_token(self, url):
        client, *_ = _client(token=TOKEN)

        locked = client.get(url)
        unlocked = client.get(url, headers=HEADER)

        assert locked.status_code == unlocked.status_code == 200
        assert (locked.json()["locked"], locked.json()["readOnly"]) == (True, True)
        assert (unlocked.json()["locked"], unlocked.json()["readOnly"]) == (False, False)

    def test_unlock_says_whether_a_token_is_the_right_one(self):
        client, *_ = _client(token=TOKEN)

        assert client.post("/api/config/unlock", headers=HEADER).status_code == 204
        assert client.post("/api/config/unlock").status_code == 401
        assert client.post("/api/config/unlock", headers={"X-Admin-Token": "x"}).status_code == 401

    def test_a_read_only_deployment_stays_read_only_with_the_token(self):
        client, reasoning_repo, *_ = _client(token=TOKEN, read_only=True)

        response = client.put("/api/config/reasoning", json=REASONING_BODY, headers=HEADER)
        view = client.get("/api/config/reasoning", headers=HEADER).json()

        assert response.status_code == 403
        assert reasoning_repo.rows == {}
        assert (view["readOnly"], view["locked"]) == (True, False)


class TestWithoutAToken:
    @pytest.mark.parametrize(("method", "url", "body"), WRITES)
    def test_settings_stay_open(self, method, url, body):
        client, *_ = _client(token=None)

        assert _send(client, method, url, body).status_code == 200

    def test_nothing_is_locked_and_unlock_always_succeeds(self):
        client, *_ = _client(token=None)

        assert client.get("/api/config/reasoning").json()["locked"] is False
        assert client.get("/api/config/mcp").json()["locked"] is False
        assert client.post("/api/config/unlock").status_code == 204


class TestHealth:
    @pytest.mark.parametrize(("token", "protected"), [(TOKEN, True), (None, False)])
    def test_health_says_whether_settings_need_a_token(self, token, protected):
        with state_override(main_app, admin_token=token):
            body = TestClient(main_app).get("/api/health").json()

        assert body["settingsProtected"] is protected
        assert TOKEN not in str(body)


class TestTheSetting:
    def test_the_token_is_read_trimmed_and_kept_out_of_repr(self, monkeypatch):
        monkeypatch.setenv("ADMIN_TOKEN", f"  {TOKEN} ")

        loaded = Settings.from_env()

        assert loaded.admin_token == TOKEN
        assert TOKEN not in repr(loaded)

    def test_no_token_by_default(self, monkeypatch):
        monkeypatch.delenv("ADMIN_TOKEN", raising=False)

        assert Settings.from_env().admin_token == ""

    def test_the_state_keeps_it_out_of_repr(self):
        from api.state import AppState

        assert TOKEN not in repr(AppState(admin_token=TOKEN))


class TestStartWarning:
    @pytest.mark.parametrize(
        ("token", "hosts", "warned"),
        [
            ("", ["localhost", "127.0.0.1", "[::1]"], False),
            ("", ["localhost", "studio.lan"], True),
            ("", ["*"], True),
            (TOKEN, ["studio.lan", "*"], False),
        ],
    )
    def test_open_settings_reachable_by_others_are_said(self, caplog, token, hosts, warned):
        with caplog.at_level(logging.WARNING, logger="bootstrap.factories"):
            warn_if_settings_exposed(token, hosts)

        assert ("Set ADMIN_TOKEN" in caplog.text) is warned
        assert TOKEN not in caplog.text

    def test_a_read_only_deployment_is_not_warned_about(self, caplog):
        # The Space answers every name and cannot change its settings.
        with caplog.at_level(logging.WARNING, logger="bootstrap.factories"):
            warn_if_settings_exposed("", ["*"], read_only=True)

        assert caplog.text == ""
