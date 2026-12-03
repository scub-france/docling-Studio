"""Multitenant environment-and-rule OpenFeature provider.

Resolves flags for multi-tenant evaluation contexts (`org_id`, `user_id`,
`roles`, `deployment_mode`, `targeting_key`) with JSON targeting rules,
deterministic SHA-256 percentage rollouts, acyclic rule-level `requires`
preconditions, and environment fallback defaults.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from openfeature.flag_evaluation import ErrorCode, Reason
from openfeature.provider import AbstractProvider, FlagResolutionDetails, Metadata

from domain.feature_flags import FLAG_CATALOG, canonical_flag_key

if TYPE_CHECKING:
    from openfeature.evaluation_context import EvaluationContext
    from openfeature.flag_evaluation import FlagMetadata, FlagValueType

    from domain.feature_flags import FlagOverride, FlagValue
    from infra.settings import Settings

_T = TypeVar("_T", bool, str, int, float)


def _is_flag_scalar(value: object) -> bool:
    return isinstance(value, (bool, str, int, float))


def _default_variant(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


@dataclass(frozen=True)
class _RuleRequirement:
    flag: str
    equals: FlagValue


@dataclass(frozen=True)
class _CompiledRule:
    value: FlagValue
    when: Mapping[str, Any] = field(default_factory=dict)
    requires: tuple[_RuleRequirement, ...] = ()
    rollout_percent: float | int | None = None
    variant: str | None = None
    metadata: Mapping[str, FlagValue] = field(default_factory=dict)


@dataclass(frozen=True)
class _CompiledFlagConfig:
    has_default: bool = False
    default: FlagValue | None = None
    rules: tuple[_CompiledRule, ...] = ()


@dataclass(frozen=True)
class _RawMatch:
    found: bool
    value: FlagValue | None
    reason: Reason
    variant: str | None = None
    metadata: Mapping[str, FlagValue] = field(default_factory=dict)


def _parse_when(flag_key: str, raw_when: Any) -> dict[str, Any]:
    if raw_when is None:
        return {}
    if not isinstance(raw_when, Mapping):
        raise ValueError(f"Flag '{flag_key}' rule 'when' must be a mapping")

    parsed: dict[str, Any] = {}
    for cond_key, cond_val in raw_when.items():
        if not isinstance(cond_key, str) or not cond_key:
            raise ValueError(f"Flag '{flag_key}' rule 'when' keys must be non-empty strings")
        if cond_key in {"org_id", "user_id", "role", "deployment_mode"}:
            if isinstance(cond_val, str):
                parsed[cond_key] = cond_val
            elif isinstance(cond_val, Sequence) and not isinstance(cond_val, (str, bytes)):
                if not all(isinstance(item, str) for item in cond_val):
                    raise ValueError(
                        f"Flag '{flag_key}' rule condition '{cond_key}' list must contain strings"
                    )
                parsed[cond_key] = tuple(cond_val)
            else:
                raise ValueError(
                    f"Flag '{flag_key}' rule condition '{cond_key}' must be a string or list of strings"
                )
        elif _is_flag_scalar(cond_val):
            parsed[cond_key] = cond_val
        elif isinstance(cond_val, Sequence) and not isinstance(cond_val, (str, bytes)):
            if not all(_is_flag_scalar(item) for item in cond_val):
                raise ValueError(
                    f"Flag '{flag_key}' rule condition '{cond_key}' list must contain scalar values"
                )
            parsed[cond_key] = tuple(cond_val)
        else:
            raise ValueError(f"Unsupported condition value for '{cond_key}' on flag '{flag_key}'")
    return parsed


def _parse_requires(flag_key: str, raw_requires: Any) -> tuple[_RuleRequirement, ...]:
    if raw_requires is None:
        return ()
    if not isinstance(raw_requires, Sequence) or isinstance(raw_requires, (str, bytes)):
        raise ValueError(f"Flag '{flag_key}' rule 'requires' must be a list")

    reqs: list[_RuleRequirement] = []
    for item in raw_requires:
        if not isinstance(item, Mapping):
            raise ValueError(f"Flag '{flag_key}' rule 'requires' entries must be mappings")
        target_flag = item.get("flag")
        if not isinstance(target_flag, str) or not target_flag:
            raise ValueError(f"Flag '{flag_key}' rule 'requires' entry missing 'flag' string")
        if "equals" not in item or not _is_flag_scalar(item["equals"]):
            raise ValueError(
                f"Flag '{flag_key}' rule 'requires' on '{target_flag}' missing scalar 'equals'"
            )
        reqs.append(_RuleRequirement(flag=canonical_flag_key(target_flag), equals=item["equals"]))
    return tuple(reqs)


def _parse_rollout(flag_key: str, raw_rollout: Any) -> float | int | None:
    if raw_rollout is None:
        return None
    if isinstance(raw_rollout, bool) or not isinstance(raw_rollout, (int, float)):
        raise ValueError(f"Flag '{flag_key}' rule 'rollout_percent' must be a number in 0..100")
    if raw_rollout < 0 or raw_rollout > 100:
        raise ValueError(
            f"Flag '{flag_key}' rule 'rollout_percent' must be between 0 and 100 (got {raw_rollout})"
        )
    return raw_rollout


def _parse_metadata(flag_key: str, raw_meta: Any) -> dict[str, FlagValue]:
    if raw_meta is None:
        return {}
    if not isinstance(raw_meta, Mapping):
        raise ValueError(f"Flag '{flag_key}' rule 'metadata' must be a mapping")
    meta: dict[str, FlagValue] = {}
    for k, v in raw_meta.items():
        if not isinstance(k, str) or not _is_flag_scalar(v):
            raise ValueError(f"Flag '{flag_key}' rule 'metadata' must map strings to scalars")
        meta[k] = v
    return meta


def _compile_rules_payload(payload: Mapping[str, Any]) -> dict[str, _CompiledFlagConfig]:
    if not isinstance(payload, Mapping):
        raise ValueError("Rules payload must be a JSON object / mapping")

    raw_flags = payload.get("flags", {})
    if not isinstance(raw_flags, Mapping):
        raise ValueError("Rules payload 'flags' must be a mapping")

    compiled: dict[str, _CompiledFlagConfig] = {}
    # Process legacy alias keys before canonical keys so explicit canonical entries win.
    ordered_items = sorted(
        raw_flags.items(),
        key=lambda item: (isinstance(item[0], str) and canonical_flag_key(item[0]) == item[0],),
    )
    for raw_flag_key, entry in ordered_items:
        if not isinstance(raw_flag_key, str) or not raw_flag_key:
            raise ValueError("Flag keys in rules must be non-empty strings")
        flag_key = canonical_flag_key(raw_flag_key)
        if not isinstance(entry, Mapping):
            raise ValueError(f"Configuration for flag '{raw_flag_key}' must be a mapping")

        has_default = "default" in entry and entry["default"] is not None
        default_val: FlagValue | None = None
        if has_default:
            raw_default = entry["default"]
            if not _is_flag_scalar(raw_default):
                raise ValueError(f"Static default for flag '{raw_flag_key}' must be a scalar value")
            default_val = raw_default

        raw_rules = entry.get("rules", [])
        if not isinstance(raw_rules, Sequence) or isinstance(raw_rules, (str, bytes)):
            raise ValueError(f"Flag '{raw_flag_key}' 'rules' must be a list")

        rules: list[_CompiledRule] = []
        for raw_rule in raw_rules:
            if not isinstance(raw_rule, Mapping):
                raise ValueError(f"Each rule for flag '{raw_flag_key}' must be a mapping")
            if "value" not in raw_rule or not _is_flag_scalar(raw_rule["value"]):
                raise ValueError(f"Rule for flag '{raw_flag_key}' must define a scalar 'value'")
            variant = raw_rule.get("variant")
            if variant is not None and not isinstance(variant, str):
                raise ValueError(f"Rule 'variant' for flag '{raw_flag_key}' must be a string")

            rules.append(
                _CompiledRule(
                    value=raw_rule["value"],
                    when=_parse_when(raw_flag_key, raw_rule.get("when")),
                    requires=_parse_requires(raw_flag_key, raw_rule.get("requires")),
                    rollout_percent=_parse_rollout(raw_flag_key, raw_rule.get("rollout_percent")),
                    variant=variant,
                    metadata=_parse_metadata(raw_flag_key, raw_rule.get("metadata")),
                )
            )

        compiled[flag_key] = _CompiledFlagConfig(
            has_default=has_default,
            default=default_val,
            rules=tuple(rules),
        )

    _validate_requires_acyclic(compiled)
    return compiled


def _validate_requires_acyclic(compiled: Mapping[str, _CompiledFlagConfig]) -> None:
    """Verify rule-level `requires` edges form a DAG (no cycles)."""
    # 0 = unvisited, 1 = visiting, 2 = visited
    state: dict[str, int] = {}
    stack: list[str] = []

    def _visit(flag_key: str) -> None:
        current = state.get(flag_key, 0)
        if current == 2:
            return
        if current == 1:
            cycle_start = stack.index(flag_key)
            cycle_path = " -> ".join([*stack[cycle_start:], flag_key])
            raise ValueError(f"Cycle detected in flag rule requires: {cycle_path}")

        state[flag_key] = 1
        stack.append(flag_key)
        cfg = compiled.get(flag_key)
        if cfg is not None:
            for rule in cfg.rules:
                for req in rule.requires:
                    _visit(req.flag)
        stack.pop()
        state[flag_key] = 2

    for key in compiled:
        if state.get(key, 0) == 0:
            _visit(key)


def _scalar_equals(left: object, right: object) -> bool:
    return type(left) is type(right) and left == right


def _matches_when(when: Mapping[str, Any], attributes: Mapping[str, Any]) -> bool:
    for cond_key, expected in when.items():
        if cond_key == "role":
            raw_roles = attributes.get("roles", ())
            if isinstance(raw_roles, str):
                roles = {raw_roles}
            elif isinstance(raw_roles, Iterable):
                roles = {r for r in raw_roles if isinstance(r, str)}
            else:
                roles = set()

            if isinstance(expected, str):
                if expected not in roles:
                    return False
            elif not any(role_name in roles for role_name in expected):
                return False
        else:
            actual = attributes.get(cond_key)
            if isinstance(expected, tuple):
                if not any(_scalar_equals(actual, item) for item in expected):
                    return False
            elif not _scalar_equals(actual, expected):
                return False
    return True


def _matches_rollout(
    flag_key: str, targeting_key: str | None, rollout_percent: float | int
) -> bool:
    if not targeting_key:
        return rollout_percent >= 100
    digest = hashlib.sha256(f"{flag_key}:{targeting_key}".encode()).hexdigest()[:8]
    bucket = int(digest, 16) % 10000
    return bucket < rollout_percent * 100


def env_defaults_from_settings(settings: Settings) -> dict[str, FlagValue]:
    """Map `Settings` bootstrap fields onto all 25 canonical feature-flag keys."""
    return {
        "studio.mode": settings.studio_mode_enabled,
        "rag.pipeline": settings.rag_pipeline_enabled,
        "rag.inspect": settings.inspect_mode_enabled,
        "rag.linked": settings.linked_mode_enabled,
        "analysis.editor": settings.analysis_editor_enabled,
        "ask.surface": settings.ask_mode == "visible",
        "ask.reasoning": True,
        "mcp.server": settings.mcp_enabled,
        "mcp.apps": settings.mcp_apps_enabled,
        "mcp.citation_card": settings.mcp_citation_card,
        "chunking.enabled": settings.chunking_enabled,
        "ingestion.enabled": settings.ingestion_enabled,
        "graph.view": settings.graph_view_enabled,
        "analysis.json_import": settings.analysis_import_enabled,
        "documents.paste_image": settings.paste_image_enabled,
        "admin.config_write": (
            settings.admin_config_write_enabled and settings.deployment_mode != "huggingface"
        ),
        "ui.disclaimer_banner": (
            settings.disclaimer_banner_enabled or settings.deployment_mode == "huggingface"
        ),
        "limits.max_file_size_mb": settings.max_file_size_mb,
        "limits.max_page_count": settings.max_page_count,
        "limits.max_paste_image_mb": settings.max_paste_image_size_mb,
        "limits.rate_limit_rpm": settings.rate_limit_rpm,
        "conversion.default_table_mode": settings.default_table_mode,
        "conversion.batch_page_size": settings.batch_page_size,
        "ask.max_iterations": settings.reasoning_max_iterations,
        "integrations.google_drive": settings.google_drive_enabled,
        "ui.docs_strategy": settings.docs_ui_strategy,
    }


class EnvAndRuleProvider(AbstractProvider):
    """OpenFeature provider combining JSON targeting rules with env bootstrap defaults."""

    def __init__(
        self,
        env_defaults: Mapping[str, FlagValue] | None = None,
        rules: Mapping[str, Any] | None = None,
        rules_path: str | Path | None = None,
    ) -> None:
        super().__init__()
        self._env_defaults: dict[str, FlagValue] = {}
        if env_defaults is not None:
            for key, val in env_defaults.items():
                if not _is_flag_scalar(val):
                    raise ValueError(f"env_defaults['{key}'] must be a scalar FlagValue")
                self._env_defaults[canonical_flag_key(key)] = val

        has_rules_path = rules_path is not None and str(rules_path).strip() != ""
        if rules is not None and has_rules_path:
            raise ValueError("Specify either 'rules' or 'rules_path', not both")

        if has_rules_path:
            path = Path(str(rules_path).strip())
            raw_payload = json.loads(path.read_text(encoding="utf-8"))
        elif rules is not None:
            raw_payload = rules
        else:
            raw_payload = {"flags": {}}

        self._base_flags: dict[str, _CompiledFlagConfig] = _compile_rules_payload(raw_payload)
        self._flags: dict[str, _CompiledFlagConfig] = dict(self._base_flags)

    def set_runtime_overrides(self, overrides: Sequence[FlagOverride]) -> None:
        """Atomically layer persisted DB overrides (`user` > `org` > static rules > `global`) over base rules."""
        by_flag_user: dict[str, list[_CompiledRule]] = {}
        by_flag_org: dict[str, list[_CompiledRule]] = {}
        by_flag_global: dict[str, FlagValue] = {}

        for ov in sorted(
            overrides,
            key=lambda item: (canonical_flag_key(item.flag_key), item.org_id, item.user_id),
        ):
            if not _is_flag_scalar(ov.value):
                continue
            ov_key = canonical_flag_key(ov.flag_key)
            if ov.scope_type == "user":
                by_flag_user.setdefault(ov_key, []).append(
                    _CompiledRule(
                        value=ov.value,
                        when={"org_id": ov.org_id, "user_id": ov.user_id},
                        variant=_default_variant(ov.value),
                    )
                )
            elif ov.scope_type == "org":
                by_flag_org.setdefault(ov_key, []).append(
                    _CompiledRule(
                        value=ov.value,
                        when={"org_id": ov.org_id},
                        variant=_default_variant(ov.value),
                    )
                )
            elif ov.scope_type == "global":
                by_flag_global[ov_key] = ov.value

        all_keys = (
            set(self._base_flags) | set(by_flag_user) | set(by_flag_org) | set(by_flag_global)
        )
        merged: dict[str, _CompiledFlagConfig] = {}
        for flag_key in all_keys:
            base = self._base_flags.get(flag_key, _CompiledFlagConfig())
            rules = (
                *by_flag_user.get(flag_key, ()),
                *by_flag_org.get(flag_key, ()),
                *base.rules,
            )
            if flag_key in by_flag_global:
                has_default = True
                default_val: FlagValue | None = by_flag_global[flag_key]
            else:
                has_default = base.has_default
                default_val = base.default
            merged[flag_key] = _CompiledFlagConfig(
                has_default=has_default,
                default=default_val,
                rules=rules,
            )

        self._flags = merged

    def get_metadata(self) -> Metadata:
        return Metadata(name="EnvAndRuleProvider")

    def resolve_boolean_details(
        self,
        flag_key: str,
        default_value: bool,
        evaluation_context: EvaluationContext | None = None,
    ) -> FlagResolutionDetails[bool]:
        return self._resolve_typed(flag_key, default_value, bool, evaluation_context)

    def resolve_string_details(
        self,
        flag_key: str,
        default_value: str,
        evaluation_context: EvaluationContext | None = None,
    ) -> FlagResolutionDetails[str]:
        return self._resolve_typed(flag_key, default_value, str, evaluation_context)

    def resolve_integer_details(
        self,
        flag_key: str,
        default_value: int,
        evaluation_context: EvaluationContext | None = None,
    ) -> FlagResolutionDetails[int]:
        return self._resolve_typed(flag_key, default_value, int, evaluation_context)

    def resolve_float_details(
        self,
        flag_key: str,
        default_value: float,
        evaluation_context: EvaluationContext | None = None,
    ) -> FlagResolutionDetails[float]:
        return self._resolve_typed(flag_key, default_value, float, evaluation_context)

    def resolve_object_details(
        self,
        flag_key: str,
        default_value: Sequence[FlagValueType] | Mapping[str, FlagValueType],
        evaluation_context: EvaluationContext | None = None,
    ) -> FlagResolutionDetails[Sequence[FlagValueType] | Mapping[str, FlagValueType]]:
        del flag_key, evaluation_context
        return FlagResolutionDetails(
            value=default_value,
            reason=Reason.DEFAULT,
        )

    def _resolve_typed(
        self,
        flag_key: str,
        default_value: _T,
        expected_type: type[_T],
        evaluation_context: EvaluationContext | None,
    ) -> FlagResolutionDetails[_T]:
        memo: dict[str, _RawMatch] = {}
        match = self._resolve_raw(flag_key, evaluation_context, memo)
        if not match.found:
            return FlagResolutionDetails(
                value=default_value,
                reason=Reason.DEFAULT,
                variant=_default_variant(default_value),
            )

        value = match.value
        if type(value) is not expected_type:
            return FlagResolutionDetails(
                value=default_value,
                reason=Reason.ERROR,
                error_code=ErrorCode.TYPE_MISMATCH,
                error_message=(
                    f"Flag '{flag_key}' resolved to {type(value).__name__}, "
                    f"expected {expected_type.__name__}"
                ),
            )

        flag_metadata: FlagMetadata = dict(match.metadata)
        return FlagResolutionDetails(
            value=value,
            reason=match.reason,
            variant=match.variant if match.variant is not None else _default_variant(value),
            flag_metadata=flag_metadata,
        )

    def _resolve_raw(
        self,
        flag_key: str,
        evaluation_context: EvaluationContext | None,
        memo: dict[str, _RawMatch],
    ) -> _RawMatch:
        flag_key = canonical_flag_key(flag_key)
        cached = memo.get(flag_key)
        if cached is not None:
            return cached

        attributes: Mapping[str, Any] = (
            evaluation_context.attributes if evaluation_context is not None else {}
        )
        targeting_key = evaluation_context.targeting_key if evaluation_context is not None else None

        cfg = self._flags.get(flag_key)
        if cfg is not None:
            for rule in cfg.rules:
                if not _matches_when(rule.when, attributes):
                    continue
                if not self._matches_requires(rule.requires, evaluation_context, memo):
                    continue
                if rule.rollout_percent is not None and not _matches_rollout(
                    flag_key, targeting_key, rule.rollout_percent
                ):
                    continue

                reason = (
                    Reason.SPLIT if rule.rollout_percent is not None else Reason.TARGETING_MATCH
                )
                result = _RawMatch(
                    found=True,
                    value=rule.value,
                    reason=reason,
                    variant=rule.variant
                    if rule.variant is not None
                    else _default_variant(rule.value),
                    metadata=rule.metadata,
                )
                memo[flag_key] = result
                return result

            if cfg.has_default and cfg.default is not None:
                result = _RawMatch(
                    found=True,
                    value=cfg.default,
                    reason=Reason.STATIC,
                    variant=_default_variant(cfg.default),
                )
                memo[flag_key] = result
                return result

        if flag_key in self._env_defaults:
            env_val = self._env_defaults[flag_key]
            result = _RawMatch(
                found=True,
                value=env_val,
                reason=Reason.STATIC,
                variant=_default_variant(env_val),
            )
            memo[flag_key] = result
            return result

        not_found = _RawMatch(found=False, value=None, reason=Reason.DEFAULT)
        memo[flag_key] = not_found
        return not_found

    def _matches_requires(
        self,
        requires: tuple[_RuleRequirement, ...],
        evaluation_context: EvaluationContext | None,
        memo: dict[str, _RawMatch],
    ) -> bool:
        for req in requires:
            parent_match = self._resolve_raw(req.flag, evaluation_context, memo)
            if parent_match.found:
                actual_val = parent_match.value
            elif req.flag in FLAG_CATALOG:
                actual_val = FLAG_CATALOG[req.flag].default
            else:
                return False

            if not _scalar_equals(actual_val, req.equals):
                return False
        return True
