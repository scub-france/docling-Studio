"""Static repository blast-radius scanner for feature flags.

Scans ``document-parser/`` and ``frontend/src/`` for references to every flag
in ``FLAG_CATALOG`` (OFREP key, frontend camelCase / ``useFeatureFlag`` /
``isEnabled`` / quota keys, and ``legacy_env_var``) and classifies matched
files as ``consumer``, ``plumbing``, or ``test``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from domain.feature_flags import FLAG_CATALOG, FlagBlastRadius, FlagSpec

FileRole = Literal["consumer", "plumbing", "test"]

_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "data",
        "dist",
        "node_modules",
        "uploads",
    }
)

_BACKEND_EXTENSIONS: frozenset[str] = frozenset({".py"})
_FRONTEND_EXTENSIONS: frozenset[str] = frozenset({".ts", ".tsx", ".js", ".jsx", ".vue"})

_PLUMBING_EXACT_PATHS: frozenset[str] = frozenset(
    {
        "document-parser/api/flags.py",
        "document-parser/api/schemas.py",
        "document-parser/api/state.py",
        "document-parser/bootstrap/factories.py",
        "document-parser/domain/feature_flags.py",
        "document-parser/domain/ports.py",
        "document-parser/infra/settings.py",
        "document-parser/main.py",
        "document-parser/persistence/feature_flag_override_repo.py",
        "document-parser/services/feature_flag_admin_service.py",
        "document-parser/services/feature_flag_service.py",
        "frontend/src/features/feature-flags/index.ts",
        "frontend/src/features/feature-flags/openfeatureClient.ts",
        "frontend/src/features/feature-flags/store.ts",
        "frontend/src/features/feature-flags/useFeatureFlag.ts",
        "frontend/src/pages/FeatureFlagsPage.vue",
        "frontend/src/shared/auth/index.ts",
        "frontend/src/shared/auth/types.ts",
    }
)

_PLUMBING_PREFIXES: tuple[str, ...] = (
    "document-parser/infra/feature_flags/",
    "frontend/src/features/feature-flags-admin/",
)

# Map canonical OFREP keys to frontend camelCase identifiers & health aliases.
# Single lowercase English words (`ask`, `reasoning`, `chunking`, `ingestion`,
# `disclaimer`) are matched ONLY inside explicit flag-API calls so unrelated
# domain code is never misclassified as a flag reference.
_FRONTEND_KEY_ALIASES: Mapping[str, tuple[str, ...]] = {
    "studio.mode": ("studioMode", "studioModeEnabled"),
    "rag.pipeline": ("ragPipeline", "ragPipelineEnabled"),
    "rag.inspect": ("inspectMode", "inspectModeEnabled"),
    "rag.linked": ("linkedMode", "linkedModeEnabled"),
    "analysis.editor": ("analysisEditor", "analysisEditorEnabled"),
    "ask.surface": ("ask", "askVisible", "askMode"),
    "ask.reasoning": ("reasoning", "askReasoningEnabled"),
    "mcp.server": ("mcpServer", "mcpServerEnabled"),
    "mcp.apps": ("mcpApps", "mcpAppsEnabled"),
    "mcp.citation_card": ("mcpCitationCard", "mcpCitationCardEnabled"),
    "chunking.enabled": ("chunking", "chunkingEnabled"),
    "ingestion.enabled": ("ingestion", "ingestionEnabled"),
    "graph.view": ("graphView", "graphViewEnabled"),
    "analysis.json_import": (
        "analysisJsonImport",
        "analysisJsonImportEnabled",
        "analyses.json_import",
    ),
    "documents.paste_image": ("pasteImage", "pasteImageEnabled"),
    "admin.config_write": ("adminConfigWrite", "adminConfigWriteEnabled"),
    "ui.disclaimer_banner": ("disclaimer", "disclaimerEnabled"),
    "limits.max_file_size_mb": ("maxFileSizeMb", "appMaxFileSizeMb"),
    "limits.max_page_count": ("maxPageCount", "appMaxPageCount"),
    "limits.max_paste_image_mb": (
        "maxPasteImageMb",
        "maxPasteImageSizeMb",
        "appMaxPasteImageMb",
    ),
    "limits.rate_limit_rpm": ("rateLimitRpm",),
    "conversion.default_table_mode": ("defaultTableMode", "appDefaultTableMode"),
    "conversion.batch_page_size": ("batchPageSize",),
    "ask.max_iterations": ("askMaxIterations",),
    "integrations.google_drive": ("googleDrive", "googleDriveEnabled"),
    "ui.docs_strategy": ("docsStrategy",),
}


def default_repo_root() -> Path:
    """Return the Docling Studio repository root containing ``document-parser/``."""
    return Path(__file__).resolve().parents[3]


def classify_file_role(rel_path: str) -> FileRole:
    """Classify a repository-relative POSIX path as ``test``, ``plumbing``, or ``consumer``."""
    normalized = rel_path.replace("\\", "/").lstrip("./")
    name = Path(normalized).name

    if (
        normalized.startswith("document-parser/tests/")
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
        or ".test." in name
        or ".spec." in name
        or "/__tests__/" in normalized
    ):
        return "test"

    if normalized in _PLUMBING_EXACT_PATHS or normalized.startswith(_PLUMBING_PREFIXES):
        return "plumbing"

    return "consumer"


def _build_flag_pattern(spec: FlagSpec) -> re.Pattern[str]:
    """Compile a regex matching all canonical, frontend, and env references for ``spec``."""
    parts: list[str] = [
        rf"(?<![A-Za-z0-9_.-]){re.escape(spec.key)}(?![A-Za-z0-9_.-])",
    ]
    if spec.legacy_env_var:
        parts.append(rf"(?<![A-Za-z0-9_]){re.escape(spec.legacy_env_var)}(?![A-Za-z0-9_])")

    for alias in _FRONTEND_KEY_ALIASES.get(spec.key, ()):
        escaped = re.escape(alias)
        if "." in alias:
            parts.append(rf"(?<![A-Za-z0-9_.-]){escaped}(?![A-Za-z0-9_.-])")
        elif alias.islower():
            # Guarded flag-API matching for single lowercase words like `ask` or `chunking`.
            parts.extend(
                [
                    rf"(?:useFeatureFlag(?:Details)?|useFeatureQuota|isEnabled|getResolutionDetails)\(\s*['\"]{escaped}['\"]\s*\)",
                    rf"requiresFlag\s*:\s*['\"]{escaped}['\"]",
                    rf"OPENFEATURE_(?:FLAG|QUOTA)_KEYS\.{escaped}(?![A-Za-z0-9_])",
                ]
            )
        else:
            # Multi-word camelCase key; avoid false positives on i18n namespaces like `analysisEditor.title`.
            parts.append(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])(?:\.value\b|(?!\.[A-Za-z]))")

    return re.compile("|".join(parts))


def _iter_target_files(root: Path, extensions: frozenset[str]) -> list[Path]:
    if not root.is_dir():
        return []
    matched: list[Path] = []
    for path in root.rglob("*"):
        if any(part in _SKIP_DIR_NAMES for part in path.parts):
            continue
        if path.is_file() and path.suffix in extensions:
            matched.append(path)
    return matched


def scan_flag_blast_radius(
    repo_root: Path | None = None,
    catalog: Mapping[str, FlagSpec] = FLAG_CATALOG,
) -> dict[str, FlagBlastRadius]:
    """Scan ``document-parser/`` and ``frontend/src/`` and classify matches per flag."""
    root = repo_root if repo_root is not None else default_repo_root()
    patterns = {key: _build_flag_pattern(spec) for key, spec in catalog.items()}

    buckets: dict[str, dict[FileRole, list[str]]] = {
        key: {"consumer": [], "plumbing": [], "test": []} for key in catalog
    }

    scan_targets: list[tuple[str, Path]] = []
    backend_dir = root / "document-parser"
    backend_prefix = ""
    # Inside containerised runtime images / dev compose (`./document-parser:/app`),
    # the backend sources live directly under `parents[2]` without a monorepo parent.
    if repo_root is None and not backend_dir.is_dir():
        app_root = Path(__file__).resolve().parents[2]
        if (app_root / "domain" / "feature_flags.py").is_file():
            backend_dir = app_root
            backend_prefix = "document-parser/"

    for file_path in _iter_target_files(backend_dir, _BACKEND_EXTENSIONS):
        rel = (
            f"{backend_prefix}{file_path.relative_to(backend_dir).as_posix()}"
            if backend_prefix
            else file_path.relative_to(root).as_posix()
        )
        scan_targets.append((rel, file_path))

    for file_path in _iter_target_files(root / "frontend" / "src", _FRONTEND_EXTENSIONS):
        scan_targets.append((file_path.relative_to(root).as_posix(), file_path))

    for rel_path, file_path in sorted(scan_targets, key=lambda item: item[1]):
        role = classify_file_role(rel_path)
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for key, pattern in patterns.items():
            if pattern.search(content):
                buckets[key][role].append(rel_path)

    return {
        key: FlagBlastRadius(
            consumer_files=tuple(sorted(roles["consumer"])),
            plumbing_files=tuple(sorted(roles["plumbing"])),
            test_files=tuple(sorted(roles["test"])),
        )
        for key, roles in buckets.items()
    }
