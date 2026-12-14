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
from typing import Literal, get_args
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

# Who writes the answers (#464, #468, #470): a local model, served by Ollama
# or by Tetra (`llvq`, which speaks Ollama's API), or a hosted one. Claude
# goes through Anthropic's API; every other hosted provider speaks OpenAI's
# Chat Completions protocol, "custom" at a URL the admin types. With a
# hosted one, what Ask reads leaves the machine.
AskProvider = Literal[
    "ollama",
    "tetra",
    "anthropic",
    "openai",
    "mistral",
    "gemini",
    "openrouter",
    "groq",
    "deepseek",
    "custom",
]
ASK_PROVIDERS: tuple[AskProvider, ...] = get_args(AskProvider)
# The runtimes on a machine of one's own, each at its address with its model;
# both speak Ollama's API, so one adapter serves them.
LOCAL_PROVIDERS: tuple[AskProvider, ...] = ("ollama", "tetra")
# The providers called over the network, each with its model and its key.
HOSTED_PROVIDERS: tuple[AskProvider, ...] = tuple(
    provider for provider in ASK_PROVIDERS if provider not in LOCAL_PROVIDERS
)
# Tetra listens one port above Ollama, so both can run on one machine; its
# library pulls Qwen3 4B as `qwen3:4b`, 1.42 GB.
DEFAULT_TETRA_HOST = "http://localhost:11435"
DEFAULT_TETRA_MODEL = "qwen3:4b"
# The one whose key may be absent: a server of one's own may need none.
KEY_OPTIONAL_PROVIDERS: frozenset[str] = frozenset({"custom"})
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
DEFAULT_OPENAI_MODEL = "gpt-5-mini"
# The model a provider starts with, until Settings says otherwise. Ids move:
# each is a stable alias where the provider has one. "custom" has none to
# offer: its admin names the model.
DEFAULT_HOSTED_MODELS: dict[str, str] = {
    "anthropic": DEFAULT_ANTHROPIC_MODEL,
    "openai": DEFAULT_OPENAI_MODEL,
    "mistral": "mistral-medium-latest",
    "gemini": "gemini-flash-latest",
    "openrouter": "openrouter/auto",
    "groq": "openai/gpt-oss-120b",
    "deepseek": "deepseek-chat",
    "custom": "",
}


# The environment variable that brings a provider's key, as each provider
# names it. "custom" has none: its key, if any, is saved in Settings.
API_KEY_VARIABLES: dict[str, str] = {
    provider: f"{provider.upper()}_API_KEY" for provider in HOSTED_PROVIDERS if provider != "custom"
}


def name_model_setting(provider: str) -> str:
    """The name of the setting that holds a hosted provider's model: its
    saved row, its field in the API and its validation messages."""
    return f"{provider}_model"


def _copy_default_models() -> dict[str, str]:
    return dict(DEFAULT_HOSTED_MODELS)


@dataclass(frozen=True)
class LocalRuntime:
    """Where a local runtime listens, and the model it runs."""

    host: str
    model: str


@dataclass(frozen=True)
class ReasoningConfig:
    """Whether a model writes Ask's answers, and which: the provider, then
    the host and the model of a local one, or the model and the key of a
    hosted one.

    `hosted_keys` holds, by provider, the key in effect (saved in Settings,
    else the server's environment). They are secrets: kept out of `repr`,
    never sent back by the API, never logged.
    """

    enabled: bool
    ollama_host: str
    model_id: str
    max_iterations: int
    provider: AskProvider = "ollama"
    hosted_models: dict[str, str] = field(default_factory=_copy_default_models)
    hosted_keys: dict[str, str | None] = field(default_factory=dict, repr=False)
    # The address of the "custom" provider's OpenAI-compatible API.
    custom_base_url: str = ""
    # Tetra's address and model (#470); Ollama's are `ollama_host` and
    # `model_id`, named before there was a second local runtime.
    tetra_host: str = DEFAULT_TETRA_HOST
    tetra_model: str = DEFAULT_TETRA_MODEL

    def hosted_model(self, provider: str) -> str:
        """The model set for a hosted provider."""
        return self.hosted_models.get(provider, DEFAULT_HOSTED_MODELS.get(provider, ""))

    def hosted_key(self, provider: str) -> str | None:
        """The key in effect for a hosted provider."""
        return self.hosted_keys.get(provider)

    def local_runtime(self, provider: str) -> LocalRuntime | None:
        """The address and the model of a local runtime, None for a hosted
        provider. Ollama's fields keep the names they had before Tetra."""
        runtimes = {
            "ollama": LocalRuntime(self.ollama_host, self.model_id),
            "tetra": LocalRuntime(self.tetra_host, self.tetra_model),
        }
        return runtimes.get(provider)


