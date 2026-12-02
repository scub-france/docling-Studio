"""Unit tests for hierarchical `FeatureFlagService` precondition DAG & capability gating."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import pytest

from domain.feature_flags import (
    FLAG_CATALOG,
    FlagEvaluationContext,
    FlagPrecondition,
    FlagResolution,
    FlagSpec,
)
from domain.identity import Principal
from services.feature_flag_service import FeatureFlagService

if TYPE_CHECKING:
    from collections.abc import Mapping

    from domain.feature_flags import FlagValue


class _RecordingEvaluator:
    """In-memory `RawFlagEvaluator` double that records evaluation counts per flag."""

    def __init__(self, overrides: Mapping[str, FlagValue] | None = None) -> None:
        self._overrides: dict[str, FlagValue] = dict(overrides) if overrides is not None else {}
        self.calls: Counter[str] = Counter()
        self.call_order: list[str] = []

    def evaluate(self, spec: FlagSpec, ctx: FlagEvaluationContext) -> FlagResolution:
        del ctx
        self.calls[spec.key] += 1
        self.call_order.append(spec.key)
        if spec.key in self._overrides:
            val = self._overrides[spec.key]
            variant = ("true" if val else "false") if isinstance(val, bool) else str(val)
            return FlagResolution(
                key=spec.key,
                value=val,
                reason="STATIC",
                variant=variant,
            )
        variant = (
            ("true" if spec.default else "false")
            if isinstance(spec.default, bool)
            else str(spec.default)
        )
        return FlagResolution(
            key=spec.key,
            value=spec.default,
            reason="DEFAULT",
            variant=variant,
        )


def _default_ctx() -> FlagEvaluationContext:
    return FlagEvaluationContext.from_principal(
        Principal(user_id="alice", org_id="org-acme", roles=frozenset({"admin"}))
    )


class TestFeatureFlagServiceCatalogAndBasics:
    def test_validates_catalog_on_init_and_rejects_cycles(self) -> None:
        cyclic_catalog = {
            "flag.a": FlagSpec(
                key="flag.a",
                default=True,
                description="Flag A",
                preconditions=(FlagPrecondition("flag.b", True),),
            ),
            "flag.b": FlagSpec(
                key="flag.b",
                default=True,
                description="Flag B",
                preconditions=(FlagPrecondition("flag.a", True),),
            ),
        }
        with pytest.raises(ValueError, match=r"flag\.a -> flag\.b -> flag\.a"):
            FeatureFlagService(_RecordingEvaluator(), catalog=cyclic_catalog)

    def test_list_specs_returns_topological_order_and_copies_catalog(self) -> None:
        custom_catalog = {
            "child": FlagSpec(
                key="child",
                default=True,
                description="Child",
                preconditions=(FlagPrecondition("parent", True),),
            ),
            "parent": FlagSpec(
                key="parent",
                default=True,
                description="Parent",
            ),
        }
        service = FeatureFlagService(_RecordingEvaluator(), catalog=custom_catalog)
        custom_catalog.clear()

        specs = service.list_specs()
        assert [s.key for s in specs] == ["parent", "child"]

    def test_unknown_flag_raises_key_error(self) -> None:
        service = FeatureFlagService(_RecordingEvaluator())
        ctx = _default_ctx()

        with pytest.raises(KeyError):
            service.evaluate_flag("does.not.exist", ctx)

        with pytest.raises(KeyError):
            service.is_enabled("does.not.exist", ctx)


class TestPreconditionDagShortCircuiting:
    def test_rag_pipeline_false_blocks_inspect_linked_and_transitively_analysis_editor(
        self,
    ) -> None:
        # Even if leaf flags are overridden True in the underlying evaluator,
        # disabling `rag.pipeline` must short-circuit the entire RAG subtree.
        evaluator = _RecordingEvaluator(
            {
                "rag.pipeline": False,
                "rag.inspect": True,
                "rag.linked": True,
                "analysis.editor": True,
            }
        )
        service = FeatureFlagService(
            evaluator,
            capabilities_probe=lambda: {"reasoning_runner": True},
        )
        ctx = _default_ctx()

        results = service.evaluate_all(ctx)

        assert results["rag.pipeline"].value is False
        assert results["rag.pipeline"].reason == "STATIC"

        assert results["rag.inspect"] == FlagResolution(
            key="rag.inspect",
            value=False,
            reason="PRECONDITION_FAILED",
            variant="false",
            blocked_by="rag.pipeline",
            metadata={"blockedBy": "rag.pipeline"},
        )
        assert results["rag.linked"] == FlagResolution(
            key="rag.linked",
            value=False,
            reason="PRECONDITION_FAILED",
            variant="false",
            blocked_by="rag.pipeline",
            metadata={"blockedBy": "rag.pipeline"},
        )
        assert results["analysis.editor"] == FlagResolution(
            key="analysis.editor",
            value=False,
            reason="PRECONDITION_FAILED",
            variant="false",
            blocked_by="rag.inspect",
            metadata={"blockedBy": "rag.inspect"},
        )

        # Short-circuited descendants must never reach RawFlagEvaluator.evaluate
        assert evaluator.calls["rag.pipeline"] == 1
        assert evaluator.calls["rag.inspect"] == 0
        assert evaluator.calls["rag.linked"] == 0
        assert evaluator.calls["analysis.editor"] == 0

        assert service.is_enabled("analysis.editor", ctx) is False

    def test_rag_inspect_false_blocks_editor_while_leaving_linked_enabled(self) -> None:
        evaluator = _RecordingEvaluator(
            {
                "rag.pipeline": True,
                "rag.inspect": False,
                "rag.linked": True,
                "analysis.editor": True,
            }
        )
        service = FeatureFlagService(evaluator)
        ctx = _default_ctx()

        results = service.evaluate_all(ctx)
        assert results["rag.pipeline"].value is True
        assert results["rag.linked"].value is True
        assert results["rag.inspect"].value is False
        assert results["analysis.editor"].value is False
        assert results["analysis.editor"].reason == "PRECONDITION_FAILED"
        assert results["analysis.editor"].blocked_by == "rag.inspect"
        assert evaluator.calls["analysis.editor"] == 0

    def test_mcp_three_level_chain_short_circuit_and_enablement(self) -> None:
        ctx = _default_ctx()

        # 1. Root `mcp.server=False` blocks both `mcp.apps` and `mcp.citation_card`
        eval_root_off = _RecordingEvaluator(
            {
                "mcp.server": False,
                "mcp.apps": True,
                "mcp.citation_card": True,
            }
        )
        svc_root_off = FeatureFlagService(eval_root_off)
        citation_res = svc_root_off.evaluate_flag("mcp.citation_card", ctx)
        assert citation_res == FlagResolution(
            key="mcp.citation_card",
            value=False,
            reason="PRECONDITION_FAILED",
            variant="false",
            blocked_by="mcp.apps",
            metadata={"blockedBy": "mcp.apps"},
        )
        assert eval_root_off.calls["mcp.server"] == 1
        assert eval_root_off.calls["mcp.apps"] == 0
        assert eval_root_off.calls["mcp.citation_card"] == 0

        # 2. Middle `mcp.apps=False` blocks `mcp.citation_card`
        eval_mid_off = _RecordingEvaluator(
            {
                "mcp.server": True,
                "mcp.apps": False,
                "mcp.citation_card": True,
            }
        )
        svc_mid_off = FeatureFlagService(eval_mid_off)
        assert svc_mid_off.is_enabled("mcp.server", ctx) is True
        assert svc_mid_off.is_enabled("mcp.apps", ctx) is False
        citation_mid = svc_mid_off.evaluate_flag("mcp.citation_card", ctx)
        assert citation_mid.value is False
        assert citation_mid.reason == "PRECONDITION_FAILED"
        assert citation_mid.blocked_by == "mcp.apps"
        assert eval_mid_off.calls["mcp.citation_card"] == 0

        # 3. Full chain enabled -> `mcp.citation_card` evaluates to True
        eval_all_on = _RecordingEvaluator(
            {
                "mcp.server": True,
                "mcp.apps": True,
                "mcp.citation_card": True,
            }
        )
        svc_all_on = FeatureFlagService(eval_all_on)
        citation_on = svc_all_on.evaluate_flag("mcp.citation_card", ctx)
        assert citation_on.value is True
        assert citation_on.reason == "STATIC"
        assert svc_all_on.is_enabled("mcp.citation_card", ctx) is True


class TestCapabilityGating:
    def test_ask_reasoning_returns_capability_unavailable_when_runner_missing(self) -> None:
        evaluator = _RecordingEvaluator({"ask.surface": True, "ask.reasoning": True})
        service_no_probe = FeatureFlagService(evaluator, capabilities_probe=None)
        ctx = _default_ctx()

        res = service_no_probe.evaluate_flag("ask.reasoning", ctx)
        assert res == FlagResolution(
            key="ask.reasoning",
            value=False,
            reason="CAPABILITY_UNAVAILABLE",
            variant="false",
            blocked_by="reasoning_runner",
            metadata={"blockedBy": "reasoning_runner"},
        )
        assert evaluator.calls["ask.reasoning"] == 0

        service_false_probe = FeatureFlagService(
            evaluator,
            capabilities_probe=lambda: {"reasoning_runner": False},
        )
        res_false = service_false_probe.evaluate_flag("ask.reasoning", ctx)
        assert res_false.reason == "CAPABILITY_UNAVAILABLE"
        assert res_false.blocked_by == "reasoning_runner"
        assert evaluator.calls["ask.reasoning"] == 0

    def test_ask_reasoning_checks_precondition_and_delegates_when_capability_present(
        self,
    ) -> None:
        ctx = _default_ctx()

        # Capability present, but `ask.surface` default is False -> PRECONDITION_FAILED
        eval_surface_off = _RecordingEvaluator({"ask.reasoning": True})
        svc_surface_off = FeatureFlagService(
            eval_surface_off,
            capabilities_probe=lambda: {"reasoning_runner": True},
        )
        res_blocked = svc_surface_off.evaluate_flag("ask.reasoning", ctx)
        assert res_blocked == FlagResolution(
            key="ask.reasoning",
            value=False,
            reason="PRECONDITION_FAILED",
            variant="false",
            blocked_by="ask.surface",
            metadata={"blockedBy": "ask.surface"},
        )
        assert eval_surface_off.calls["ask.reasoning"] == 0

        # Capability present AND `ask.surface=True` -> delegates to evaluator
        eval_surface_on = _RecordingEvaluator({"ask.surface": True, "ask.reasoning": True})
        svc_surface_on = FeatureFlagService(
            eval_surface_on,
            capabilities_probe=lambda: {"reasoning_runner": True},
        )
        res_enabled = svc_surface_on.evaluate_flag("ask.reasoning", ctx)
        assert res_enabled.value is True
        assert res_enabled.reason == "STATIC"
        assert eval_surface_on.calls["ask.reasoning"] == 1


class TestMemoizationAndNonBooleanFallbacks:
    def test_shared_ancestors_evaluate_only_once_per_call(self) -> None:
        # Diamond DAG: leaf depends on mid_a and mid_b, which both depend on root.
        diamond_catalog = {
            "leaf": FlagSpec(
                key="leaf",
                default="basic",
                description="Leaf string mode",
                preconditions=(
                    FlagPrecondition("mid_a", True),
                    FlagPrecondition("mid_b", True),
                ),
            ),
            "mid_a": FlagSpec(
                key="mid_a",
                default=True,
                description="Branch A",
                preconditions=(FlagPrecondition("root", True),),
            ),
            "mid_b": FlagSpec(
                key="mid_b",
                default=True,
                description="Branch B",
                preconditions=(FlagPrecondition("root", True),),
            ),
            "root": FlagSpec(
                key="root",
                default=True,
                description="Shared root",
            ),
        }
        evaluator = _RecordingEvaluator({"leaf": "pro"})
        probe_calls = 0

        def _probe() -> dict[str, bool]:
            nonlocal probe_calls
            probe_calls += 1
            return {"reasoning_runner": True}

        service = FeatureFlagService(
            evaluator,
            catalog=diamond_catalog,
            capabilities_probe=_probe,
        )
        ctx = _default_ctx()

        leaf_res = service.evaluate_flag("leaf", ctx)
        assert leaf_res.value == "pro"
        assert evaluator.calls == Counter({"root": 1, "mid_a": 1, "mid_b": 1, "leaf": 1})
        assert probe_calls == 0

        # Also verify canonical catalog evaluate_all evaluates rag.pipeline once
        canonical_eval = _RecordingEvaluator()
        canonical_svc = FeatureFlagService(canonical_eval, capabilities_probe=_probe)
        all_res = canonical_svc.evaluate_all(ctx)
        assert len(all_res) == len(FLAG_CATALOG)
        assert canonical_eval.calls["rag.pipeline"] == 1
        assert canonical_eval.calls["mcp.server"] == 1
        assert canonical_eval.calls["mcp.apps"] == 1
        assert probe_calls == 1

    def test_non_boolean_flag_preserves_typed_default_when_blocked(self) -> None:
        catalog = {
            "root": FlagSpec(key="root", default=False, description="Root"),
            "tier": FlagSpec(
                key="tier",
                default="free",
                description="String flag with precondition",
                preconditions=(FlagPrecondition("root", True),),
            ),
            "quota": FlagSpec(
                key="quota",
                default=10,
                description="Integer flag with capability requirement",
                required_capability="gpu_worker",
            ),
        }
        evaluator = _RecordingEvaluator({"tier": "enterprise", "quota": 500})
        service = FeatureFlagService(
            evaluator,
            catalog=catalog,
            capabilities_probe=lambda: {"gpu_worker": False},
        )
        ctx = _default_ctx()

        tier_res = service.evaluate_flag("tier", ctx)
        assert tier_res == FlagResolution(
            key="tier",
            value="free",
            reason="PRECONDITION_FAILED",
            variant="free",
            blocked_by="root",
            metadata={"blockedBy": "root"},
        )

        quota_res = service.evaluate_flag("quota", ctx)
        assert quota_res == FlagResolution(
            key="quota",
            value=10,
            reason="CAPABILITY_UNAVAILABLE",
            variant="10",
            blocked_by="gpu_worker",
            metadata={"blockedBy": "gpu_worker"},
        )
