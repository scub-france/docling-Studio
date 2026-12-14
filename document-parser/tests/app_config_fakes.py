"""Fakes of the ports the config services take, and one way to build the
service of the runtime config over them (audit 05-5.1): every config test
starts from the same service, and changes only what it is about."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from domain.app_config import LLMHostProbeResult, ReasoningConfig, ReasoningDiagnostics
from services.app_config_service import AppConfigService

# The admin token of every test server that has one (#466).
TEST_ADMIN_TOKEN = "test-admin-token-0123456789"
ADMIN_HEADER = {"X-Admin-Token": TEST_ADMIN_TOKEN}

# The environment defaults of a config test: a local model, off.
TEST_ENV = ReasoningConfig(
    enabled=False,
    ollama_host="http://env-host:11434",
    model_id="env-model:7b",
    max_iterations=5,
)
TEST_DIAGNOSTICS = ReasoningDiagnostics(deps_present=True, provenance="test", available=True)


class FakeSecretBox:
    """Seals by wrapping: readable in a test, and never equal to the secret."""

    PREFIX = "sealed("

    def seal(self, plaintext: str) -> str:
        return f"{self.PREFIX}{plaintext[::-1]})"

    def open(self, sealed: str) -> str:
        if not (sealed.startswith(self.PREFIX) and sealed.endswith(")")):
            raise ValueError("not sealed by this box")
        return sealed[len(self.PREFIX) : -1][::-1]


class FakeKeyProbe:
    def __init__(self, result: LLMHostProbeResult | None = None) -> None:
        self.result = result or LLMHostProbeResult(reachable=True, models=["Claude Test"])
        self.calls: list[tuple[str | None, str]] = []
        self.base_urls: list[str | None] = []

    async def probe(
        self, api_key: str | None, model_id: str, *, base_url: str | None = None
    ) -> LLMHostProbeResult:
        self.calls.append((api_key, model_id))
        self.base_urls.append(base_url)
        return self.result


class FakeAppSettingsRepo:
    """The `AppSettingsRepository` of the config tests: one namespace in
    memory, and the namespace of every call, in order."""

    def __init__(self, rows: dict[str, str] | None = None) -> None:
        self.rows = dict(rows or {})
        self.namespaces: list[str] = []

    async def get_namespace(self, namespace: str) -> dict[str, str]:
        self.namespaces.append(namespace)
        return dict(self.rows)

    async def set_many(self, namespace: str, values: dict[str, str]) -> None:
        self.namespaces.append(namespace)
        self.rows.update(values)

    async def delete_namespace(self, namespace: str) -> int:
        self.namespaces.append(namespace)
        removed = len(self.rows)
        self.rows.clear()
        return removed

    async def replace_namespace(self, namespace: str, values: dict[str, str]) -> None:
        self.namespaces.append(namespace)
        self.rows = dict(values)


class FakeHostProbe:
    """The `LLMHostProbe`: answers `result` and records the hosts asked."""

    def __init__(self, result: LLMHostProbeResult | None = None) -> None:
        self.result = result or LLMHostProbeResult(reachable=True)
        self.calls: list[str] = []

    async def probe(self, host: str) -> LLMHostProbeResult:
        self.calls.append(host)
        return self.result


@dataclass
class ConfigServiceUnderTest:
    """The service, and what a test reads back: the rows it saved and the
    configs it applied."""

    service: AppConfigService
    repo: FakeAppSettingsRepo
    applied: list[ReasoningConfig] = field(default_factory=list)


def build_app_config_service(
    *, rows: dict[str, str] | None = None, **overrides: Any
) -> ConfigServiceUnderTest:
    """An `AppConfigService` over fakes, `rows` saved; any constructor
    argument can be overridden by name."""
    repo = FakeAppSettingsRepo(rows)
    applied: list[ReasoningConfig] = []
    arguments: dict[str, Any] = {
        "repo": repo,
        "env_defaults": TEST_ENV,
        "provider_type": "ollama",
        "read_only": False,
        "probe": FakeHostProbe(),
        "key_probes": {"anthropic": FakeKeyProbe(), "openai": FakeKeyProbe()},
        "secret_box": FakeSecretBox(),
        "apply_config": applied.append,
        "diagnostics_provider": lambda: TEST_DIAGNOSTICS,
        **overrides,
    }
    return ConfigServiceUnderTest(AppConfigService(**arguments), arguments["repo"], applied)
