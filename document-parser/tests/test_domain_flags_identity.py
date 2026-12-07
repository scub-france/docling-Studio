"""Unit tests for domain feature flag catalog, DAG validation, lifecycle metadata, and ports."""

from __future__ import annotations

import pytest

from domain.feature_flags import (
    FLAG_CATALOG,
    FlagEvaluationContext,
    FlagPrecondition,
    FlagResolution,
    FlagSpec,
    canonical_flag_key,
    validate_flag_catalog,
)
from domain.ports import RawFlagEvaluator


class TestFlagEvaluationContext:
    def test_context_auto_derives_targeting_key_and_preserves_fields(self) -> None:
        extra: dict[str, bool | str | int | float] = {"region": "eu-west", "tier": 2}
        ctx = FlagEvaluationContext.system_default(
            org_id="acme",
            user_id="u-1",
            roles=("viewer", "admin", "editor"),
            deployment_mode="huggingface",
            extra=extra,
        )

        assert ctx.targeting_key == "org:acme"
        assert ctx.org_id == "acme"
        assert ctx.user_id == "u-1"
        assert ctx.roles == ("admin", "editor", "viewer")
        assert ctx.deployment_mode == "huggingface"
        assert ctx.attributes == {"region": "eu-west", "tier": 2}

        # Mutating caller's extra dict after construction does not mutate context attributes.
        extra["region"] = "us-east"
        assert ctx.attributes["region"] == "eu-west"

        direct = FlagEvaluationContext(org_id="beta", user_id="u-2")
        assert direct.targeting_key == "org:beta"
        assert direct.org_id == "beta"
        assert direct.user_id == "u-2"

    def test_system_default_values(self) -> None:
        ctx = FlagEvaluationContext.system_default()
        assert ctx.targeting_key == "org:default"
        assert ctx.org_id == "default"
        assert ctx.user_id == "system"
        assert ctx.roles == ()
        assert ctx.deployment_mode == "self-hosted"
        assert ctx.attributes == {}


