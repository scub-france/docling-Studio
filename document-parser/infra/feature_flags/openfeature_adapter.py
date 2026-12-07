"""OpenFeature SDK adapter implementing `domain.ports.RawFlagEvaluator`.

Confines `openfeature` SDK imports to `infra/feature_flags/` and translates
domain `FlagEvaluationContext` / `FlagSpec` objects to and from OpenFeature
client evaluation details.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import openfeature.api
from openfeature.evaluation_context import EvaluationContext

from domain.feature_flags import FlagResolution

if TYPE_CHECKING:
    from openfeature.client import OpenFeatureClient
    from openfeature.flag_evaluation import FlagEvaluationDetails

    from domain.feature_flags import FlagEvaluationContext, FlagSpec, FlagValue


def _to_evaluation_context(ctx: FlagEvaluationContext) -> EvaluationContext:
    """Convert domain `FlagEvaluationContext` into an OpenFeature `EvaluationContext`."""
    attributes = {
        **dict(ctx.attributes),
        "org_id": ctx.org_id,
        "user_id": ctx.user_id,
        "roles": list(ctx.roles),
        "deployment_mode": ctx.deployment_mode,
    }
    return EvaluationContext(
        targeting_key=ctx.targeting_key,
        attributes=attributes,
    )


def _stringify_enum_or_str(raw: object) -> str:
    value = getattr(raw, "value", raw)
    return str(value)


class OpenFeatureAdapter:
    """Evaluates single feature flags through an OpenFeature SDK client."""

    def __init__(
        self,
        domain: str | None = None,
        *,
        client: OpenFeatureClient | None = None,
    ) -> None:
        self._domain = domain
        self._client = client

    def evaluate(self, spec: FlagSpec, ctx: FlagEvaluationContext) -> FlagResolution:
        """Evaluate `spec` under `ctx` via OpenFeature and return `FlagResolution`."""
        client = (
            self._client
            if self._client is not None
            else openfeature.api.get_client(domain=self._domain)
        )
        eval_ctx = _to_evaluation_context(ctx)
        default = spec.default

        if type(default) is bool:
            details: FlagEvaluationDetails[Any] = client.get_boolean_details(
                spec.key,
                default,
                eval_ctx,
            )
        elif type(default) is str:
            details = client.get_string_details(spec.key, default, eval_ctx)
        elif type(default) is int:
            details = client.get_integer_details(spec.key, default, eval_ctx)
        elif type(default) is float:
            details = client.get_float_details(spec.key, default, eval_ctx)
        else:
            raise TypeError(
                f"Unsupported default value type for flag '{spec.key}': {type(default).__name__}"
            )

        resolved_value: FlagValue = (
            details.value if type(details.value) is type(default) else default
        )
        reason = _stringify_enum_or_str(details.reason) if details.reason is not None else "DEFAULT"
        error_code = (
            _stringify_enum_or_str(details.error_code) if details.error_code is not None else None
        )
        metadata: dict[str, FlagValue] = {}
        if details.flag_metadata:
            for meta_key, meta_val in details.flag_metadata.items():
                if isinstance(meta_val, (bool, str, int, float)):
                    metadata[meta_key] = meta_val

        blocked_by_meta = metadata.get("blockedBy")
        blocked_by = blocked_by_meta if isinstance(blocked_by_meta, str) else None

        return FlagResolution(
            key=spec.key,
            value=resolved_value,
            reason=reason,
            variant=details.variant,
            blocked_by=blocked_by,
            error_code=error_code,
            metadata=metadata,
        )
