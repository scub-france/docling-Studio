"""Fakes for the two ports the config service takes for the Anthropic key (#464)."""

from __future__ import annotations

from domain.app_config import LLMHostProbeResult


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
    """The `AppSettingsRepository` of the config tests: one namespace in memory."""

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
