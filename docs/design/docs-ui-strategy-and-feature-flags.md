# Design: Polymorphic UI Version Strategies, Decorators & OpenFeature Flag Integration

- **Status:** Implemented (`0.7.4`)
- **Impacted layers:**
  - **Backend:** `domain/feature_flags.py` · `infra/settings.py` · `infra/feature_flags/rule_provider.py`
  - **Frontend:** `features/feature-flags/docsUiStrategy.ts` · `features/analysis/library.ts` · `features/analysis/ui/DocumentAnalysisPickerModal.vue` · `shared/ui/AppSidebar.vue` · `pages/DocsLibraryPage.vue` · `pages/DocWorkspacePage.vue` · `pages/AnalysisDetailPage.vue` · `pages/AnalysisLibraryPage.vue`
- **Patterns applied:** Strategy · Subclass Delta Inheritance · Decorator · Reactive Factory · Pure Domain Library

---

## 1. Context & Problem

As Docling Studio transitions from the **`0.7.3` separated layout** (distinct `Documents` and `Analyses` sidebar tabs, per-row launch/import icons on `/docs`) to the **`0.7.4` unified layout** (single `Documents` entry point, `Google Drive` directly below it, and an integrated analysis selector/launcher inside `/docs/:id`), operators and tenants need to switch cleanly between both generations at runtime via OpenFeature (`ui.unified_docs_view`).

Scattering raw flag checks (`v-if="!flagStore.isEnabled('unifiedDocsView') && flagStore.isEnabled('analysisJsonImport')"`) across `.vue` templates creates three maintenance hazards:

1. **Flag-key sprawl:** Every new UI generation (`0.8.x`) or multi-variant rollout forces edits across `AppSidebar.vue`, `DocsLibraryPage.vue`, `DocWorkspacePage.vue`, and `AnalysisDetailPage.vue`.
2. **Combinatorial branching ($M \times 2^K$):** Combining $M$ UI layout versions with $K$ cross-cutting tenant capability flags (e.g., `analyses.json_import`) multiplies template `v-if` permutations.
3. **Logic duplication across `.vue` files:** Sorting, filtering, grouping, and formatting analysis summaries inside SFC `<script setup>` blocks risks behavioral drift between `/analyses` and `/docs/:id`.

---

## 2. Class & Module Hierarchy

```mermaid
classDiagram
    direction TB

    class DocsUiStrategy {
        <<interface>>
        +id: DocsUiVersionId
        +showSidebarAnalysesTab: boolean
        +showLibraryRowAnalysisActions: boolean
        +showLibraryRowImportAction: boolean
        +showWorkspaceAnalysisToolbar: boolean
        +showWorkspaceImportAction: boolean
        +resolveAnalysisBackLink(analysis) AnalysisBackLink
    }

    class SeparatedDocsUiStrategy {
        +id = "separated-0.7.3"
        +showSidebarAnalysesTab = true
        +showLibraryRowAnalysisActions = true
        +showLibraryRowImportAction = true
        +showWorkspaceAnalysisToolbar = false
        +showWorkspaceImportAction = false
        +resolveAnalysisBackLink(analysis) "-> /analyses"
    }

    class UnifiedDocsUiStrategy {
        +id = "unified-0.7.4"
        +showSidebarAnalysesTab = false
        +showLibraryRowAnalysisActions = false
        +showLibraryRowImportAction = false
        +showWorkspaceAnalysisToolbar = true
        +showWorkspaceImportAction = true
        +resolveAnalysisBackLink(analysis) "-> /docs/:documentId"
    }

    class DocsUiStrategyDecorator {
        <<abstract>>
        #inner: DocsUiStrategy
        +id: DocsUiVersionId
        +showSidebarAnalysesTab: boolean
        +showLibraryRowAnalysisActions: boolean
        +showLibraryRowImportAction: boolean
        +showWorkspaceAnalysisToolbar: boolean
        +showWorkspaceImportAction: boolean
        +resolveAnalysisBackLink(analysis) AnalysisBackLink
    }

    class CapabilityDocsUiDecorator {
        -capabilities: canImportAnalysisJson
        +showLibraryRowImportAction: inner && canImportAnalysisJson
        +showWorkspaceImportAction: inner && canImportAnalysisJson
    }

    DocsUiStrategy <|.. SeparatedDocsUiStrategy : implements
    SeparatedDocsUiStrategy <|-- UnifiedDocsUiStrategy : extends (delta override)
    DocsUiStrategy <|.. DocsUiStrategyDecorator : implements
    DocsUiStrategyDecorator o-- DocsUiStrategy : wraps (inner)
    DocsUiStrategyDecorator <|-- CapabilityDocsUiDecorator : extends
```

---

## 3. End-to-End OpenFeature → UI Strategy Pipeline