class TestFlagCatalogAndDagValidation:
    EXPECTED_KEYS = (
        "studio.mode",
        "rag.pipeline",
        "rag.inspect",
        "rag.linked",
        "analysis.editor",
        "ask.surface",
        "ask.reasoning",
        "mcp.server",
        "mcp.apps",
        "mcp.citation_card",
        "chunking.enabled",
        "ingestion.enabled",
        "graph.view",
        "analysis.json_import",
        "documents.paste_image",
        "admin.config_write",
        "ui.disclaimer_banner",
        "limits.max_file_size_mb",
        "limits.max_page_count",
        "limits.max_paste_image_mb",
        "limits.rate_limit_rpm",
        "conversion.default_table_mode",
        "conversion.batch_page_size",
        "ask.max_iterations",
    )

    def test_canonical_flag_catalog_contents_and_lifecycle_metadata(self) -> None:
        assert tuple(FLAG_CATALOG.keys()) == self.EXPECTED_KEYS
        assert len(FLAG_CATALOG) == 24

        assert canonical_flag_key("analyses.json_import") == "analysis.json_import"
        assert canonical_flag_key("analysis.json_import") == "analysis.json_import"

        assert FLAG_CATALOG["studio.mode"].default is False
        assert FLAG_CATALOG["studio.mode"].legacy_env_var == "STUDIO_MODE_ENABLED"
        assert FLAG_CATALOG["studio.mode"].preconditions == ()

        assert FLAG_CATALOG["rag.pipeline"].default is True
        assert FLAG_CATALOG["rag.pipeline"].legacy_env_var == "RAG_PIPELINE_ENABLED"

        assert FLAG_CATALOG["rag.inspect"].default is True
        assert FLAG_CATALOG["rag.inspect"].legacy_env_var == "INSPECT_MODE_ENABLED"
        assert FLAG_CATALOG["rag.inspect"].preconditions == (
            FlagPrecondition("rag.pipeline", True),
        )

        assert FLAG_CATALOG["rag.linked"].default is True
        assert FLAG_CATALOG["rag.linked"].legacy_env_var == "LINKED_MODE_ENABLED"
        assert FLAG_CATALOG["rag.linked"].preconditions == (FlagPrecondition("rag.pipeline", True),)

        assert FLAG_CATALOG["analysis.editor"].default is True
        assert FLAG_CATALOG["analysis.editor"].legacy_env_var == "ANALYSIS_EDITOR_ENABLED"
        assert FLAG_CATALOG["analysis.editor"].preconditions == (
            FlagPrecondition("rag.inspect", True),
        )

        assert FLAG_CATALOG["ask.surface"].default is False
        assert FLAG_CATALOG["ask.surface"].legacy_env_var == "ASK_MODE"

        assert FLAG_CATALOG["ask.reasoning"].default is True
        assert FLAG_CATALOG["ask.reasoning"].required_capability == "reasoning_runner"
        assert FLAG_CATALOG["ask.reasoning"].legacy_env_var is None
        assert FLAG_CATALOG["ask.reasoning"].preconditions == (
            FlagPrecondition("ask.surface", True),
        )

        assert FLAG_CATALOG["mcp.server"].default is True
        assert FLAG_CATALOG["mcp.server"].legacy_env_var == "MCP_ENABLED"

        assert FLAG_CATALOG["mcp.apps"].default is True
        assert FLAG_CATALOG["mcp.apps"].legacy_env_var == "MCP_APPS_ENABLED"
        assert FLAG_CATALOG["mcp.apps"].preconditions == (FlagPrecondition("mcp.server", True),)

        assert FLAG_CATALOG["mcp.citation_card"].default is False
        assert FLAG_CATALOG["mcp.citation_card"].legacy_env_var == "MCP_CITATION_CARD"
        assert FLAG_CATALOG["mcp.citation_card"].preconditions == (
            FlagPrecondition("mcp.apps", True),
        )

        # +7 Boolean Feature Switches
        assert FLAG_CATALOG["chunking.enabled"].default is True
        assert FLAG_CATALOG["chunking.enabled"].legacy_env_var == "CHUNKING_ENABLED"
        assert FLAG_CATALOG["chunking.enabled"].required_capability is None
        assert FLAG_CATALOG["chunking.enabled"].preconditions == (
            FlagPrecondition("rag.pipeline", True),
        )

        assert FLAG_CATALOG["ingestion.enabled"].default is True
        assert FLAG_CATALOG["ingestion.enabled"].legacy_env_var == "INGESTION_ENABLED"
        assert FLAG_CATALOG["ingestion.enabled"].required_capability == "ingestion"
        assert FLAG_CATALOG["ingestion.enabled"].preconditions == (
            FlagPrecondition("chunking.enabled", True),
        )

        assert FLAG_CATALOG["graph.view"].default is True
        assert FLAG_CATALOG["graph.view"].legacy_env_var == "GRAPH_VIEW_ENABLED"
        assert FLAG_CATALOG["graph.view"].required_capability == "graph"
        assert FLAG_CATALOG["graph.view"].preconditions == (FlagPrecondition("rag.pipeline", True),)

        assert FLAG_CATALOG["analysis.json_import"].default is True
        assert FLAG_CATALOG["analysis.json_import"].legacy_env_var == "ANALYSIS_IMPORT_ENABLED"
        assert FLAG_CATALOG["analysis.json_import"].preconditions == ()
        assert FLAG_CATALOG["analysis.json_import"].lifecycle == "permanent"
        assert FLAG_CATALOG["analysis.json_import"].remove_by is None

        # Deprecated lifecycle tags (1.0.0 removal targets)
        for deprecated_key in (
            "studio.mode",
            "rag.pipeline",
            "rag.inspect",
            "rag.linked",
            "documents.paste_image",
        ):
            assert FLAG_CATALOG[deprecated_key].lifecycle == "deprecated"
            assert FLAG_CATALOG[deprecated_key].remove_by == "1.0.0"
            assert FLAG_CATALOG[deprecated_key].lifecycle_note

        assert FLAG_CATALOG["documents.paste_image"].default is True
        assert FLAG_CATALOG["documents.paste_image"].legacy_env_var == "PASTE_IMAGE_ENABLED"
        assert FLAG_CATALOG["documents.paste_image"].preconditions == ()

        assert FLAG_CATALOG["admin.config_write"].default is True
        assert FLAG_CATALOG["admin.config_write"].legacy_env_var == "ADMIN_CONFIG_WRITE_ENABLED"
        assert FLAG_CATALOG["admin.config_write"].preconditions == ()

        assert FLAG_CATALOG["ui.disclaimer_banner"].default is False
        assert FLAG_CATALOG["ui.disclaimer_banner"].legacy_env_var == "DISCLAIMER_BANNER_ENABLED"
        assert FLAG_CATALOG["ui.disclaimer_banner"].preconditions == ()

        # +7 Typed Quota & Variant Flags
        assert type(FLAG_CATALOG["limits.max_file_size_mb"].default) is int
        assert FLAG_CATALOG["limits.max_file_size_mb"].default == 50
        assert FLAG_CATALOG["limits.max_file_size_mb"].legacy_env_var == "MAX_FILE_SIZE_MB"

        assert type(FLAG_CATALOG["limits.max_page_count"].default) is int
        assert FLAG_CATALOG["limits.max_page_count"].default == 0
        assert FLAG_CATALOG["limits.max_page_count"].legacy_env_var == "MAX_PAGE_COUNT"

        assert type(FLAG_CATALOG["limits.max_paste_image_mb"].default) is int
        assert FLAG_CATALOG["limits.max_paste_image_mb"].default == 10
        assert FLAG_CATALOG["limits.max_paste_image_mb"].legacy_env_var == "MAX_PASTE_IMAGE_SIZE_MB"

        assert type(FLAG_CATALOG["limits.rate_limit_rpm"].default) is int
        assert FLAG_CATALOG["limits.rate_limit_rpm"].default == 100
        assert FLAG_CATALOG["limits.rate_limit_rpm"].legacy_env_var == "RATE_LIMIT_RPM"

        assert type(FLAG_CATALOG["conversion.default_table_mode"].default) is str
        assert FLAG_CATALOG["conversion.default_table_mode"].default == "accurate"
        assert FLAG_CATALOG["conversion.default_table_mode"].legacy_env_var == "DEFAULT_TABLE_MODE"

        assert type(FLAG_CATALOG["conversion.batch_page_size"].default) is int
        assert FLAG_CATALOG["conversion.batch_page_size"].default == 0
        assert FLAG_CATALOG["conversion.batch_page_size"].legacy_env_var == "BATCH_PAGE_SIZE"

        assert type(FLAG_CATALOG["ask.max_iterations"].default) is int
        assert FLAG_CATALOG["ask.max_iterations"].default == 5
        assert FLAG_CATALOG["ask.max_iterations"].legacy_env_var == "REASONING_MAX_ITERATIONS"

    def test_validate_flag_catalog_topological_ordering_on_canonical_catalog(self) -> None:
        order = validate_flag_catalog(FLAG_CATALOG)
        assert set(order) == set(self.EXPECTED_KEYS)
        assert len(order) == 24

        for key, spec in FLAG_CATALOG.items():
            for pre in spec.preconditions:
                assert order.index(pre.flag) < order.index(key), (
                    f"Ancestor '{pre.flag}' must precede '{key}' in {order}"
                )
        assert (
            order.index("rag.pipeline")
            < order.index("chunking.enabled")
            < order.index("ingestion.enabled")
        )
        assert order.index("rag.pipeline") < order.index("graph.view")

    def test_topological_sort_reorders_descendants_listed_before_ancestors(self) -> None:
        # Reverse-ordered chain + diamond dependency: leaf -> mid_a / mid_b -> root
        specs = {
            "leaf": FlagSpec(
                key="leaf",
                default=True,
                description="Leaf flag",
                preconditions=(
                    FlagPrecondition("mid_a", "enabled"),
                    FlagPrecondition("mid_b", True),
                ),
            ),
            "mid_a": FlagSpec(
                key="mid_a",
                default="enabled",
                description="Middle string flag",
                preconditions=(FlagPrecondition("root", True),),
            ),
            "mid_b": FlagSpec(
                key="mid_b",
                default=False,
                description="Middle bool flag",
                preconditions=(FlagPrecondition("root", True),),
            ),
            "root": FlagSpec(
                key="root",
                default=True,
                description="Root flag",
            ),
        }

        order = validate_flag_catalog(specs)
        assert order.index("root") < order.index("mid_a") < order.index("leaf")
        assert order.index("root") < order.index("mid_b") < order.index("leaf")

    def test_rejects_two_node_cycle(self) -> None:
        specs = {
            "A": FlagSpec(
                key="A",
                default=True,
                description="Flag A",
                preconditions=(FlagPrecondition("B", True),),
            ),
            "B": FlagSpec(
                key="B",
                default=True,
                description="Flag B",
                preconditions=(FlagPrecondition("A", True),),
            ),
        }

        with pytest.raises(ValueError, match=r"A -> B -> A"):
            validate_flag_catalog(specs)

    def test_rejects_self_cycle(self) -> None:
        specs = {
            "A": FlagSpec(
                key="A",
                default=True,
                description="Self-dependent flag",
                preconditions=(FlagPrecondition("A", True),),
            ),
        }

        with pytest.raises(ValueError, match=r"A -> A"):
            validate_flag_catalog(specs)

    def test_rejects_unknown_parent_flag(self) -> None:
        specs = {
            "child": FlagSpec(
                key="child",
                default=True,
                description="Orphan child",
                preconditions=(FlagPrecondition("missing.parent", True),),
            ),
        }

        with pytest.raises(ValueError, match=r"missing\.parent"):
            validate_flag_catalog(specs)

    @pytest.mark.parametrize(
        ("parent_default", "pre_equals"),
        [
            (1, True),
            (True, 1),
            (0, False),
            (False, 0),
            ("true", True),
            (1, 1.0),
        ],
    )
    def test_rejects_strict_type_mismatch_including_bool_vs_int(
        self,
        parent_default: bool | str | int | float,
        pre_equals: bool | str | int | float,
    ) -> None:
        specs = {
            "parent": FlagSpec(
                key="parent",
                default=parent_default,
                description="Parent flag",
            ),
            "child": FlagSpec(
                key="child",
                default=True,
                description="Child flag",
                preconditions=(FlagPrecondition("parent", pre_equals),),
            ),
        }

        with pytest.raises(ValueError, match="precondition on 'parent'"):
            validate_flag_catalog(specs)

    def test_rejects_mismatched_catalog_dict_key(self) -> None:
        specs = {
            "wrong.key": FlagSpec(
                key="actual.key",
                default=True,
                description="Mismatched key",
            ),
        }

        with pytest.raises(ValueError, match=r"wrong\.key"):
            validate_flag_catalog(specs)


class TestFlagPorts:
    def test_raw_flag_evaluator_port_is_runtime_checkable(self) -> None:
        class _StubEvaluator:
            def evaluate(self, spec: FlagSpec, ctx: FlagEvaluationContext) -> FlagResolution:
                del ctx
                return FlagResolution(key=spec.key, value=spec.default, reason="DEFAULT")

        evaluator = _StubEvaluator()
        assert isinstance(evaluator, RawFlagEvaluator)

        ctx = FlagEvaluationContext.system_default()
        res = evaluator.evaluate(FLAG_CATALOG["rag.pipeline"], ctx)
        assert res == FlagResolution(key="rag.pipeline", value=True, reason="DEFAULT")
