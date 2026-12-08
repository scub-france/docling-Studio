# Design: OpenFeature Precondition Flag DAG, OFREP v1 & Lifecycle Governance

- **Track:** C1 (`feat/openfeature-dag-core`, extracted from `#409` + `#415`)
- **Status:** Implemented (Backend OpenFeature Core; OIDC & per-route enforcement follow in Tracks B1 & C2)
- **Impacted layers:**
  - **Backend:** `domain/feature_flags.py` · `domain/ports.py` · `infra/feature_flags/` · `services/feature_flag_service.py` · `services/graph_service.py` · `api/flags.py` · `api/deps.py` · `api/schemas.py` · `api/state.py` · `bootstrap/`
  - **Tooling:** `scripts/flag_blast_radius.py`

---

## 1. Overview & Goals

Docling Studio is evolving from static boot-time environment booleans on `/api/health` to an OpenFeature-backed flag and quota engine:

1. **OpenFeature + OFREP v1 flag & quota evaluation** backed by a declarative 24-flag catalog (`FLAG_CATALOG`: 17 boolean switches, 6 `int` quotas/budgets, and 1 `str` conversion default) with an acyclic precondition DAG (`validate_flag_catalog`) and live runtime capability gating (`reasoning_runner`, `ingestion`, `graph`).
2. **Lifecycle governance & blast-radius tracking**, tagging every flag with `lifecycle` (`permanent | migration | deprecated`), `remove_by`, and `lifecycle_note`, normalizing `analyses.json_import` -> `analysis.json_import` (with backward-compatible alias mapping in `EnvAndRuleProvider`), and freezing deprecated 1.0.0 flags against new runtime call sites via `scan_flag_blast_radius`.
3. **Hexagonal isolation**: `openfeature-sdk` is strictly confined to `infra/feature_flags/` behind `domain.ports.RawFlagEvaluator`, enforced by AST checks in `tests/test_architecture.py`.

---

## 2. Hexagonal Domain Model

### 2.1 Feature Flags, Precondition DAG & Lifecycle (`document-parser/domain/feature_flags.py`)

| Symbol | Kind | Purpose |
|---|---|---|
| `FlagValue` | `bool \| str \| int \| float` | Supported scalar OpenFeature values. |
| `FlagLifecycle` | `Literal["permanent", "migration", "deprecated"]` | Governance stage for flag retirement tracking. |
| `FlagEvaluationContext` | `@dataclass(frozen=True)` | Tenant-keyed evaluation context (`targeting_key="org:<org_id>"`, `org_id`, `user_id`, sorted `roles`, `deployment_mode`, `attributes`). |
| `FlagPrecondition` | `@dataclass(frozen=True)` | Prerequisite (`flag: str`, `equals: FlagValue = True`). |
| `FlagSpec` | `@dataclass(frozen=True)` | Flag metadata (`key`, `default`, `description`, `preconditions`, `required_capability`, `legacy_env_var`, `lifecycle`, `remove_by`, `lifecycle_note`). |
| `FlagBlastRadius` | `@dataclass(frozen=True)` | Per-flag scan breakdown across `consumer_files`, `plumbing_files`, and `test_files`. |
| `FlagResolution` | `@dataclass(frozen=True)` | Resolved value + provenance (`key`, `value`, `reason`, `variant`, `blocked_by`, `error_code`, `metadata`). |
| `canonical_flag_key(key)` | `(str) -> str` | Maps legacy aliases (`analyses.json_import` -> `analysis.json_import`) onto canonical catalog keys. |
| `validate_flag_catalog(specs)` | `(Mapping[str, FlagSpec]) -> tuple[str, ...]` | Verifies key consistency, parent existence, exact `type(a) is type(b)` compatibility, and acyclicity; returns topological order (ancestors before descendants). |

### 2.2 Canonical 24-Flag Catalog & Precondition DAG

