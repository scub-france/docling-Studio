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
    validate_api_key,
    validate_host_url,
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


def _model_row(provider: str) -> str:
    """The row of the model chosen for a hosted provider (#464)."""
    return f"{provider}_model"


def _sealed_key_row(provider: str) -> str:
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
        # A provider whose model the request leaves out keeps the one in effect.
        current = (await self._resolve())[0]
        config = replace(config, hosted_models={**current.hosted_models, **config.hosted_models})
        errors = validate_reasoning_config(config)
        errors += [
            error for key in typed.values() if key and (error := validate_api_key(key)) is not None
        ]
        if errors:
            raise AppConfigValidationError("; ".join(errors))
        values = {
            _KEY_ENABLED: "true" if config.enabled else "false",
            _KEY_HOST: config.ollama_host.strip(),
            _KEY_MODEL: config.model_id.strip(),
            _KEY_MAX_ITERATIONS: str(config.max_iterations),
            _KEY_PROVIDER: config.provider,
            _KEY_TETRA_HOST: config.tetra_host.strip(),
        }
        if config.tetra_model.strip():
            values[_KEY_TETRA_MODEL] = config.tetra_model.strip()
        if config.custom_base_url.strip():
            values[_KEY_CUSTOM_BASE_URL] = config.custom_base_url.strip()
        saved = await self._repo.get_namespace(_NAMESPACE)
        for provider, key in typed.items():
            if model := config.hosted_model(provider).strip():
                values[_model_row(provider)] = model
            row = _sealed_key_row(provider)
            if key:
                values[row] = self._secret_box.seal(key)
            elif key is None and row in saved:
                values[row] = saved[row]
        # The whole set at once: a key that was asked to be forgotten has no
        # row in `values`, and loses the one it had.
        await self._repo.replace_namespace(_NAMESPACE, values)
        return await self._apply_and_view()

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
        if not model or len(model) > MODEL_ID_MAX_LEN:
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
            raise AppConfigValidationError(f"{provider}_model must not be empty")
        if api_key:
            key_error = validate_api_key(api_key)
            if key_error is not None:
                raise AppConfigValidationError(key_error)
        config = (await self._resolve())[0]
        url = None
        saved_key = config.hosted_key(provider)
        if provider == "custom":
            url = (base_url or config.custom_base_url).strip()
            url_error = validate_host_url(url, name="custom_base_url")
            if url_error is not None:
                raise AppConfigValidationError(url_error)
            # The saved key goes only to the saved address: an address typed
            # in the panel never receives it, so it cannot be read back there.
            if url != config.custom_base_url.strip():
                saved_key = None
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
        logger.info(
            "Reasoning config applied: enabled=%s provider=%s host=%s model=%s "
            "hosted=%s max_iterations=%d",
            config.enabled,
            config.provider,
            config.tetra_host if config.provider == "tetra" else config.ollama_host,
            config.tetra_model if config.provider == "tetra" else config.model_id,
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
        rows = await self._repo.get_namespace(_NAMESPACE)
        stored = NamespaceOverrides(_NAMESPACE, rows)
        env = self._env_defaults
        enabled, enabled_src = stored.pick(_KEY_ENABLED, env.enabled, parse_bool)
        host, host_src = stored.pick(_KEY_HOST, env.ollama_host, parse_text)
        model, model_src = stored.pick(_KEY_MODEL, env.model_id, parse_text)
        iters, iters_src = stored.pick(_KEY_MAX_ITERATIONS, env.max_iterations, _parse_iterations)
        provider, provider_src = stored.pick(_KEY_PROVIDER, env.provider, _parse_provider)
        base_url, base_url_src = stored.pick(_KEY_CUSTOM_BASE_URL, env.custom_base_url, parse_text)
        tetra_host, tetra_host_src = stored.pick(_KEY_TETRA_HOST, env.tetra_host, parse_text)
        tetra_model, tetra_model_src = stored.pick(_KEY_TETRA_MODEL, env.tetra_model, parse_text)
        sources: dict[str, ConfigSource] = {
            "enabled": enabled_src,
            "ollama_host": host_src,
            "model_id": model_src,
            "max_iterations": iters_src,
            "provider": provider_src,
            "custom_base_url": base_url_src,
            "tetra_host": tetra_host_src,
            "tetra_model": tetra_model_src,
        }
        models: dict[str, str] = {}
        keys: dict[str, str | None] = {}
        key_sources: dict[str, ConfigSource | None] = {}
        for name in HOSTED_PROVIDERS:
            row = _model_row(name)
            models[name], sources[row] = stored.pick(row, env.hosted_model(name), parse_text)
            key, key_sources[name] = self._resolve_api_key(name, rows.get(_sealed_key_row(name)))
            if key:
                keys[name] = key
        config = ReasoningConfig(
            enabled=enabled,
            ollama_host=host,
            model_id=model,
            max_iterations=iters,
            provider=provider,
            hosted_models=models,
            hosted_keys=keys,
            custom_base_url=base_url,
            tetra_host=tetra_host,
            tetra_model=tetra_model,
        )
        return config, sources, key_sources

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
