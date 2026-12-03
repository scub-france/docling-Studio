"""Domain feature-flag model, canonical catalog, and precondition DAG validator.

Defines pure-stdlib flag specifications, evaluation contexts, resolutions, and
the 25 canonical Docling Studio flags. OpenFeature SDK bindings live in `infra/`
behind `domain.ports.RawFlagEvaluator`; hierarchical precondition gating and
capability checks run in the service layer in the topological order returned by
`validate_flag_catalog`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from domain.app_config import MAX_ITERATIONS_MAX, MAX_ITERATIONS_MIN

if TYPE_CHECKING:
    from domain.identity import Principal

FlagValue = bool | str | int | float
FlagOverrideScope = Literal["global", "org", "user"]
FlagValueTypeName = Literal["boolean", "integer", "string", "float"]
FlagLifecycle = Literal["permanent", "migration", "deprecated"]


@dataclass(frozen=True)
class FlagEvaluationContext:
    """Tenant- and user-scoped context supplied to feature flag evaluation."""

    targeting_key: str
    org_id: str
    user_id: str
    roles: tuple[str, ...] = ()
    deployment_mode: str = "self-hosted"
    attributes: Mapping[str, FlagValue] = field(default_factory=dict)

    @classmethod
    def from_principal(
        cls,
        principal: Principal,
        *,
        deployment_mode: str = "self-hosted",
        extra: Mapping[str, FlagValue] | None = None,
    ) -> FlagEvaluationContext:
        """Build an evaluation context keyed by tenant (`org:<org_id>`)."""
        return cls(
            targeting_key=f"org:{principal.org_id}",
            org_id=principal.org_id,
            user_id=principal.user_id,
            roles=tuple(sorted(principal.roles)),
            deployment_mode=deployment_mode,
            attributes=dict(extra) if extra is not None else {},
        )


@dataclass(frozen=True)
class FlagPrecondition:
    """Prerequisite value an ancestor flag must resolve to before a child flag applies."""

    flag: str
    equals: FlagValue = True


@dataclass(frozen=True)
class FlagSpec:
    """Static metadata and dependency rules for a registered feature flag."""

    key: str
    default: FlagValue
    description: str
    preconditions: tuple[FlagPrecondition, ...] = ()
    required_capability: str | None = None
    legacy_env_var: str | None = None
    lifecycle: FlagLifecycle = "permanent"
    remove_by: str | None = None
    lifecycle_note: str = ""


@dataclass(frozen=True)
class FlagBlastRadius:
    """Repository scan results classifying references to one feature flag."""

    consumer_files: tuple[str, ...] = ()
    plumbing_files: tuple[str, ...] = ()
    test_files: tuple[str, ...] = ()

    @property
    def consumer_count(self) -> int:
        return len(self.consumer_files)

    @property
    def plumbing_count(self) -> int:
        return len(self.plumbing_files)

    @property
    def test_count(self) -> int:
        return len(self.test_files)


@dataclass(frozen=True)
class FlagResolution:
    """Resolved flag outcome matching OpenFeature / OFREP evaluation semantics."""

    key: str
    value: FlagValue
    reason: str
    variant: str | None = None
    blocked_by: str | None = None
    error_code: str | None = None
    metadata: Mapping[str, FlagValue] = field(default_factory=dict)


DOCS_UI_STRATEGIES: tuple[str, ...] = ("unified", "separated")

LEGACY_FLAG_KEY_ALIASES: Mapping[str, str] = {
    "analyses.json_import": "analysis.json_import",
}


def canonical_flag_key(key: str) -> str:
    """Normalize legacy flag key aliases onto the canonical `FLAG_CATALOG` key."""
    return LEGACY_FLAG_KEY_ALIASES.get(key, key)


FLAG_CATALOG: dict[str, FlagSpec] = {
    # REMOVE BY 1.0.0: legacy OCR-debug Studio workspace surface flag
    "studio.mode": FlagSpec(
        key="studio.mode",
        default=False,
        description="Expose the legacy OCR-debug Studio workspace surface.",
        legacy_env_var="STUDIO_MODE_ENABLED",
        lifecycle="deprecated",
        remove_by="1.0.0",
        lifecycle_note="Legacy 0.5.x OCR-debug Studio surface; scheduled for removal in 1.0.0.",
    ),
    # REMOVE BY 1.0.0: 0.6.x surface transition toggle; RAG pipeline becomes unconditional
    "rag.pipeline": FlagSpec(
        key="rag.pipeline",
        default=True,
        description="Expose the document-centric RAG ingestion and workspace surface.",
        legacy_env_var="RAG_PIPELINE_ENABLED",
        lifecycle="deprecated",
        remove_by="1.0.0",
        lifecycle_note="0.6.x surface transition toggle; RAG pipeline becomes unconditional in 1.0.0.",
    ),
    # REMOVE BY 1.0.0: legacy Inspect mode toggle (0 runtime consumers outside plumbing)
    "rag.inspect": FlagSpec(
        key="rag.inspect",
        default=True,
        description="Enable the Inspect mode inside the document workspace.",
        preconditions=(FlagPrecondition("rag.pipeline", True),),
        legacy_env_var="INSPECT_MODE_ENABLED",
        lifecycle="deprecated",
        remove_by="1.0.0",
        lifecycle_note="Legacy 0.6.0 mode toggle with 0 runtime consumers; remove in 1.0.0.",
    ),
    # REMOVE BY 1.0.0: legacy Linked mode toggle (0 runtime consumers outside plumbing)
    "rag.linked": FlagSpec(
        key="rag.linked",
        default=True,
        description="Enable the Linked chunks and preview mode inside the document workspace.",
        preconditions=(FlagPrecondition("rag.pipeline", True),),
        legacy_env_var="LINKED_MODE_ENABLED",
        lifecycle="deprecated",
        remove_by="1.0.0",
        lifecycle_note="Legacy 0.6.0 mode toggle with 0 runtime consumers; remove in 1.0.0.",
    ),
    "analysis.editor": FlagSpec(
        key="analysis.editor",
        default=True,
        description="Enable interactive analysis editing on Inspect results.",
        preconditions=(FlagPrecondition("rag.inspect", True),),
        legacy_env_var="ANALYSIS_EDITOR_ENABLED",
    ),
    "ask.surface": FlagSpec(
        key="ask.surface",
        default=False,
        description="Expose the Ask surface in the document workspace and admin settings.",
        legacy_env_var="ASK_MODE",
    ),
    "ask.reasoning": FlagSpec(
        key="ask.reasoning",
        default=True,
        description="Allow live document reasoning queries when the reasoning runner is wired.",
        preconditions=(FlagPrecondition("ask.surface", True),),
        required_capability="reasoning_runner",
    ),
    "mcp.server": FlagSpec(
        key="mcp.server",
        default=True,
        description="Enable the read-only MCP document server surface.",
        legacy_env_var="MCP_ENABLED",
    ),
    "mcp.apps": FlagSpec(
        key="mcp.apps",
        default=True,
        description="Publish interactive MCP Apps UI cards alongside text responses.",
        preconditions=(FlagPrecondition("mcp.server", True),),
        legacy_env_var="MCP_APPS_ENABLED",
    ),
    "mcp.citation_card": FlagSpec(
        key="mcp.citation_card",
        default=False,
        description="Expose the standalone show_citation MCP Apps card tool.",
        preconditions=(FlagPrecondition("mcp.apps", True),),
        legacy_env_var="MCP_CITATION_CARD",
    ),
    "chunking.enabled": FlagSpec(
        key="chunking.enabled",
        default=True,
        description="Enable document chunking and re-chunking operations.",
        preconditions=(FlagPrecondition("rag.pipeline", True),),
        legacy_env_var="CHUNKING_ENABLED",
    ),
    "ingestion.enabled": FlagSpec(
        key="ingestion.enabled",
        default=True,
        description="Enable vector and graph store ingestion pushes when ingestion infrastructure is wired.",
        preconditions=(FlagPrecondition("chunking.enabled", True),),
        required_capability="ingestion",
        legacy_env_var="INGESTION_ENABLED",
    ),
    "graph.view": FlagSpec(
        key="graph.view",
        default=True,
        description="Enable the Neo4j document structure graph view when a graph reader is wired.",
        preconditions=(FlagPrecondition("rag.pipeline", True),),
        required_capability="graph",
        legacy_env_var="GRAPH_VIEW_ENABLED",
    ),
    "analysis.json_import": FlagSpec(
        key="analysis.json_import",
        default=True,
        description="Allow importing pre-computed Docling JSON analyses via POST /api/analyses/import.",
        legacy_env_var="ANALYSIS_IMPORT_ENABLED",
    ),
    # REMOVE BY 1.0.0: legacy clipboard paste switch (0 runtime consumers outside plumbing)
    "documents.paste_image": FlagSpec(
        key="documents.paste_image",
        default=True,
        description="Allow clipboard image paste uploads in the workspace.",
        legacy_env_var="PASTE_IMAGE_ENABLED",
        lifecycle="deprecated",
        remove_by="1.0.0",
        lifecycle_note="Unwired legacy upload toggle with 0 runtime consumers; remove in 1.0.0.",
    ),
    "admin.config_write": FlagSpec(
        key="admin.config_write",
        default=True,
        description="Allow mutating runtime reasoning and MCP configuration via /api/config/*.",
        legacy_env_var="ADMIN_CONFIG_WRITE_ENABLED",
    ),
    "ui.disclaimer_banner": FlagSpec(
        key="ui.disclaimer_banner",
        default=False,
        description="Display the shared-instance or trial disclaimer banner in the UI.",
        legacy_env_var="DISCLAIMER_BANNER_ENABLED",
    ),
    "limits.max_file_size_mb": FlagSpec(
        key="limits.max_file_size_mb",
        default=50,
        description="Maximum PDF upload file size in megabytes (0 = unlimited).",
        legacy_env_var="MAX_FILE_SIZE_MB",
    ),
    "limits.max_page_count": FlagSpec(
        key="limits.max_page_count",
        default=0,
        description="Maximum allowed PDF page count on upload (0 = unlimited).",
        legacy_env_var="MAX_PAGE_COUNT",
    ),
    "limits.max_paste_image_mb": FlagSpec(
        key="limits.max_paste_image_mb",
        default=10,
        description="Maximum clipboard-pasted image size in megabytes (0 = unlimited).",
        legacy_env_var="MAX_PASTE_IMAGE_SIZE_MB",
    ),
    "limits.rate_limit_rpm": FlagSpec(
        key="limits.rate_limit_rpm",
        default=100,
        description="Maximum API requests per minute per caller/tenant (0 = disabled).",
        legacy_env_var="RATE_LIMIT_RPM",
    ),
    "conversion.default_table_mode": FlagSpec(
        key="conversion.default_table_mode",
        default="accurate",
        description="Default Docling table extraction mode ('accurate' or 'fast').",
        legacy_env_var="DEFAULT_TABLE_MODE",
    ),
    "conversion.batch_page_size": FlagSpec(
        key="conversion.batch_page_size",
        default=0,
        description="Pages per conversion batch for memory-bounded processing (0 = disabled).",
        legacy_env_var="BATCH_PAGE_SIZE",
    ),
    "ask.max_iterations": FlagSpec(
        key="ask.max_iterations",
        default=5,
        description="Maximum agentic RAG reasoning loop iterations per Ask query.",
        legacy_env_var="REASONING_MAX_ITERATIONS",
    ),
    "integrations.google_drive": FlagSpec(
        key="integrations.google_drive",
        default=False,
        description="Google Drive folder tree browsing, sister .docling.json pairing, and zero-copy analysis view",
        preconditions=(FlagPrecondition("rag.pipeline", True),),
        required_capability="google_drive",
        legacy_env_var="GOOGLE_DRIVE_ENABLED",
    ),
    # REMOVE BY 1.0.0: temporary 0.7.3 separated vs 0.7.4 unified transition bridge
    "ui.docs_strategy": FlagSpec(
        key="ui.docs_strategy",
        default="unified",
        description=("Active Documents/Analyses UI layout strategy ('unified' or 'separated')."),
        preconditions=(FlagPrecondition("rag.pipeline", True),),
        legacy_env_var="DOCS_UI_STRATEGY",
        lifecycle="migration",
        remove_by="1.0.0",
        lifecycle_note="Transition bridge between 0.7.3 separated and 0.7.4 unified layouts; remove in 1.0.0.",
    ),
}


def validate_flag_catalog(specs: Mapping[str, FlagSpec]) -> tuple[str, ...]:
    """Validate precondition references, value types, and acyclicity.

    Returns the flag keys in topological order (every ancestor precedes its
    descendants). Raises `ValueError` on mismatched spec keys, unknown parent
    flags, strict type mismatches (`bool` vs `int` included), or dependency
    cycles.
    """
    for key, spec in specs.items():
        if key != spec.key:
            raise ValueError(f"Catalog key '{key}' does not match FlagSpec.key '{spec.key}'")
        for pre in spec.preconditions:
            if pre.flag not in specs:
                raise ValueError(f"Flag '{key}' precondition references unknown flag '{pre.flag}'")
            parent_default = specs[pre.flag].default
            if type(pre.equals) is not type(parent_default):
                raise ValueError(
                    f"Flag '{key}' precondition on '{pre.flag}' expects "
                    f"{type(pre.equals).__name__}, got parent default of type "
                    f"{type(parent_default).__name__}"
                )

    # 0 = unvisited, 1 = visiting (on active DFS stack), 2 = visited
    state: dict[str, int] = {}
    stack: list[str] = []
    ordered: list[str] = []

    def _visit(key: str) -> None:
        current = state.get(key, 0)
        if current == 2:
            return
        if current == 1:
            cycle_start = stack.index(key)
            cycle_path = " -> ".join([*stack[cycle_start:], key])
            raise ValueError(f"Cycle detected in flag preconditions: {cycle_path}")

        state[key] = 1
        stack.append(key)
        for pre in specs[key].preconditions:
            _visit(pre.flag)
        stack.pop()
        state[key] = 2
        ordered.append(key)

    for flag_key in specs:
        if state.get(flag_key, 0) == 0:
            _visit(flag_key)

    return tuple(ordered)


@dataclass(frozen=True)
class FlagOverride:
    """Persisted runtime feature-flag override scoped to global, org, or org+user."""

    scope_type: FlagOverrideScope
    org_id: str
    user_id: str
    flag_key: str
    value: FlagValue
    updated_by: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        if self.scope_type == "global":
            if self.org_id or self.user_id:
                raise ValueError("Global flag override must have empty org_id and user_id")
        elif self.scope_type == "org":
            if not self.org_id or self.user_id:
                raise ValueError("Org flag override requires org_id and empty user_id")
        elif self.scope_type == "user":
            if not self.org_id or not self.user_id:
                raise ValueError("User flag override requires both org_id and user_id")
        else:
            raise ValueError(f"Unsupported scope_type '{self.scope_type}'")


@dataclass(frozen=True)
class FlagValueConstraints:
    """Optional domain bounds or enum options for typed non-boolean flags."""

    allowed_values: tuple[str, ...] | None = None
    min_value: int | float | None = None
    max_value: int | float | None = None


_FLAG_CONSTRAINTS: dict[str, FlagValueConstraints] = {
    "conversion.default_table_mode": FlagValueConstraints(allowed_values=("accurate", "fast")),
    "ui.docs_strategy": FlagValueConstraints(allowed_values=DOCS_UI_STRATEGIES),
    "ask.max_iterations": FlagValueConstraints(
        min_value=MAX_ITERATIONS_MIN,
        max_value=MAX_ITERATIONS_MAX,
    ),
    "limits.max_file_size_mb": FlagValueConstraints(min_value=0),
    "limits.max_page_count": FlagValueConstraints(min_value=0),
    "limits.max_paste_image_mb": FlagValueConstraints(min_value=0),
    "limits.rate_limit_rpm": FlagValueConstraints(min_value=0),
    "conversion.batch_page_size": FlagValueConstraints(min_value=0),
}


def flag_value_type_name(value: FlagValue) -> FlagValueTypeName:
    """Return the canonical wire type name for a `FlagValue` scalar."""
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "integer"
    if type(value) is str:
        return "string"
    if type(value) is float:
        return "float"
    raise TypeError(f"Unsupported FlagValue type: {type(value).__name__}")


def get_flag_constraints(spec: FlagSpec) -> FlagValueConstraints:
    """Return value constraints registered for `spec`, if any."""
    return _FLAG_CONSTRAINTS.get(spec.key, FlagValueConstraints())


def validate_flag_override_value(spec: FlagSpec, value: object) -> FlagValue:
    """Validate that `value` strictly matches `spec.default` type and domain bounds."""
    if type(value) is not type(spec.default):
        raise ValueError(
            f"Flag '{spec.key}' expects {flag_value_type_name(spec.default)}, "
            f"got {type(value).__name__}"
        )

    constraints = get_flag_constraints(spec)
    if type(value) is str:
        if constraints.allowed_values is not None and value not in constraints.allowed_values:
            allowed = ", ".join(repr(v) for v in constraints.allowed_values)
            raise ValueError(f"Flag '{spec.key}' must be one of {allowed} (got {value!r})")
        return value

    if type(value) in (int, float):
        numeric = value
        assert isinstance(numeric, (int, float)) and not isinstance(numeric, bool)
        if constraints.min_value is not None and numeric < constraints.min_value:
            raise ValueError(
                f"Flag '{spec.key}' must be >= {constraints.min_value} (got {numeric})"
            )
        if constraints.max_value is not None and numeric > constraints.max_value:
            raise ValueError(
                f"Flag '{spec.key}' must be <= {constraints.max_value} (got {numeric})"
            )
        return numeric

    assert isinstance(value, bool)
    return value