```mermaid
flowchart TD
    studio["studio.mode (default: false, deprecated)"]
    rag["rag.pipeline (default: true, deprecated)"]
    inspect["rag.inspect (default: true, deprecated)"]
    linked["rag.linked (default: true, deprecated)"]
    editor["analysis.editor (default: true)"]
    chunking["chunking.enabled (default: true)"]
    ingestion["ingestion.enabled (default: true, capability: ingestion)"]
    graph["graph.view (default: true, capability: graph)"]
    ask["ask.surface (default: false)"]
    reasoning["ask.reasoning (default: true, capability: reasoning_runner)"]
    mcp["mcp.server (default: true)"]
    apps["mcp.apps (default: true)"]
    citation["mcp.citation_card (default: false)"]

    rag -->|true| inspect
    rag -->|true| linked
    inspect -->|true| editor
    rag -->|true| chunking
    chunking -->|true| ingestion
    rag -->|true| graph
    ask -->|true| reasoning
    mcp -->|true| apps
    apps -->|true| citation
```

| Key | Type & Default | Preconditions | Required Capability | Lifecycle | Legacy Env Var |
|---|---|---|---|---|---|
| `studio.mode` | `bool` (`false`) | — | — | `deprecated` (`1.0.0`) | `STUDIO_MODE_ENABLED` |
| `rag.pipeline` | `bool` (`true`) | — | — | `deprecated` (`1.0.0`) | `RAG_PIPELINE_ENABLED` |
| `rag.inspect` | `bool` (`true`) | `rag.pipeline == true` | — | `deprecated` (`1.0.0`) | `INSPECT_MODE_ENABLED` |
| `rag.linked` | `bool` (`true`) | `rag.pipeline == true` | — | `deprecated` (`1.0.0`) | `LINKED_MODE_ENABLED` |
| `analysis.editor` | `bool` (`true`) | `rag.inspect == true` | — | `permanent` | `ANALYSIS_EDITOR_ENABLED` |
| `ask.surface` | `bool` (`false`) | — | — | `permanent` | `ASK_MODE` |
| `ask.reasoning` | `bool` (`true`) | `ask.surface == true` | `reasoning_runner` | `permanent` | — |
| `mcp.server` | `bool` (`true`) | — | — | `permanent` | `MCP_ENABLED` |
| `mcp.apps` | `bool` (`true`) | `mcp.server == true` | — | `permanent` | `MCP_APPS_ENABLED` |
| `mcp.citation_card` | `bool` (`false`) | `mcp.apps == true` | — | `permanent` | `MCP_CITATION_CARD` |
| `chunking.enabled` | `bool` (`true`) | `rag.pipeline == true` | — | `permanent` | `CHUNKING_ENABLED` |
| `ingestion.enabled` | `bool` (`true`) | `chunking.enabled == true` | `ingestion` | `permanent` | `INGESTION_ENABLED` |
| `graph.view` | `bool` (`true`) | `rag.pipeline == true` | `graph` | `permanent` | `GRAPH_VIEW_ENABLED` |
| `analysis.json_import` | `bool` (`true`) | — | — | `permanent` | `ANALYSIS_IMPORT_ENABLED` |
| `documents.paste_image` | `bool` (`true`) | — | — | `deprecated` (`1.0.0`) | `PASTE_IMAGE_ENABLED` |
| `admin.config_write` | `bool` (`true`; `false` on `huggingface`) | — | — | `permanent` | `ADMIN_CONFIG_WRITE_ENABLED` |
| `ui.disclaimer_banner` | `bool` (`false`; `true` on `huggingface`) | — | — | `permanent` | `DISCLAIMER_BANNER_ENABLED` |
| `limits.max_file_size_mb` | `int` (`50`) | — | — | `permanent` | `MAX_FILE_SIZE_MB` |
| `limits.max_page_count` | `int` (`0`) | — | — | `permanent` | `MAX_PAGE_COUNT` |
| `limits.max_paste_image_mb` | `int` (`10`) | — | — | `permanent` | `MAX_PASTE_IMAGE_SIZE_MB` |
| `limits.rate_limit_rpm` | `int` (`100`) | — | — | `permanent` | `RATE_LIMIT_RPM` |
| `conversion.default_table_mode` | `str` (`"accurate"`) | — | — | `permanent` | `DEFAULT_TABLE_MODE` |
| `conversion.batch_page_size` | `int` (`0`) | — | — | `permanent` | `BATCH_PAGE_SIZE` |
| `ask.max_iterations` | `int` (`5`) | — | — | `permanent` | `REASONING_MAX_ITERATIONS` |

