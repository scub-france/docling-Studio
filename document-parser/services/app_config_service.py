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
from typing import TYPE_CHECKING

from domain.app_config import (
    ASK_PROVIDERS,
    MAX_ITERATIONS_MAX,
    MAX_ITERATIONS_MIN,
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
    from collections.abc import Callable

    from domain.app_config import AskProvider, ConfigSource, ReasoningDiagnostics
    from domain.ports import AppSettingsRepository, LLMHostProbe, LLMKeyProbe, SecretBox

logger = logging.getLogger(__name__)

_NAMESPACE = "reasoning"
_KEY_ENABLED = "enabled"
_KEY_HOST = "ollama_host"
_KEY_MODEL = "model_id"
_KEY_MAX_ITERATIONS = "max_iterations"
_KEY_PROVIDER = "provider"
_KEY_ANTHROPIC_MODEL = "anthropic_model"
# The Anthropic key saved from Settings (#464), sealed: never the key itself.
_KEY_ANTHROPIC_KEY = "anthropic_api_key_sealed"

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
        key_probe: LLMKeyProbe,
        secret_box: SecretBox,
        apply_config: Callable[[ReasoningConfig], None],
        diagnostics_provider: Callable[[], ReasoningDiagnostics],
    ) -> None:
        self._repo = repo
        self._env_defaults = env_defaults
        self._provider_type = provider_type
        self._read_only = read_only
        self._probe = probe
        self._key_probe = key_probe
        self._secret_box = secret_box
        self._apply_config = apply_config
        self._diagnostics_provider = diagnostics_provider

    async def get_reasoning(self) -> ReasoningConfigView:
        """Effective config (db over env) + per-field sources + diagnostics."""
        config, sources, key_source = await self._resolve()
        return self._build_view(config, sources, key_source)

    async def update_reasoning(
        self, config: ReasoningConfig, api_key: str | None = None
    ) -> ReasoningConfigView:
        """Validate, persist the full override set, rebuild the runner in place.

        `api_key` is the Anthropic key as typed in Settings: None leaves the
        saved one as it is, an empty string forgets it (the environment's, if
        any, is in effect again), anything else replaces it. It is stored
        sealed; `config.anthropic_api_key` is not read.

        Raises:
            AppConfigReadOnlyError: writes refused on this deployment (403).
            AppConfigValidationError: invalid values (400).
        """
        self._require_writable()
        errors = validate_reasoning_config(config)
        if api_key:
            key_error = validate_api_key(api_key)
            if key_error is not None:
                errors.append(key_error)
        if errors:
            raise AppConfigValidationError("; ".join(errors))
        values = {
            _KEY_ENABLED: "true" if config.enabled else "false",
            _KEY_HOST: config.ollama_host.strip(),
            _KEY_MODEL: config.model_id.strip(),
            _KEY_MAX_ITERATIONS: str(config.max_iterations),
            _KEY_PROVIDER: config.provider,
            _KEY_ANTHROPIC_MODEL: config.anthropic_model.strip(),
        }
        if api_key:
            values[_KEY_ANTHROPIC_KEY] = self._secret_box.seal(api_key)
        elif api_key is None:
            kept = (await self._repo.get_namespace(_NAMESPACE)).get(_KEY_ANTHROPIC_KEY)
            if kept is not None:
                values[_KEY_ANTHROPIC_KEY] = kept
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

    async def test_anthropic(self, model_id: str, api_key: str | None = None) -> LLMHostProbeResult:
        """Check a key and a model with Anthropic (#464): the key typed in
        the panel, or, without one, the key in effect.

        Refused on read-only deployments, like `test_connection`. A missing
        or refused key is a normal result, never an error.
        """
        self._require_writable()
        if not model_id.strip():
            raise AppConfigValidationError("anthropic_model must not be empty")
        if api_key:
            key_error = validate_api_key(api_key)
            if key_error is not None:
                raise AppConfigValidationError(key_error)
        key = api_key or (await self._resolve())[0].anthropic_api_key
        if not key:
            return LLMHostProbeResult(reachable=False, error="No API key to check: enter one.")
        return await self._key_probe.probe(key, model_id.strip())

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
        config, sources, key_source = await self._resolve()
        self._apply_config(config)
        logger.info(
            "Reasoning config applied: enabled=%s provider=%s host=%s model=%s "
            "anthropic_model=%s anthropic_key=%s max_iterations=%d",
            config.enabled,
            config.provider,
            config.ollama_host,
            config.model_id,
            config.anthropic_model,
            key_source or "none",
            config.max_iterations,
        )
        return self._build_view(config, sources, key_source)

    async def _resolve(
        self,
    ) -> tuple[ReasoningConfig, dict[str, ConfigSource], ConfigSource | None]:
        rows = await self._repo.get_namespace(_NAMESPACE)
        stored = NamespaceOverrides(_NAMESPACE, rows)
        env = self._env_defaults
        enabled, enabled_src = stored.pick(_KEY_ENABLED, env.enabled, parse_bool)
        host, host_src = stored.pick(_KEY_HOST, env.ollama_host, parse_text)
        model, model_src = stored.pick(_KEY_MODEL, env.model_id, parse_text)
        iters, iters_src = stored.pick(_KEY_MAX_ITERATIONS, env.max_iterations, _parse_iterations)
        provider, provider_src = stored.pick(_KEY_PROVIDER, env.provider, _parse_provider)
        claude, claude_src = stored.pick(_KEY_ANTHROPIC_MODEL, env.anthropic_model, parse_text)
        api_key, key_source = self._resolve_api_key(rows.get(_KEY_ANTHROPIC_KEY))
        config = ReasoningConfig(
            enabled=enabled,
            ollama_host=host,
            model_id=model,
            max_iterations=iters,
            provider=provider,
            anthropic_model=claude,
            anthropic_api_key=api_key,
        )
        sources: dict[str, ConfigSource] = {
            "enabled": enabled_src,
            "ollama_host": host_src,
            "model_id": model_src,
            "max_iterations": iters_src,
            "provider": provider_src,
            "anthropic_model": claude_src,
        }
        return config, sources, key_source

    def _resolve_api_key(self, sealed: str | None) -> tuple[str | None, ConfigSource | None]:
        """The Anthropic key in effect and where it comes from: the one saved
        from Settings, else the environment's. A saved key that cannot be
        opened (the sealing key changed) is ignored, and said in the log
        without its value."""
        if sealed is not None:
            try:
                return self._secret_box.open(sealed), "db"
            except Exception:
                logger.warning(
                    "The Anthropic key saved in Settings cannot be read (the key that "
                    "sealed it changed): enter it again."
                )
        env_key = self._env_defaults.anthropic_api_key
        return (env_key, "env") if env_key else (None, None)

    def _build_view(
        self,
        config: ReasoningConfig,
        sources: dict[str, ConfigSource],
        key_source: ConfigSource | None,
    ) -> ReasoningConfigView:
        return ReasoningConfigView(
            config=config,
            sources=sources,
            anthropic_key_source=key_source,
            provider_type=self._provider_type,
            read_only=self._read_only,
            diagnostics=self._diagnostics_provider(),
        )
