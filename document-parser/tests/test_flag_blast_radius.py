"""Tests for feature-flag blast-radius scanning and deprecated-flag consumer freeze."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from domain.feature_flags import FLAG_CATALOG, FlagBlastRadius
from infra.feature_flags.blast_radius import classify_file_role, scan_flag_blast_radius

# Explicit allowlist of runtime consumer files permitted to reference
# `lifecycle == "deprecated"` flags before their scheduled 1.0.0 removal.
# Shrinking this list as legacy code is deleted is encouraged; adding ANY new
# call site to a deprecated flag fails the suite.
_DEPRECATED_CONSUMER_ALLOWLIST: dict[str, set[str]] = {
    "studio.mode": {
        "frontend/src/app/router/index.ts",
        "frontend/src/pages/StudioPage.vue",
        "frontend/src/shared/routing/resolveSurface.ts",
    },
    "rag.pipeline": {
        "frontend/src/app/router/index.ts",
        "frontend/src/pages/HomePage.vue",
        "frontend/src/shared/routing/resolveSurface.ts",
    },
    "rag.inspect": set(),
    "rag.linked": set(),
    "documents.paste_image": set(),
}


class TestBlastRadiusScanner:
    def test_classify_file_role_partitions_tests_plumbing_and_consumers(self) -> None:
        assert classify_file_role("document-parser/tests/test_api.py") == "test"
        assert classify_file_role("frontend/src/pages/StudioPage.test.ts") == "test"
        assert classify_file_role("frontend/src/features/feature-flags/store.spec.ts") == "test"

        assert classify_file_role("document-parser/domain/feature_flags.py") == "plumbing"
        assert classify_file_role("document-parser/infra/feature_flags/rule_provider.py") == (
            "plumbing"
        )
        assert classify_file_role("frontend/src/features/feature-flags/api.ts") == "plumbing"
        assert classify_file_role("frontend/src/features/feature-flags/store.ts") == "plumbing"
        assert classify_file_role("frontend/src/features/feature-flags-admin/types.ts") == (
            "plumbing"
        )

        assert classify_file_role("document-parser/api/analyses.py") == "consumer"
        assert classify_file_role("frontend/src/pages/AnalysisDetailPage.vue") == "consumer"
        assert classify_file_role("frontend/src/shared/routing/resolveSurface.ts") == "consumer"

    def test_scanner_skips_ignored_dirs_and_matches_backend_frontend_and_env_tokens(
        self,
        tmp_path: Path,
    ) -> None:
        files = {
            "document-parser/domain/feature_flags.py": 'FLAG = "studio.mode"\n',
            "document-parser/api/analyses.py": (
                'deps.ensure_flag_enabled(state, ctx, "analysis.json_import")\n'
            ),
            "document-parser/tests/test_sample.py": (
                'assert "analysis.json_import" and "STUDIO_MODE_ENABLED"\n'
            ),
            "document-parser/.venv/site-packages/ignored.py": 'STUDIO_MODE_ENABLED = "true"\n',
            "document-parser/__pycache__/ignored.py": 'FLAG = "studio.mode"\n',
            "frontend/src/pages/DemoPage.vue": (
                "const c = useFeatureFlag('chunking')\n"
                "const ok = store.isEnabled('ingestion')\n"
                "const limit = useFeatureQuota('maxFileSizeMb')\n"
            ),
            "frontend/src/pages/DemoPage.test.ts": "useFeatureFlag('chunking')\n",
            "frontend/src/node_modules/pkg/index.ts": "OPENFEATURE_FLAG_KEYS.studioMode\n",
            "frontend/src/dist/bundle.js": "OPENFEATURE_FLAG_KEYS.ragPipeline\n",
        }
        for rel_path, content in files.items():
            target = tmp_path / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        results = scan_flag_blast_radius(repo_root=tmp_path)

        studio = results["studio.mode"]
        assert isinstance(studio, FlagBlastRadius)
        assert studio.consumer_files == ()
        assert studio.plumbing_files == ("document-parser/domain/feature_flags.py",)
        assert studio.test_files == ("document-parser/tests/test_sample.py",)

        json_import = results["analysis.json_import"]
        assert json_import.consumer_files == ("document-parser/api/analyses.py",)
        assert json_import.test_files == ("document-parser/tests/test_sample.py",)

        assert results["chunking.enabled"].consumer_files == ("frontend/src/pages/DemoPage.vue",)
        assert results["chunking.enabled"].test_files == ("frontend/src/pages/DemoPage.test.ts",)
        assert results["ingestion.enabled"].consumer_files == ("frontend/src/pages/DemoPage.vue",)
        assert results["limits.max_file_size_mb"].consumer_files == (
            "frontend/src/pages/DemoPage.vue",
        )
        assert results["rag.pipeline"].consumer_files == ()

    def test_deprecated_flags_cannot_accrue_new_runtime_consumers(self) -> None:
        results = scan_flag_blast_radius()
        deprecated_flags = {
            key: spec for key, spec in FLAG_CATALOG.items() if spec.lifecycle == "deprecated"
        }
        assert set(deprecated_flags) == set(_DEPRECATED_CONSUMER_ALLOWLIST)

        for flag_key in deprecated_flags:
            actual_consumers = set(results[flag_key].consumer_files)
            allowed_consumers = _DEPRECATED_CONSUMER_ALLOWLIST[flag_key]
            unexpected = actual_consumers - allowed_consumers
            assert not unexpected, (
                f"Deprecated flag '{flag_key}' gained new runtime consumer(s): {sorted(unexpected)}. "
                "Deprecated 1.0.0 flags must not acquire new call sites."
            )

        assert results["rag.inspect"].consumer_files == ()
        assert results["rag.linked"].consumer_files == ()
        assert results["documents.paste_image"].consumer_files == ()

    def test_cli_report_script_emits_valid_json_and_table(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        script_path = repo_root / "scripts" / "flag_blast_radius.py"

        json_proc = subprocess.run(
            [sys.executable, str(script_path), "--json"],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(json_proc.stdout)
        assert payload["totalFlags"] == len(FLAG_CATALOG)
        assert set(payload["zeroConsumerDeprecated"]) >= {
            "rag.inspect",
            "rag.linked",
            "documents.paste_image",
        }

        table_proc = subprocess.run(
            [sys.executable, str(script_path), "--lifecycle", "deprecated"],
            check=True,
            capture_output=True,
            text=True,
        )
        assert "studio.mode" in table_proc.stdout
        assert "rag.pipeline" in table_proc.stdout
        assert "deprecated" in table_proc.stdout

    def test_scanner_falls_back_to_container_app_root_when_monorepo_dir_missing(
        self,
        tmp_path: Path,
        monkeypatch,
    ) -> None:
        from infra.feature_flags import blast_radius

        container_app = tmp_path / "app"
        (container_app / "domain").mkdir(parents=True)
        (container_app / "domain" / "feature_flags.py").write_text(
            'KEY = "analysis.json_import"\n',
            encoding="utf-8",
        )
        (container_app / "api").mkdir(parents=True)
        (container_app / "api" / "analyses.py").write_text(
            'ensure_flag_enabled(state, ctx, "analysis.json_import")\n',
            encoding="utf-8",
        )
        fake_mod = container_app / "infra" / "feature_flags" / "blast_radius.py"
        fake_mod.parent.mkdir(parents=True)
        fake_mod.write_text("", encoding="utf-8")

        monkeypatch.setattr(blast_radius, "__file__", str(fake_mod))
        results = blast_radius.scan_flag_blast_radius()
        assert results["analysis.json_import"].consumer_files == (
            "document-parser/api/analyses.py",
        )
        assert results["analysis.json_import"].plumbing_files == (
            "document-parser/domain/feature_flags.py",
        )
