import { computed, type ComputedRef } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { ROUTES } from '@/shared/routing/names'
import { useFeatureFlagStore } from './store'

export type BuiltinDocsUiStrategyKey = 'separated' | 'unified'
export type DocsUiStrategyKey = BuiltinDocsUiStrategyKey | (string & {})

export interface AnalysisBackLink {
  to: RouteLocationRaw
  labelKey: string
  customLabel?: string
}

export interface AnalysisBackTargetInput {
  documentId: string
  documentFilename?: string | null
}

/**
 * Strategy contract encapsulating all layout & navigation differences across
 * UI generations so Vue components never branch on raw feature-flag keys.
 */
export interface DocsUiStrategy {
  readonly id: DocsUiStrategyKey
  readonly showSidebarAnalysesTab: boolean
  readonly showLibraryRowAnalysisActions: boolean
  readonly showLibraryRowImportAction: boolean
  readonly showWorkspaceAnalysisToolbar: boolean
  readonly showWorkspaceImportAction: boolean
  resolveAnalysisBackLink(analysis: AnalysisBackTargetInput): AnalysisBackLink
}

/**
 * Baseline 0.7.3 strategy (`"separated"`): separate `Documents` and `Analyses`
 * sidebar tabs, inline analysis launch/import actions on `/docs` rows, and
 * minimal `/docs/:id` header.
 */
export class SeparatedDocsUiStrategy implements DocsUiStrategy {
  readonly id: DocsUiStrategyKey = 'separated'
  readonly showSidebarAnalysesTab: boolean = true
  readonly showLibraryRowAnalysisActions: boolean = true
  readonly showLibraryRowImportAction: boolean = true
  readonly showWorkspaceAnalysisToolbar: boolean = false
  readonly showWorkspaceImportAction: boolean = false

  resolveAnalysisBackLink(_analysis: AnalysisBackTargetInput): AnalysisBackLink {
    return {
      to: { name: ROUTES.ANALYSIS_LIBRARY },
      labelKey: 'analyses.title',
    }
  }
}

/**
 * 0.7.4 Unified strategy (`"unified"`): inherits baseline defaults from
 * `SeparatedDocsUiStrategy` and overrides only the delta that consolidates
 * analyses into `/docs/:id`.
 */
export class UnifiedDocsUiStrategy extends SeparatedDocsUiStrategy {
  override readonly id: DocsUiStrategyKey = 'unified'
  override readonly showSidebarAnalysesTab: boolean = false
  override readonly showLibraryRowAnalysisActions: boolean = false
  override readonly showLibraryRowImportAction: boolean = false
  override readonly showWorkspaceAnalysisToolbar: boolean = true
  override readonly showWorkspaceImportAction: boolean = true

  override resolveAnalysisBackLink(analysis: AnalysisBackTargetInput): AnalysisBackLink {
    return {
      to: { name: ROUTES.DOC_WORKSPACE, params: { id: analysis.documentId } },
      labelKey: 'docs.title',
      customLabel: analysis.documentFilename || undefined,
    }
  }
}

/**
 * Abstract Decorator base forwarding all `DocsUiStrategy` members to an inner
 * strategy so cross-cutting tenant/capability rules compose orthogonally.
 */
export abstract class DocsUiStrategyDecorator implements DocsUiStrategy {
  constructor(protected readonly inner: DocsUiStrategy) {}

  get id(): DocsUiStrategyKey {
    return this.inner.id
  }

  get showSidebarAnalysesTab(): boolean {
    return this.inner.showSidebarAnalysesTab
  }

  get showLibraryRowAnalysisActions(): boolean {
    return this.inner.showLibraryRowAnalysisActions
  }

  get showLibraryRowImportAction(): boolean {
    return this.inner.showLibraryRowImportAction
  }

  get showWorkspaceAnalysisToolbar(): boolean {
    return this.inner.showWorkspaceAnalysisToolbar
  }

  get showWorkspaceImportAction(): boolean {
    return this.inner.showWorkspaceImportAction
  }

  resolveAnalysisBackLink(analysis: AnalysisBackTargetInput): AnalysisBackLink {
    return this.inner.resolveAnalysisBackLink(analysis)
  }
}

/**
 * Concrete Decorator applying tenant capability flags (e.g. `analyses.json_import`)
 * on top of whichever UI generation strategy is active.
 */
export class CapabilityDocsUiDecorator extends DocsUiStrategyDecorator {
  constructor(
    inner: DocsUiStrategy,
    private readonly capabilities: { canImportAnalysisJson: boolean },
  ) {
    super(inner)
  }

  override get showLibraryRowImportAction(): boolean {
    return this.inner.showLibraryRowImportAction && this.capabilities.canImportAnalysisJson
  }

  override get showWorkspaceImportAction(): boolean {
    return this.inner.showWorkspaceImportAction && this.capabilities.canImportAnalysisJson
  }
}

export type DocsUiStrategyFactory = () => DocsUiStrategy

const strategyRegistry = new Map<string, DocsUiStrategyFactory>([
  ['separated', () => new SeparatedDocsUiStrategy()],
  ['unified', () => new UnifiedDocsUiStrategy()],
])

/**
 * Register a new UI strategy variant (e.g. `'compact'`, `'v0.8'`) so OpenFeature
 * `ui.docs_strategy` can select it without modifying existing strategies or Vue pages.
 */
export function registerDocsUiStrategy(
  key: DocsUiStrategyKey,
  factory: DocsUiStrategyFactory,
): () => void {
  const normalized = key.trim()
  if (!normalized) {
    throw new Error('DocsUiStrategy key must not be empty')
  }
  strategyRegistry.set(normalized, factory)
  return () => {
    strategyRegistry.delete(normalized)
  }
}

export function listRegisteredDocsUiStrategies(): string[] {
  return [...strategyRegistry.keys()]
}

export interface ResolveDocsUiStrategyOptions {
  strategyKey: DocsUiStrategyKey
  canImportAnalysisJson?: boolean
}

export function resolveDocsUiStrategy(options: ResolveDocsUiStrategyOptions): DocsUiStrategy {
  const factory = strategyRegistry.get(options.strategyKey.trim())
  const base: DocsUiStrategy = factory ? factory() : new UnifiedDocsUiStrategy()

  return new CapabilityDocsUiDecorator(base, {
    canImportAnalysisJson: options.canImportAnalysisJson ?? true,
  })
}

/**
 * Reactive composable returning the active `DocsUiStrategy` selected by OpenFeature
 * `ui.docs_strategy` (`useFeatureFlagStore().docsStrategy`) and decorated with
 * tenant capability rules.
 */
export function useDocsUiStrategy(): ComputedRef<DocsUiStrategy> {
  const flagStore = useFeatureFlagStore()
  return computed(() =>
    resolveDocsUiStrategy({
      strategyKey: flagStore.docsStrategy,
      canImportAnalysisJson: flagStore.loaded ? flagStore.isEnabled('analysisJsonImport') : true,
    }),
  )
}
