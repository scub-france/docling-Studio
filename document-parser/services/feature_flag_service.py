"""Hierarchical feature-flag evaluation service (precondition DAG & capabilities).

Evaluates registered flags in the topological order validated by
`domain.feature_flags.validate_flag_catalog`, enforcing runtime capability
requirements and ancestor preconditions before delegating leaf evaluation to the
`domain.ports.RawFlagEvaluator` port.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from domain.feature_flags import (
    FLAG_CATALOG,
    FlagResolution,
    validate_flag_catalog,
)

if TYPE_CHECKING:
    from domain.feature_flags import FlagEvaluationContext, FlagSpec, FlagValue
    from domain.ports import RawFlagEvaluator


def _blocked_fallback(spec: FlagSpec) -> tuple[FlagValue, str]:
    """Return `(value, variant)` used when a flag is blocked before evaluation."""
    if isinstance(spec.default, bool):
        return False, "false"
    return spec.default, str(spec.default)


class FeatureFlagService:
    """Evaluates feature flags with memoized precondition DAG and capability gating."""

    def __init__(
        self,
        evaluator: RawFlagEvaluator,
        catalog: Mapping[str, FlagSpec] = FLAG_CATALOG,
        capabilities_probe: Callable[[], Mapping[str, bool]] | None = None,
    ) -> None:
        self._evaluator = evaluator
        self._catalog: dict[str, FlagSpec] = dict(catalog)
        self._topological_order: tuple[str, ...] = validate_flag_catalog(self._catalog)
        self._capabilities_probe = capabilities_probe

    def list_specs(self) -> list[FlagSpec]:
        """Return registered flag specifications in topological (ancestor-first) order."""
        return [self._catalog[key] for key in self._topological_order]

    def get_spec(self, key: str) -> FlagSpec | None:
        """Return the registered `FlagSpec` for `key`, or `None` if unknown."""
        return self._catalog.get(key)

    def evaluate_leaf(self, key: str, ctx: FlagEvaluationContext) -> FlagResolution:
        """Evaluate `key` directly against the raw provider without DAG/capability gating."""
        if key not in self._catalog:
            raise KeyError(key)
        return self._evaluator.evaluate(self._catalog[key], ctx)

    def probe_capabilities(self) -> dict[str, bool]:
        """Return a snapshot of runtime capabilities from the injected probe."""
        if self._capabilities_probe is None:
            return {}
        return {k: bool(v) for k, v in self._capabilities_probe().items()}

    def evaluate_flag(self, key: str, ctx: FlagEvaluationContext) -> FlagResolution:
        """Evaluate a single flag (and any ancestor preconditions, memoized per call).

        Raises:
            KeyError: If `key` is not registered in the catalog.
        """
        if key not in self._catalog:
            raise KeyError(key)

        memo: dict[str, FlagResolution] = {}
        capabilities_cache: list[Mapping[str, bool]] = []
        return self._resolve(key, ctx, memo=memo, capabilities_cache=capabilities_cache)

    def evaluate_all(self, ctx: FlagEvaluationContext) -> dict[str, FlagResolution]:
        """Evaluate all catalog flags in topological order, memoizing shared ancestors."""
        memo: dict[str, FlagResolution] = {}
        capabilities_cache: list[Mapping[str, bool]] = []
        for key in self._topological_order:
            self._resolve(key, ctx, memo=memo, capabilities_cache=capabilities_cache)
        return {key: memo[key] for key in self._topological_order}

    def is_enabled(self, key: str, ctx: FlagEvaluationContext) -> bool:
        """Return truthiness of the resolved flag value."""
        return bool(self.evaluate_flag(key, ctx).value)

    def is_policy_enabled(self, key: str, ctx: FlagEvaluationContext) -> bool:
        """Return True when enabled by policy or blocked solely by unwired infrastructure.

        Route guards use this to return 404 when a flag or ancestor precondition
        is disabled by policy for an org/user, while letting unwired runtime
        capabilities reach the service/dependency layer and raise their 503.
        """
        res = self.evaluate_flag(key, ctx)
        return bool(res.value) or res.reason == "CAPABILITY_UNAVAILABLE"

    def is_reasoning_policy_enabled(self, ctx: FlagEvaluationContext) -> bool:
        """Return True when `/api/documents/{id}/reasoning` is allowed by flag policy.

        Preserves legacy `ASK_MODE=hidden` semantics (`ask.surface` static/default
        `False` hides the UI tab without disabling the API route), while rejecting
        callers when either `ask.surface` is targeted/split off for the caller or
        `ask.reasoning` itself resolves to `False` by policy/rule (excluding
        `CAPABILITY_UNAVAILABLE`, which falls through to the runner's 503).
        """
        res = self.evaluate_flag("ask.reasoning", ctx)
        if bool(res.value) or res.reason == "CAPABILITY_UNAVAILABLE":
            return True
        if res.reason != "PRECONDITION_FAILED":
            return False

        surface_res = self.evaluate_flag("ask.surface", ctx)
        if surface_res.reason not in ("STATIC", "DEFAULT"):
            return False

        leaf_res = self._evaluator.evaluate(self._catalog["ask.reasoning"], ctx)
        return bool(leaf_res.value)

    def get_int(self, key: str, ctx: FlagEvaluationContext) -> int:
        """Evaluate `key` and return its integer value.

        Raises:
            KeyError: If `key` is not registered in the catalog.
            TypeError: If the resolved value is `bool` or non-`int`.
        """
        res = self.evaluate_flag(key, ctx)
        if isinstance(res.value, bool) or not isinstance(res.value, int):
            raise TypeError(f"Flag '{key}' resolved to {type(res.value).__name__}, expected int")
        return int(res.value)

    def get_str(self, key: str, ctx: FlagEvaluationContext) -> str:
        """Evaluate `key` and return its string value.

        Raises:
            KeyError: If `key` is not registered in the catalog.
            TypeError: If the resolved value is not a `str`.
        """
        res = self.evaluate_flag(key, ctx)
        if not isinstance(res.value, str):
            raise TypeError(f"Flag '{key}' resolved to {type(res.value).__name__}, expected str")
        return str(res.value)

    def _get_capabilities(self, cache: list[Mapping[str, bool]]) -> Mapping[str, bool]:
        if not cache:
            cache.append(self._capabilities_probe() if self._capabilities_probe is not None else {})
        return cache[0]

    def _resolve(
        self,
        key: str,
        ctx: FlagEvaluationContext,
        *,
        memo: dict[str, FlagResolution],
        capabilities_cache: list[Mapping[str, bool]],
    ) -> FlagResolution:
        cached = memo.get(key)
        if cached is not None:
            return cached

        spec = self._catalog[key]

        for pre in spec.preconditions:
            parent_res = self._resolve(
                pre.flag,
                ctx,
                memo=memo,
                capabilities_cache=capabilities_cache,
            )
            if parent_res.value != pre.equals or type(parent_res.value) is not type(pre.equals):
                value, variant = _blocked_fallback(spec)
                resolution = FlagResolution(
                    key=spec.key,
                    value=value,
                    reason="PRECONDITION_FAILED",
                    variant=variant,
                    blocked_by=pre.flag,
                    metadata={"blockedBy": pre.flag},
                )
                memo[key] = resolution
                return resolution

        if not isinstance(spec.default, bool):
            if spec.required_capability is not None and not self._get_capabilities(
                capabilities_cache
            ).get(spec.required_capability, False):
                value, variant = _blocked_fallback(spec)
                resolution = FlagResolution(
                    key=spec.key,
                    value=value,
                    reason="CAPABILITY_UNAVAILABLE",
                    variant=variant,
                    blocked_by=spec.required_capability,
                    metadata={"blockedBy": spec.required_capability},
                )
                memo[key] = resolution
                return resolution
            resolution = self._evaluator.evaluate(spec, ctx)
            memo[key] = resolution
            return resolution

        resolution = self._evaluator.evaluate(spec, ctx)
        if (
            bool(resolution.value)
            and spec.required_capability is not None
            and not self._get_capabilities(capabilities_cache).get(spec.required_capability, False)
        ):
            value, variant = _blocked_fallback(spec)
            resolution = FlagResolution(
                key=spec.key,
                value=value,
                reason="CAPABILITY_UNAVAILABLE",
                variant=variant,
                blocked_by=spec.required_capability,
                metadata={"blockedBy": spec.required_capability},
            )
        memo[key] = resolution
        return resolution