**Evaluation semantics (topological pass):**
1. Flags are evaluated in the ancestor-first order returned by `validate_flag_catalog(FLAG_CATALOG)`.
2. Before calling `RawFlagEvaluator.evaluate(spec, ctx)`, each `pre` in `spec.preconditions` is checked against the already-resolved ancestor value (`type(actual) is type(pre.equals) and actual == pre.equals`). If any precondition is unmet, the flag short-circuits to its disabled fallback (`False` for booleans, else `spec.default`) with `reason="PRECONDITION_FAILED"` and `blocked_by=pre.flag` (mirrored in `metadata={"blockedBy": pre.flag}`).
3. If `spec.required_capability` is set (`reasoning_runner`, `ingestion`, or `graph`) and the live `AppStateBuilder._probe_capabilities()` reports it unavailable, an otherwise-enabled flag resolves to its fallback with `reason="CAPABILITY_UNAVAILABLE"` and `blocked_by=spec.required_capability`.
4. Otherwise, `RawFlagEvaluator.evaluate(spec, ctx)` delegates to `EnvAndRuleProvider` (seeded from all 24 `Settings`-derived bootstrap defaults via `env_defaults_from_settings(settings)` plus JSON targeting/rollout rules).

### 2.3 Hexagonal Port (`document-parser/domain/ports.py`)

```python
@runtime_checkable
class RawFlagEvaluator(Protocol):
    def evaluate(self, spec: FlagSpec, ctx: FlagEvaluationContext) -> FlagResolution: ...
```

---

## 3. OpenFeature Remote Evaluation Protocol (`/api/ofrep/v1/evaluate/*`)

- **Security invariant:** Client-supplied `context` in the OFREP request body is **never** trusted for `targetingKey`, `org_id`, `user_id`, `roles`, or `deployment_mode`. Reserved identity keys are stripped before merging non-reserved scalar client attributes onto the server-verified `FlagEvaluationContext` (`FlagContextDep`). Once Track B1 lands, Track C2 will derive `FlagContextDep` from the verified `Principal`.

### 3.1 Bulk Evaluation — `POST /api/ofrep/v1/evaluate/flags`

**Request Body (optional JSON):**
```json
{
  "context": {
    "clientChannel": "canary"
  }
}
```

**Response `200 OK`:**
```json
{
  "flags": [
    {
      "key": "studio.mode",
      "value": false,
      "reason": "STATIC",
      "variant": "false",
      "metadata": {}
    },
    {
      "key": "analysis.editor",
      "value": false,
      "reason": "PRECONDITION_FAILED",
      "variant": "false",
      "metadata": {
        "blockedBy": "rag.inspect"
      }
    }
  ]
}
```

### 3.2 Single-Flag Evaluation — `POST /api/ofrep/v1/evaluate/flags/{key}`

- **Response `200 OK`**: returns `OfrepFlagEvaluationResponse` (`key`, `value`, `reason`, `variant`, `metadata`).
- **Response `404 Not Found`** (unknown flag key): `{"key": "<key>", "errorCode": "FLAG_NOT_FOUND", "errorDetails": "Unknown feature flag '<key>'"}`.
- **Response `400 Bad Request`** (malformed JSON or non-object `context`): `{"errorCode": "PARSE_ERROR", "errorDetails": "..."}`.

---

## 4. Lifecycle Governance & Blast-Radius Scanner

- `infra/feature_flags/blast_radius.py` (`scan_flag_blast_radius`) scans `document-parser/` and `frontend/src/` for canonical OFREP keys, frontend camelCase/hook aliases, and `legacy_env_var` tokens, partitioning matched files into `consumer`, `plumbing`, and `test`.
- `scripts/flag_blast_radius.py` prints either a table (`--lifecycle permanent|migration|deprecated`) or structured JSON (`--json`).
- `tests/test_flag_blast_radius.py` enforces an explicit allowlist on `lifecycle == "deprecated"` flags so deprecated 1.0.0 flags cannot silently gain new runtime consumers.