@dataclass(frozen=True)
class PullProgress:
    """One step of a model download by a local runtime (#470), as the
    runtime reports it: what it is doing, and how many bytes of how many when
    it knows. `error` set means the download stopped there."""

    status: str
    total: int | None = None
    completed: int | None = None
    error: str | None = None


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


def validate_host_url(host: str, *, name: str = "ollama_host") -> str | None:
    """Return an error message when `host` is not a well-formed http(s) URL."""
    if not host.strip():
        return f"{name} must not be empty"
    if len(host) > HOST_MAX_LEN:
        return f"{name} must be <= {HOST_MAX_LEN} characters"
    parsed = urlparse(host)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return f"{name} must be an http(s) URL (got '{host}')"
    try:
        # Raises on a port that is not a number in range; the value is saved stripped.
        _ = urlparse(host.strip()).port
    except ValueError:
        return f"{name} has an invalid port (got '{host}')"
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


def validate_model_id(model: str, *, name: str) -> str | None:
    """Return an error message when `model` names no model: empty or too
    long. `name` is the setting's, as the message says it."""
    if not model.strip():
        return f"{name} must not be empty"
    return check_model_length(model, name=name)


def check_model_length(model: str, *, name: str) -> str | None:
    """Return an error message when `model` is too long; an empty one passes,
    for a provider not in use."""
    if len(model) > MODEL_ID_MAX_LEN:
        return f"{name} must be <= {MODEL_ID_MAX_LEN} characters"
    return None


def validate_reasoning_config(config: ReasoningConfig) -> list[str]:
    """Validate a write-path config. Returns human-readable errors (empty = valid)."""
    errors = [
        *_check_provider(config),
        *_check_hosted_models(config),
        *_check_hosts(config),
        *_check_local_models(config),
    ]
    if not (MAX_ITERATIONS_MIN <= config.max_iterations <= MAX_ITERATIONS_MAX):
        errors.append(
            f"max_iterations must be between {MAX_ITERATIONS_MIN} and "
            f"{MAX_ITERATIONS_MAX} (got {config.max_iterations})"
        )
    return errors


def _check_provider(config: ReasoningConfig) -> list[str]:
    if config.provider in ASK_PROVIDERS:
        return []
    return [f"provider must be one of {ASK_PROVIDERS} (got '{config.provider}')"]


def _check_model(config: ReasoningConfig, provider: str, model: str, name: str) -> str | None:
    """Only the provider in use needs a model: "custom" has no default."""
    if provider == config.provider:
        return validate_model_id(model, name=name)
    return check_model_length(model, name=name)


def _check_hosted_models(config: ReasoningConfig) -> list[str]:
    errors = [
        _check_model(config, provider, config.hosted_model(provider), name_model_setting(provider))
        for provider in HOSTED_PROVIDERS
    ]
    return [error for error in errors if error is not None]


def _check_local_models(config: ReasoningConfig) -> list[str]:
    """Tetra's model when it is in use; Ollama's always, as before there was
    any other provider."""
    errors = [
        _check_model(config, "tetra", config.tetra_model, "tetra_model"),
        validate_model_id(config.model_id, name="model_id"),
    ]
    return [error for error in errors if error is not None]


def _check_hosts(config: ReasoningConfig) -> list[str]:
    errors: list[str | None] = []
    if config.custom_base_url.strip() or config.provider == "custom":
        errors.append(validate_host_url(config.custom_base_url, name="custom_base_url"))
    errors.append(validate_host_url(config.ollama_host))
    errors.append(validate_host_url(config.tetra_host, name="tetra_host"))
    return [error for error in errors if error is not None]
