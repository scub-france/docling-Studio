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
        self.calls: list[tuple[str, str]] = []

    async def probe(self, api_key: str, model_id: str) -> LLMHostProbeResult:
        self.calls.append((api_key, model_id))
        return self.result
