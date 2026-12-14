"""Runtime application config service (#317) — env bootstrap, SQLite override.

Owns the precedence rule for the runtime config of the model that writes Ask's
answers, still stored under the name it had as "reasoning": persisted
`app_settings` rows (namespace `reasoning`) override the env-derived bootstrap
defaults. Reads are tolerant — an unparseable row falls back to env and keeps
`source: env` — writes are strict (`domain.app_config.validate_reasoning_config`).

The service must not import `infra/` (architecture test). Everything
infra-flavored is constructor-injected by the bootstrap: the env defaults as a
domain VO, the Ollama probe behind the `LLMHostProbe` port, the hot rebuild of
Ask and of the chat model that writes its answers (#462) as the `apply_config`
callback, and the diagnostics snapshot as a callable — same binding pattern as
`StoreBackendResolver.graph_writer_factory` (#audit-01).
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING

from domain.app_config import (
    ASK_PROVIDERS,
    HOSTED_PROVIDERS,
    KEY_OPTIONAL_PROVIDERS,
    LOCAL_PROVIDERS,
    MAX_ITERATIONS_MAX,
    MAX_ITERATIONS_MIN,
    MODEL_ID_MAX_LEN,
    LLMHostProbeResult,
    ReasoningConfig,
    ReasoningConfigView,
    name_model_setting,
    validate_api_key,
    validate_host_url,
    validate_model_id,
    validate_reasoning_config,
)
from services.config_overrides import (
    AppConfigError,
    AppConfigReadOnlyError,
    AppConfigValidationError,
    NamespaceOverrides,
    parse_bool,
    parse_int_between,
    parse_text,
    require_writable,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Mapping

    from domain.app_config import AskProvider, ConfigSource, PullProgress, ReasoningDiagnostics
    from domain.ports import (
        AppSettingsRepository,
        LLMHostProbe,
        LLMKeyProbe,
        ModelPuller,
        SecretBox,
    )

logger = logging.getLogger(__name__)

_NAMESPACE = "reasoning"
_KEY_ENABLED = "enabled"
_KEY_HOST = "ollama_host"
_KEY_MODEL = "model_id"
_KEY_MAX_ITERATIONS = "max_iterations"
_KEY_PROVIDER = "provider"
_KEY_CUSTOM_BASE_URL = "custom_base_url"
_KEY_TETRA_HOST = "tetra_host"
_KEY_TETRA_MODEL = "tetra_model"


def _name_sealed_key_row(provider: str) -> str:
    """The row of the API key saved from Settings for a hosted provider,
    sealed: never the key itself."""
    return f"{provider}_api_key_sealed"


_parse_iterations = parse_int_between(MAX_ITERATIONS_MIN, MAX_ITERATIONS_MAX)


def _parse_provider(raw: str) -> AskProvider | None:
    return raw if raw in ASK_PROVIDERS else None  # type: ignore[return-value]


# Re-exported: the API layer and the tests import the errors from here.
__all__ = [
    "AppConfigError",
    "AppConfigReadOnlyError",
    "AppConfigService",
    "AppConfigValidationError",
]


class AppConfigService:
    """Resolve, persist and hot-apply the reasoning runtime config."""

    def __init__(
        self,
        *,
        repo: AppSettingsRepository,
        env_defaults: ReasoningConfig,
        provider_type: str,
        read_only: bool,
        probe: LLMHostProbe,
        key_probes: Mapping[str, LLMKeyProbe],
        secret_box: SecretBox,
        apply_config: Callable[[ReasoningConfig], None],
        diagnostics_provider: Callable[[], ReasoningDiagnostics],
        puller: ModelPuller | None = None,
    ) -> None:
        self._repo = repo
        self._env_defaults = env_defaults
        self._provider_type = provider_type
        self._read_only = read_only
        self._probe = probe
        self._key_probes = key_probes
        self._secret_box = secret_box
        self._apply_config = apply_config
        self._diagnostics_provider = diagnostics_provider
        # None: this deployment downloads no model (`pull_model` refuses).
        self._puller = puller

    async def get_reasoning(self) -> ReasoningConfigView:
        """Effective config (db over env) + per-field sources + diagnostics."""
        config, sources, key_sources = await self._resolve()
        return self._build_view(config, sources, key_sources)

    async def update_reasoning(
        self, config: ReasoningConfig, api_keys: Mapping[str, str | None] | None = None
    ) -> ReasoningConfigView:
        """Validate, persist the full override set, rebuild the runner in place.

        `api_keys` holds, by hosted provider, the key as typed in Settings:
        absent or None leaves the saved one as it is, an empty string forgets
        it (the environment's, if any, is in effect again), anything else
        replaces it. Keys are stored sealed; the `*_api_key` of `config` are
        not read.

        Raises:
            AppConfigReadOnlyError: writes refused on this deployment (403).
            AppConfigValidationError: invalid values (400).
        """
        self._require_writable()
        typed = {name: (api_keys or {}).get(name) for name in HOSTED_PROVIDERS}
        config = await self._complete(config)
        _validate_update(config, typed)
        saved = await self._repo.get_namespace(_NAMESPACE)
        values = {**_to_rows(config), **self._to_key_rows(typed, saved)}
        # The whole set at once: a key that was asked to be forgotten has no
        # row in `values`, and loses the one it had.
        await self._repo.replace_namespace(_NAMESPACE, values)
        return await self._apply_and_view()

    async def _complete(self, config: ReasoningConfig) -> ReasoningConfig:
        """A provider whose model the request leaves out keeps the one in effect."""
        current = (await self._resolve())[0]
        return replace(config, hosted_models={**current.hosted_models, **config.hosted_models})

    def _to_key_rows(
        self, typed: Mapping[str, str | None], saved: Mapping[str, str]
    ) -> dict[str, str]:
        """The rows of the API keys: a key typed is sealed, a key left out
        keeps its row, a key emptied has none."""
        rows: dict[str, str] = {}
        for provider, key in typed.items():
            row = _name_sealed_key_row(provider)
            if key:
                rows[row] = self._secret_box.seal(key)
            elif key is None and row in saved:
                rows[row] = saved[row]
        return rows

    async def reset_reasoning(self) -> ReasoningConfigView:
        """Drop every override — env defaults become effective again."""
        self._require_writable()
        removed = await self._repo.delete_namespace(_NAMESPACE)
        logger.info("Reasoning config reset to environment (%d override(s) dropped)", removed)
        return await self._apply_and_view()

    async def test_connection(self, host: str) -> LLMHostProbeResult:
        """Probe `host` for reachability + installed models.

        Refused on read-only deployments (the probe is a server-side request to
        a user-supplied URL — SSRF surface on a public Space). A malformed URL
        raises 400; an unreachable host is a normal result, never an error.
        """
        self._require_writable()
        error = validate_host_url(host)
        if error is not None:
            raise AppConfigValidationError(error)
        return await self._probe.probe(host)

    def pull_model(self, provider: str, host: str, model: str) -> AsyncIterator[PullProgress]:
        """Download `model` into the local runtime at `host` (#470), as a
        stream of progress steps.

        Checked before the first step: refused on read-only deployments (the
        download is a server-side request, and fills the server's disk), for
        a provider that is not a local runtime, a malformed address or an
        empty model. What happens next, the runtime refusing the model
        included, is told by the steps.
        """
        self._require_writable()
        if self._puller is None:
            raise AppConfigValidationError("This server downloads no model.")
        if provider not in LOCAL_PROVIDERS:
            raise AppConfigValidationError(f"provider must be one of {LOCAL_PROVIDERS}")
        host_error = validate_host_url(host, name=f"{provider}_host")
        if host_error is not None:
            raise AppConfigValidationError(host_error)
        model = model.strip()
        if validate_model_id(model, name="model") is not None:
            raise AppConfigValidationError(f"model must be 1 to {MODEL_ID_MAX_LEN} characters long")
        logger.info("Downloading %s into %s at %s", model, provider, host)
        return self._puller.pull(host.strip(), model)

    async def test_key(
        self,
        provider: str,
        model_id: str,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> LLMHostProbeResult:
        """Check a key and a model with a hosted provider (#464): the key
        typed in the panel, or, without one, the key in effect. The "custom"
        provider (#468) is checked at the URL typed, else the one saved, and
        may have no key.

        Refused on read-only deployments, like `test_connection`: the check is
        a server-side request. A missing or refused key is a normal result,
        never an error.
        """
        self._require_writable()
        probe = self._key_probes.get(provider)
        if probe is None:
            raise AppConfigValidationError(f"provider must be one of {HOSTED_PROVIDERS}")
        if not model_id.strip():
            raise AppConfigValidationError(f"{name_model_setting(provider)} must not be empty")
        if api_key:
            key_error = validate_api_key(api_key)
            if key_error is not None:
                raise AppConfigValidationError(key_error)
        config = (await self._resolve())[0]
        url, saved_key = _choose_key_target(config, provider, base_url)
        key = api_key or saved_key
        if not key and provider not in KEY_OPTIONAL_PROVIDERS:
            return LLMHostProbeResult(reachable=False, error="No API key to check: enter one.")
        return await probe.probe(key, model_id.strip(), base_url=url)

    async def apply_effective(self) -> None:
        """Resolve and apply the effective config — called once at boot so
        persisted overrides take effect over the module-scope env build."""
        config, _, _ = await self._resolve()
        self._apply_config(config)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _require_writable(self) -> None:
        require_writable(self._read_only)

    async def _apply_and_view(self) -> ReasoningConfigView:
        config, sources, key_sources = await self._resolve()
        self._apply_config(config)
        # A hosted provider logs Ollama's address and model, as it always has.
        runtime = config.local_runtime(config.provider) or config.local_runtime("ollama")
        logger.info(
            "Reasoning config applied: enabled=%s provider=%s host=%s model=%s "
            "hosted=%s max_iterations=%d",
            config.enabled,
            config.provider,
            runtime.host,
            runtime.model,
            # The hosted provider in use: its model and where its key comes
            # from, never the key.
            (
                (config.hosted_model(config.provider), key_sources[config.provider] or "no key")
                if config.provider in HOSTED_PROVIDERS
                else None
            ),
            config.max_iterations,
        )
        return self._build_view(config, sources, key_sources)

    async def _resolve(
        self,
    ) -> tuple[ReasoningConfig, dict[str, ConfigSource], dict[str, ConfigSource | None]]:
        """The config in effect: each saved row over its env default, with
        where each value came from, and where each hosted key came from."""
        rows = await self._repo.get_namespace(_NAMESPACE)
        stored = NamespaceOverrides(_NAMESPACE, rows)
        env = self._env_defaults
        # One `pick` per field: the value, and the source the panel shows.
        picked = {
            "enabled": stored.pick(_KEY_ENABLED, env.enabled, parse_bool),
            "ollama_host": stored.pick(_KEY_HOST, env.ollama_host, parse_text),
            "model_id": stored.pick(_KEY_MODEL, env.model_id, parse_text),
            "max_iterations": stored.pick(
                _KEY_MAX_ITERATIONS, env.max_iterations, _parse_iterations
            ),
            "provider": stored.pick(_KEY_PROVIDER, env.provider, _parse_provider),
            "custom_base_url": stored.pick(_KEY_CUSTOM_BASE_URL, env.custom_base_url, parse_text),
            "tetra_host": stored.pick(_KEY_TETRA_HOST, env.tetra_host, parse_text),
            "tetra_model": stored.pick(_KEY_TETRA_MODEL, env.tetra_model, parse_text),
        }
        sources: dict[str, ConfigSource] = {name: source for name, (_, source) in picked.items()}
        models: dict[str, str] = {}
        for name in HOSTED_PROVIDERS:
            row = name_model_setting(name)
            models[name], sources[row] = stored.pick(row, env.hosted_model(name), parse_text)
        keys, key_sources = self._resolve_api_keys(rows)
        config = ReasoningConfig(
            **{name: value for name, (value, _) in picked.items()},
            hosted_models=models,
            hosted_keys=keys,
        )
        return config, sources, key_sources

    def _resolve_api_keys(
        self, rows: Mapping[str, str]
    ) -> tuple[dict[str, str | None], dict[str, ConfigSource | None]]:
        """The key in effect of each hosted provider that has one, and where
        every provider's comes from."""
        keys: dict[str, str | None] = {}
        key_sources: dict[str, ConfigSource | None] = {}
        for name in HOSTED_PROVIDERS:
            key, key_sources[name] = self._resolve_api_key(
                name, rows.get(_name_sealed_key_row(name))
            )
            if key:
                keys[name] = key
        return keys, key_sources

    def _resolve_api_key(
        self, provider: str, sealed: str | None
    ) -> tuple[str | None, ConfigSource | None]:
        """The key in effect for a hosted provider and where it comes from:
        the one saved from Settings, else the environment's. A saved key that
        cannot be opened (the sealing key changed) is ignored, and said in
        the log without its value."""
        if sealed is not None:
            try:
                return self._secret_box.open(sealed), "db"
            except Exception:
                logger.warning(
                    "The %s key saved in Settings cannot be read (the key that sealed "
                    "it changed): enter it again.",
                    provider,
                )
        env_key = self._env_defaults.hosted_key(provider)
        return (env_key, "env") if env_key else (None, None)

    def _build_view(
        self,
        config: ReasoningConfig,
        sources: dict[str, ConfigSource],
        key_sources: dict[str, ConfigSource | None],
    ) -> ReasoningConfigView:
        return ReasoningConfigView(
            config=config,
            sources=sources,
            key_sources=key_sources,
            provider_type=self._provider_type,
            read_only=self._read_only,
            diagnostics=self._diagnostics_provider(),
        )


def _validate_update(config: ReasoningConfig, typed: Mapping[str, str | None]) -> None:
    """Refuse a config or a typed key that cannot be saved, every reason at once."""
    errors = validate_reasoning_config(config)
    errors += [
        error for key in typed.values() if key and (error := validate_api_key(key)) is not None
    ]
    if errors:
        raise AppConfigValidationError("; ".join(errors))


def _to_rows(config: ReasoningConfig) -> dict[str, str]:
    """The rows a config is saved as, its keys apart: the reverse of `_resolve`.
    An optional value left empty has no row, and falls back to its env default."""
    rows = {
        _KEY_ENABLED: "true" if config.enabled else "false",
        _KEY_HOST: config.ollama_host.strip(),
        _KEY_MODEL: config.model_id.strip(),
        _KEY_MAX_ITERATIONS: str(config.max_iterations),
        _KEY_PROVIDER: config.provider,
        _KEY_TETRA_HOST: config.tetra_host.strip(),
    }
    if config.tetra_model.strip():
        rows[_KEY_TETRA_MODEL] = config.tetra_model.strip()
    if config.custom_base_url.strip():
        rows[_KEY_CUSTOM_BASE_URL] = config.custom_base_url.strip()
    for provider in HOSTED_PROVIDERS:
        if model := config.hosted_model(provider).strip():
            rows[name_model_setting(provider)] = model
    return rows


def _choose_key_target(
    config: ReasoningConfig, provider: str, base_url: str | None
) -> tuple[str | None, str | None]:
    """Where a key check goes and the saved key it may use. The "custom"
    provider is checked at the URL typed, else the one saved.

    Raises:
        AppConfigValidationError: the "custom" URL is not one.
    """
    saved_key = config.hosted_key(provider)
    if provider != "custom":
        return None, saved_key
    url = (base_url or config.custom_base_url).strip()
    url_error = validate_host_url(url, name="custom_base_url")
    if url_error is not None:
        raise AppConfigValidationError(url_error)
    # The saved key goes only to the saved address: an address typed in the
    # panel never receives it, so it cannot be read back there.
    if url != config.custom_base_url.strip():
        saved_key = None
    return url, saved_key