```mermaid
flowchart LR
    subgraph Backend["Backend OpenFeature Catalog & Precondition DAG"]
        RP["rag.pipeline (root)"]
        UD["ui.unified_docs_view (default: true)"]
        JI["analyses.json_import (default: true)"]
        GD["integrations.google_drive"]
        RP --> UD
        RP --> GD
    end

    subgraph FrontendStore["Frontend OpenFeature Layer"]
        OFREP["POST /api/ofrep/v1/evaluate/flags"]
        FFS["useFeatureFlagStore (Pinia)"]
        RES["resolveDocsUiStrategy() / useDocsUiStrategy()"]
    end

    subgraph Views["Decoupled Vue Components (Zero Raw Flag Checks)"]
        SB["AppSidebar.vue"]
        DL["DocsLibraryPage.vue"]
        DW["DocWorkspacePage.vue"]
        AD["AnalysisDetailPage.vue"]
    end

    subgraph SharedLib["Pure Plain-TS Domain Library"]
        LIB["features/analysis/library.ts"]
    end

    UD --> OFREP
    JI --> OFREP
    GD --> OFREP
    OFREP --> FFS --> RES
    RES --> SB
    RES --> DL
    RES --> DW
    RES --> AD
    LIB --> DW
    LIB --> AL["AnalysisLibraryPage.vue (/analyses)"]
```

---

## 4. Design Patterns Applied

| Pattern | Implementation | Role in the Architecture |
| --- | --- | --- |
| **Strategy** | `DocsUiStrategy` interface + `useDocsUiStrategy()` | Encapsulates an entire UI generation's layout & routing rules behind semantic getters and methods so Vue components never branch on raw flag keys. |
| **Subclass Delta Inheritance** | `UnifiedDocsUiStrategy extends SeparatedDocsUiStrategy` | Captures `0.7.3` as the concrete baseline and overrides **only** the `0.7.4` delta. A future `0.8.0` layout subclasses `UnifiedDocsUiStrategy` and overrides only what changes. |
| **Decorator** | `DocsUiStrategyDecorator` → `CapabilityDocsUiDecorator` | Wraps *any* active UI strategy to enforce cross-cutting tenant/entitlement flags (e.g., `analyses.json_import`) orthogonally without $2^N$ subclasses. |
| **Reactive Factory** | `resolveDocsUiStrategy()` + `useDocsUiStrategy()` | Bridges Pinia/OpenFeature state into an immutable `ComputedRef<DocsUiStrategy>` that updates live whenever flags reload or OIDC personas switch. |
| **Pure Domain Library** | `features/analysis/library.ts` | Extracts sorting, filtering, per-document grouping, status formatting, and `none \| direct \| picker` resolution out of `.vue` files so both `0.7.3` and `0.7.4` share identical domain logic. |

---

## 5. Why This Plays Nicely with OpenFeature Feature Flags

1. **Anti-Corruption Layer Against Flag Evolution:**
   Vue components depend on *semantic UI intent* (`uiStrategy.showWorkspaceAnalysisToolbar`, `uiStrategy.resolveAnalysisBackLink(analysis)`), never on wire flag names. If `ui.unified_docs_view` (boolean) later evolves into a multi-variant OpenFeature string flag (`ui.docs_layout = "separated" | "unified" | "compact"`), **only `resolveDocsUiStrategy()` changes** — zero `.vue` templates are touched.
2. **Synergy with the Backend Precondition DAG:**
   On the backend, `ui.unified_docs_view` declares `FlagPrecondition("rag.pipeline", True)` in `FLAG_CATALOG`. When `rag.pipeline` is disabled for an organization, OFREP automatically short-circuits `ui.unified_docs_view` to `False` with `reason = "PRECONDITION_FAILED"`, guaranteeing `useDocsUiStrategy()` never receives inconsistent flag states.
3. **Additive ($M + K$) Instead of Multiplicative ($M \times 2^K$) Complexity:**
   Product/version evolution (`0.7.3` → `0.7.4` → `0.8.0`) scales along the **Strategy subclass** axis ($M$), while per-tenant feature/quota entitlements (`analyses.json_import`, read-only locks, etc.) stack along the **Decorator** axis ($K$). Each flag has a single locus of responsibility.
4. **Zero-Reload Live Switching in `/feature-flags`:**
   Because `useFeatureFlagsAdminStore` triggers `featureFlagStore.reload()` after every SQLite override write and `useDocsUiStrategy()` is a reactive `computed`, toggling `ui.unified_docs_view` in `/feature-flags` swaps the strategy instance in-memory — instantaneously updating the sidebar, `/docs` rows, `/docs/:id` toolbar, and `/analyses/:id` back-links without reloading the browser.
5. **Trivial Unit Testing Without Mocking OFREP:**
   Component and strategy tests instantiate `new SeparatedDocsUiStrategy()`, `new UnifiedDocsUiStrategy()`, or `resolveDocsUiStrategy({ unifiedDocsView, canImportAnalysisJson })` directly as plain TypeScript objects, keeping unit tests fast and deterministic.
