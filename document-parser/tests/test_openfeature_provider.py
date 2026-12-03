"""Integration tests for `EnvAndRuleProvider`, `OpenFeatureAdapter`, and `FeatureFlagService`."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import openfeature.api
import pytest

from domain.feature_flags import (
    FLAG_CATALOG,
    FlagEvaluationContext,
    FlagSpec,
)
from domain.identity import Principal
from domain.ports import RawFlagEvaluator
from infra.feature_flags import (
    EnvAndRuleProvider,
    OpenFeatureAdapter,
    env_defaults_from_settings,
)
from infra.settings import Settings
from services.feature_flag_service import FeatureFlagService

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def _clean_openfeature_registry() -> Iterator[None]:
    """Ensure OpenFeature global provider state is isolated per test."""
    openfeature.api.shutdown()
    yield
    openfeature.api.shutdown()


def _ctx_for(
    *,
    org_id: str = "org-default",
    user_id: str = "user-1",
    roles: set[str] | None = None,
    deployment_mode: str = "self-hosted",
    extra: dict[str, bool | str | int | float] | None = None,
) -> FlagEvaluationContext:
    principal = Principal(
        user_id=user_id,
        org_id=org_id,
        roles=frozenset(roles or set()),
    )
    return FlagEvaluationContext.from_principal(
        principal,
        deployment_mode=deployment_mode,
        extra=extra,
    )


class TestOpenFeatureWiringAndPrecedence:
    def test_adapter_implements_port_and_provider_metadata(self) -> None:
        provider = EnvAndRuleProvider()
        openfeature.api.set_provider(provider)
        adapter = OpenFeatureAdapter()

        assert isinstance(adapter, RawFlagEvaluator)
        assert openfeature.api.get_provider_metadata().name == "EnvAndRuleProvider"

    def test_fallback_precedence_rules_default_over_env_over_spec_default(self) -> None:
        provider = EnvAndRuleProvider(
            env_defaults={
                "studio.mode": True,
                "mcp.citation_card": True,
            },
            rules={
                "flags": {
                    "studio.mode": {
                        "default": False,
                        "rules": [
                            {"when": {"org_id": "org-vip"}, "value": True},
                        ],
                    },
                }
            },
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(
            OpenFeatureAdapter(),
            capabilities_probe=lambda: {"reasoning_runner": True},
        )

        # 1. Rule match wins (`TARGETING_MATCH`)
        vip_res = service.evaluate_flag("studio.mode", _ctx_for(org_id="org-vip"))
        assert vip_res.value is True
        assert vip_res.reason == "TARGETING_MATCH"

        # 2. `flag_entry["default"]` in rules JSON beats `env_defaults` (`STATIC`)
        other_res = service.evaluate_flag("studio.mode", _ctx_for(org_id="org-regular"))
        assert other_res.value is False
        assert other_res.reason == "STATIC"

        # 3. `env_defaults` beats `FlagSpec.default` (`STATIC`)
        env_res = service.evaluate_flag("mcp.citation_card", _ctx_for(org_id="org-regular"))
        assert env_res.value is True
        assert env_res.reason == "STATIC"

        # 4. Unconfigured flag falls back to `FlagSpec.default` (`DEFAULT`)
        spec_default_res = service.evaluate_flag("rag.pipeline", _ctx_for(org_id="org-regular"))
        assert spec_default_res.value is True
        assert spec_default_res.reason == "DEFAULT"

    def test_env_defaults_from_settings_maps_bootstrap_flags(self) -> None:
        settings = Settings(
            studio_mode_enabled=True,
            ask_mode="visible",
            mcp_citation_card=True,
            chunking_enabled=False,
            ingestion_enabled=False,
            graph_view_enabled=False,
            analysis_import_enabled=False,
            paste_image_enabled=False,
            max_file_size_mb=120,
            max_page_count=40,
            max_paste_image_size_mb=25,
            rate_limit_rpm=300,
            default_table_mode="fast",
            batch_page_size=15,
            reasoning_max_iterations=8,
        )
        defaults = env_defaults_from_settings(settings)
        assert set(defaults) == set(FLAG_CATALOG)
        assert len(defaults) == 26
        assert defaults["integrations.google_drive"] is False
        assert defaults["ui.docs_strategy"] == "unified"
        assert defaults["studio.mode"] is True
        assert defaults["ask.surface"] is True
        assert defaults["ask.reasoning"] is True
        assert defaults["mcp.citation_card"] is True
        assert defaults["rag.pipeline"] is True
        assert defaults["chunking.enabled"] is False
        assert defaults["ingestion.enabled"] is False
        assert defaults["graph.view"] is False
        assert defaults["analysis.json_import"] is False
        assert defaults["documents.paste_image"] is False
        assert defaults["admin.config_write"] is True
        assert defaults["ui.disclaimer_banner"] is False
        assert defaults["limits.max_file_size_mb"] == 120
        assert defaults["limits.max_page_count"] == 40
        assert defaults["limits.max_paste_image_mb"] == 25
        assert defaults["limits.rate_limit_rpm"] == 300
        assert defaults["conversion.default_table_mode"] == "fast"
        assert defaults["conversion.batch_page_size"] == 15
        assert defaults["ask.max_iterations"] == 8

        # Hugging Face deployment mode disables admin.config_write and enables ui.disclaimer_banner
        hf_defaults = env_defaults_from_settings(Settings(deployment_mode="huggingface"))
        assert hf_defaults["admin.config_write"] is False
        assert hf_defaults["ui.disclaimer_banner"] is True

        # Self-hosted explicit env switches also control admin.config_write & ui.disclaimer_banner
        explicit_defaults = env_defaults_from_settings(
            Settings(
                deployment_mode="self-hosted",
                admin_config_write_enabled=False,
                disclaimer_banner_enabled=True,
            )
        )
        assert explicit_defaults["admin.config_write"] is False
        assert explicit_defaults["ui.disclaimer_banner"] is True


class TestMultitenantTargetingConditions:
    def test_org_id_user_id_role_and_deployment_mode_overrides(self) -> None:
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    "studio.mode": {
                        "default": False,
                        "rules": [
                            {"when": {"org_id": "org-acme"}, "value": True},
                            {"when": {"org_id": ["org-partner-a", "org-partner-b"]}, "value": True},
                            {"when": {"user_id": ["beta-alice", "beta-bob"]}, "value": True},
                        ],
                    },
                    "ask.surface": {
                        "default": False,
                        "rules": [
                            {"when": {"role": "admin"}, "value": True},
                            {"when": {"role": ["analyst", "researcher"]}, "value": True},
                        ],
                    },
                    "mcp.server": {
                        "default": True,
                        "rules": [
                            {"when": {"deployment_mode": "huggingface"}, "value": False},
                        ],
                    },
                }
            }
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(
            OpenFeatureAdapter(),
            capabilities_probe=lambda: {"reasoning_runner": True},
        )

        # org_id exact and list matching
        assert service.is_enabled("studio.mode", _ctx_for(org_id="org-acme")) is True
        assert service.is_enabled("studio.mode", _ctx_for(org_id="org-partner-b")) is True
        assert service.is_enabled("studio.mode", _ctx_for(org_id="org-globex")) is False

        # user_id override within an otherwise disabled org
        assert (
            service.is_enabled(
                "studio.mode",
                _ctx_for(org_id="org-globex", user_id="beta-alice"),
            )
            is True
        )

        # role matching (single role & list of roles) + transitive unlock of ask.reasoning
        viewer_ctx = _ctx_for(org_id="org-globex", roles={"viewer"})
        assert service.is_enabled("ask.surface", viewer_ctx) is False
        assert service.evaluate_flag("ask.reasoning", viewer_ctx).reason == "PRECONDITION_FAILED"

        admin_ctx = _ctx_for(org_id="org-globex", roles={"viewer", "admin"})
        assert service.is_enabled("ask.surface", admin_ctx) is True
        assert service.is_enabled("ask.reasoning", admin_ctx) is True

        researcher_ctx = _ctx_for(org_id="org-globex", roles={"researcher"})
        assert service.is_enabled("ask.surface", researcher_ctx) is True

        # deployment_mode override + DAG short-circuiting of mcp.apps & mcp.citation_card
        hf_all = service.evaluate_all(_ctx_for(deployment_mode="huggingface"))
        assert hf_all["mcp.server"].value is False
        assert hf_all["mcp.server"].reason == "TARGETING_MATCH"
        assert hf_all["mcp.apps"].value is False
        assert hf_all["mcp.apps"].reason == "PRECONDITION_FAILED"
        assert hf_all["mcp.apps"].blocked_by == "mcp.server"
        assert hf_all["mcp.citation_card"].value is False
        assert hf_all["mcp.citation_card"].reason == "PRECONDITION_FAILED"
        assert hf_all["mcp.citation_card"].blocked_by == "mcp.apps"

    def test_combined_when_conditions_require_all_predicates(self) -> None:
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    "mcp.citation_card": {
                        "default": False,
                        "rules": [
                            {
                                "when": {
                                    "org_id": "org-acme",
                                    "user_id": "alice",
                                    "role": "admin",
                                },
                                "value": True,
                            }
                        ],
                    }
                }
            }
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        # Matching org + user + role
        assert (
            service.is_enabled(
                "mcp.citation_card",
                _ctx_for(org_id="org-acme", user_id="alice", roles={"admin"}),
            )
            is True
        )
        # Missing admin role -> does not match
        assert (
            service.is_enabled(
                "mcp.citation_card",
                _ctx_for(org_id="org-acme", user_id="alice", roles={"member"}),
            )
            is False
        )
        # Different org -> does not match
        assert (
            service.is_enabled(
                "mcp.citation_card",
                _ctx_for(org_id="org-other", user_id="alice", roles={"admin"}),
            )
            is False
        )

    def test_per_org_and_per_user_typed_quotas_variants_and_ingestion_dag(self) -> None:
        provider = EnvAndRuleProvider(
            env_defaults=env_defaults_from_settings(Settings()),
            rules={
                "flags": {
                    "limits.max_file_size_mb": {
                        "rules": [
                            {"when": {"user_id": "usr_power"}, "value": 500},
                            {"when": {"org_id": "org-enterprise"}, "value": 250},
                            {"when": {"org_id": "org-trial"}, "value": 10},
                        ]
                    },
                    "limits.max_page_count": {
                        "rules": [
                            {"when": {"org_id": "org-trial"}, "value": 20},
                        ]
                    },
                    "conversion.default_table_mode": {
                        "rules": [
                            {"when": {"user_id": "usr_fast"}, "value": "fast"},
                            {"when": {"org_id": "org-trial"}, "value": "fast"},
                        ]
                    },
                    "ask.max_iterations": {
                        "rules": [
                            {"when": {"org_id": "org-enterprise"}, "value": 15},
                        ]
                    },
                    "rag.pipeline": {
                        "rules": [
                            {"when": {"org_id": "org-studio-only"}, "value": False},
                        ]
                    },
                    "chunking.enabled": {
                        "rules": [
                            {"when": {"org_id": "org-no-chunks"}, "value": False},
                        ]
                    },
                    "ingestion.enabled": {
                        "rules": [
                            {"when": {"user_id": "usr_readonly"}, "value": False},
                        ]
                    },
                }
            },
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(
            OpenFeatureAdapter(),
            capabilities_probe=lambda: {"ingestion": True, "graph": True},
        )

        # Typed `int` quota overrides per org_id & user_id
        assert service.get_int("limits.max_file_size_mb", _ctx_for(org_id="org-default")) == 50
        assert service.get_int("limits.max_file_size_mb", _ctx_for(org_id="org-trial")) == 10
        assert service.get_int("limits.max_file_size_mb", _ctx_for(org_id="org-enterprise")) == 250
        assert (
            service.get_int(
                "limits.max_file_size_mb",
                _ctx_for(org_id="org-trial", user_id="usr_power"),
            )
            == 500
        )
        assert service.get_int("limits.max_page_count", _ctx_for(org_id="org-default")) == 0
        assert service.get_int("limits.max_page_count", _ctx_for(org_id="org-trial")) == 20
        assert service.get_int("ask.max_iterations", _ctx_for(org_id="org-default")) == 5
        assert service.get_int("ask.max_iterations", _ctx_for(org_id="org-enterprise")) == 15

        # Typed `str` variant overrides per org_id & user_id
        assert (
            service.get_str("conversion.default_table_mode", _ctx_for(org_id="org-enterprise"))
            == "accurate"
        )
        assert (
            service.get_str("conversion.default_table_mode", _ctx_for(org_id="org-trial")) == "fast"
        )
        assert (
            service.get_str(
                "conversion.default_table_mode",
                _ctx_for(org_id="org-enterprise", user_id="usr_fast"),
            )
            == "fast"
        )

        # Transitive precondition chain: `rag.pipeline -> chunking.enabled -> ingestion.enabled`
        ok_ctx = _ctx_for(org_id="org-enterprise", user_id="usr_alice")
        assert service.is_enabled("chunking.enabled", ok_ctx) is True
        assert service.is_enabled("ingestion.enabled", ok_ctx) is True

        # Root `rag.pipeline=False` transitively blocks `chunking.enabled` & `ingestion.enabled`
        studio_only_all = service.evaluate_all(_ctx_for(org_id="org-studio-only"))
        assert studio_only_all["rag.pipeline"].value is False
        assert studio_only_all["chunking.enabled"].value is False
        assert studio_only_all["chunking.enabled"].reason == "PRECONDITION_FAILED"
        assert studio_only_all["chunking.enabled"].blocked_by == "rag.pipeline"
        assert studio_only_all["ingestion.enabled"].value is False
        assert studio_only_all["ingestion.enabled"].reason == "PRECONDITION_FAILED"
        assert studio_only_all["ingestion.enabled"].blocked_by == "chunking.enabled"
        assert (
            service.is_policy_enabled("ingestion.enabled", _ctx_for(org_id="org-studio-only"))
            is False
        )

        # Middle `chunking.enabled=False` blocks `ingestion.enabled` while keeping `graph.view` on
        no_chunks_ctx = _ctx_for(org_id="org-no-chunks")
        assert service.is_enabled("rag.pipeline", no_chunks_ctx) is True
        assert service.is_enabled("graph.view", no_chunks_ctx) is True
        ing_mid = service.evaluate_flag("ingestion.enabled", no_chunks_ctx)
        assert ing_mid.value is False
        assert ing_mid.reason == "PRECONDITION_FAILED"
        assert ing_mid.blocked_by == "chunking.enabled"

        # Per-user override on leaf `ingestion.enabled=False`
        ro_ctx = _ctx_for(org_id="org-enterprise", user_id="usr_readonly")
        ing_leaf = service.evaluate_flag("ingestion.enabled", ro_ctx)
        assert ing_leaf.value is False
        assert ing_leaf.reason == "TARGETING_MATCH"
        assert service.is_policy_enabled("ingestion.enabled", ro_ctx) is False


class TestPercentageRolloutAndRuleRequires:
    def test_deterministic_sha256_percentage_rollout(self) -> None:
        flag_key = "ask.surface"
        rollout_percent = 35
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    flag_key: {
                        "default": False,
                        "rules": [
                            {"rollout_percent": rollout_percent, "value": True},
                        ],
                    }
                }
            }
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        enabled_count = 0
        for idx in range(200):
            ctx = _ctx_for(org_id=f"tenant-{idx}")
            expected_bucket = (
                int(hashlib.sha256(f"{flag_key}:{ctx.targeting_key}".encode()).hexdigest()[:8], 16)
                % 10000
            )
            expected_match = expected_bucket < rollout_percent * 100

            res_first = service.evaluate_flag(flag_key, ctx)
            res_second = service.evaluate_flag(flag_key, ctx)
            assert res_first == res_second
            assert res_first.value is expected_match
            if expected_match:
                assert res_first.reason == "SPLIT"
                enabled_count += 1
            else:
                assert res_first.reason == "STATIC"

        assert 45 <= enabled_count <= 95

    def test_zero_and_hundred_percent_rollout_boundaries(self) -> None:
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    "studio.mode": {
                        "default": False,
                        "rules": [{"rollout_percent": 0, "value": True}],
                    },
                    "ask.surface": {
                        "default": False,
                        "rules": [{"rollout_percent": 100, "value": True}],
                    },
                }
            }
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        ctx = _ctx_for(org_id="org-any")
        assert service.evaluate_flag("studio.mode", ctx).value is False
        ask_res = service.evaluate_flag("ask.surface", ctx)
        assert ask_res.value is True
        assert ask_res.reason == "SPLIT"

    def test_rule_level_requires_and_cycle_validation(self) -> None:
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    "studio.mode": {
                        "default": False,
                        "rules": [{"when": {"org_id": "org-studio"}, "value": True}],
                    },
                    "ask.surface": {
                        "default": False,
                        "rules": [
                            {
                                "requires": [{"flag": "studio.mode", "equals": True}],
                                "value": True,
                            }
                        ],
                    },
                }
            }
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        assert service.is_enabled("ask.surface", _ctx_for(org_id="org-studio")) is True
        assert service.is_enabled("ask.surface", _ctx_for(org_id="org-other")) is False

        # Cyclic rule-level `requires` must fail fast on load
        with pytest.raises(ValueError, match=r"flag\.x -> flag\.y -> flag\.x"):
            EnvAndRuleProvider(
                rules={
                    "flags": {
                        "flag.x": {
                            "rules": [
                                {"requires": [{"flag": "flag.y", "equals": True}], "value": True}
                            ]
                        },
                        "flag.y": {
                            "rules": [
                                {"requires": [{"flag": "flag.x", "equals": True}], "value": True}
                            ]
                        },
                    }
                }
            )


class TestJsonFileLoadingAndScalarTypes:
    def test_loads_rules_from_json_file_path(self, tmp_path: Path) -> None:
        rules_file = tmp_path / "feature-flags.json"
        payload = {
            "flags": {
                "rag.pipeline": {
                    "default": True,
                    "rules": [
                        {"when": {"org_id": "org-legacy-only"}, "value": False},
                    ],
                },
                "studio.mode": {
                    "default": False,
                    "rules": [
                        {"when": {"org_id": "org-legacy-only"}, "value": True},
                    ],
                },
            }
        }
        rules_file.write_text(json.dumps(payload), encoding="utf-8")

        provider = EnvAndRuleProvider(rules_path=rules_file)
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        legacy_res = service.evaluate_all(_ctx_for(org_id="org-legacy-only"))
        assert legacy_res["studio.mode"].value is True
        assert legacy_res["rag.pipeline"].value is False
        assert legacy_res["rag.inspect"].value is False
        assert legacy_res["rag.inspect"].reason == "PRECONDITION_FAILED"
        assert legacy_res["analysis.editor"].value is False
        assert legacy_res["analysis.editor"].reason == "PRECONDITION_FAILED"

        # Empty rules_path is treated as unset
        empty_path_provider = EnvAndRuleProvider(
            env_defaults={"studio.mode": True},
            rules_path="   ",
        )
        openfeature.api.set_provider(empty_path_provider)
        assert service.is_enabled("studio.mode", _ctx_for(org_id="org-any")) is True

    def test_supports_string_integer_float_flags_and_type_mismatch_fallback(self) -> None:
        custom_catalog = {
            "table.mode": FlagSpec(
                key="table.mode",
                default="fast",
                description="Default table extraction mode",
            ),
            "batch.pages": FlagSpec(
                key="batch.pages",
                default=10,
                description="Pages per batch",
            ),
            "score.threshold": FlagSpec(
                key="score.threshold",
                default=0.5,
                description="Similarity threshold",
            ),
            "broken.bool": FlagSpec(
                key="broken.bool",
                default=False,
                description="Boolean flag with mismatched rule value",
            ),
        }
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    "table.mode": {
                        "default": "fast",
                        "rules": [{"when": {"org_id": "org-pro"}, "value": "accurate"}],
                    },
                    "batch.pages": {
                        "default": 25,
                        "rules": [{"when": {"org_id": "org-pro"}, "value": 100}],
                    },
                    "score.threshold": {
                        "default": 0.75,
                        "rules": [{"when": {"org_id": "org-pro"}, "value": 0.9}],
                    },
                    "broken.bool": {
                        "default": "not-a-bool",
                    },
                }
            }
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter(), catalog=custom_catalog)

        pro_ctx = _ctx_for(org_id="org-pro")
        assert service.evaluate_flag("table.mode", pro_ctx).value == "accurate"
        assert service.evaluate_flag("batch.pages", pro_ctx).value == 100
        assert service.evaluate_flag("score.threshold", pro_ctx).value == pytest.approx(0.9)

        broken_res = service.evaluate_flag("broken.bool", pro_ctx)
        assert broken_res.value is False
        assert broken_res.reason == "ERROR"
        assert broken_res.error_code == "TYPE_MISMATCH"

    def test_legacy_analyses_json_import_rule_alias_maps_to_analysis_json_import(self) -> None:
        provider = EnvAndRuleProvider(
            env_defaults=env_defaults_from_settings(Settings()),
            rules={
                "flags": {
                    "analyses.json_import": {
                        "default": True,
                        "rules": [{"when": {"org_id": "org-legacy"}, "value": False}],
                    },
                }
            },
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        assert service.is_enabled("analysis.json_import", _ctx_for(org_id="org-legacy")) is False
        assert service.is_enabled("analysis.json_import", _ctx_for(org_id="org-modern")) is True
