"""Runtime application configuration — domain model (#317).

Value objects and validation for the runtime-configurable knobs of the model
that writes Ask's answers (#462). They keep the name they had when Ask ran an
agent, "reasoning": the saved settings and the routes are unchanged.
The precedence rule (SQLite overrides over env bootstrap defaults) lives in
`services/app_config_service.py`; this module only defines the shapes and the
write-path validation. Reads are tolerant by design — a corrupt persisted value
falls back to the env default — so validation is a pure function called on
writes, never a `__post_init__` constraint.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlparse

ConfigSource = Literal["env", "db"]

# Bounds for `max_iterations` — the settings bootstrap and the API write path
# both validate against these (infra/api import them, never the reverse). The
# value is kept for the settings saved under it; Ask no longer reads it (its
# rounds are bounded by the MCP `max_rounds`).
MAX_ITERATIONS_MIN = 1
MAX_ITERATIONS_MAX = 20

# Defensive caps on free-text fields — they end up in logs and config rows.
HOST_MAX_LEN = 500
MODEL_ID_MAX_LEN = 200
API_KEY_MAX_LEN = 500

# Who writes the answers (#464): a local model served by Ollama, or a hosted
# one, Claude through Anthropic's API or a model of OpenAI's. With a hosted
# one, what Ask reads leaves the machine.
AskProvider = Literal["ollama", "anthropic", "openai"]
ASK_PROVIDERS: tuple[AskProvider, ...] = ("ollama", "anthropic", "openai")
# The providers called with an API key.
HOSTED_PROVIDERS: tuple[AskProvider, ...] = ("anthropic", "openai")
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
DEFAULT_OPENAI_MODEL = "gpt-5-mini"


@dataclass(frozen=True)
class ReasoningConfig:
    """Whether a model writes Ask's answers, and which: the provider, then
    the host and the model of a local one, or the model and the key of a
    hosted one.

    An `*_api_key` is the key in effect (saved in Settings, else the server's
    environment). It is a secret: kept out of `repr`, never sent back by the
    API, never logged.
    """

    enabled: bool
    ollama_host: str
    model_id: str
    max_iterations: int
    provider: AskProvider = "ollama"
    anthropic_model: str = DEFAULT_ANTHROPIC_MODEL
    anthropic_api_key: str | None = field(default=None, repr=False)
    openai_model: str = DEFAULT_OPENAI_MODEL
    openai_api_key: str | None = field(default=None, repr=False)

    def hosted_model(self, provider: str) -> str:
        """The model set for a hosted provider."""
        return getattr(self, f"{provider}_model")

    def hosted_key(self, provider: str) -> str | None:
        """The key in effect for a hosted provider."""
        return getattr(self, f"{provider}_api_key")


@dataclass(frozen=True)
class ReasoningDiagnostics:
    """Read-only diagnostics of Ask surfaced by the admin panel.

    `provenance` says what ranks the sections. `deps_present` is kept for the
    panel and always true: nothing optional is left to install. `available`:
    a model is wired to write the answers.
    """

    deps_present: bool
    provenance: str
    available: bool


@dataclass(frozen=True)
class ReasoningConfigView:
    """Effective config + provenance, as consumed by the API layer.

    `sources` is keyed by `ReasoningConfig` field name and says where each
    effective value came from (`env` bootstrap default or `db` override).
    """

    config: ReasoningConfig
    sources: dict[str, ConfigSource]
    # Where the key in effect of each hosted provider comes from, None when
    # it has none. The keys themselves are not part of the view.
    key_sources: dict[str, ConfigSource | None]
    provider_type: str
    read_only: bool
    diagnostics: ReasoningDiagnostics


@dataclass(frozen=True)
class LLMHostProbeResult:
    """Outcome of probing an LLM host for reachability + installed models."""

    reachable: bool
    models: list[str] = field(default_factory=list)
    error: str | None = None


def validate_host_url(host: str) -> str | None:
    """Return an error message when `host` is not a well-formed http(s) URL."""
    if not host.strip():
        return "ollama_host must not be empty"
    if len(host) > HOST_MAX_LEN:
        return f"ollama_host must be <= {HOST_MAX_LEN} characters"
    parsed = urlparse(host)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return f"ollama_host must be an http(s) URL (got '{host}')"
    return None


def validate_api_key(api_key: str) -> str | None:
    """Return an error message when `api_key` cannot be a key: empty, too
    long, or holding a space or a line break (a bad paste)."""
    if not api_key:
        return "The API key must not be empty"
    if len(api_key) > API_KEY_MAX_LEN:
        return f"The API key must be <= {API_KEY_MAX_LEN} characters"
    if any(char.isspace() for char in api_key):
        return "The API key must not contain spaces or line breaks"
    return None


def validate_reasoning_config(config: ReasoningConfig) -> list[str]:
    """Validate a write-path config. Returns human-readable errors (empty = valid)."""
    errors: list[str] = []
    if config.provider not in ASK_PROVIDERS:
        errors.append(f"provider must be one of {ASK_PROVIDERS} (got '{config.provider}')")
    for provider in HOSTED_PROVIDERS:
        model = config.hosted_model(provider)
        if not model.strip():
            errors.append(f"{provider}_model must not be empty")
        elif len(model) > MODEL_ID_MAX_LEN:
            errors.append(f"{provider}_model must be <= {MODEL_ID_MAX_LEN} characters")
    host_error = validate_host_url(config.ollama_host)
    if host_error is not None:
        errors.append(host_error)
    if not config.model_id.strip():
        errors.append("model_id must not be empty")
    elif len(config.model_id) > MODEL_ID_MAX_LEN:
        errors.append(f"model_id must be <= {MODEL_ID_MAX_LEN} characters")
    if not (MAX_ITERATIONS_MIN <= config.max_iterations <= MAX_ITERATIONS_MAX):
        errors.append(
            f"max_iterations must be between {MAX_ITERATIONS_MIN} and "
            f"{MAX_ITERATIONS_MAX} (got {config.max_iterations})"
        )
    return errors
