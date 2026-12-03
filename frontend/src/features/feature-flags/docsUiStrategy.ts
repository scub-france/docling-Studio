import { computed, type ComputedRef } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { ROUTES } from '@/shared/routing/names'
import { useFeatureFlagStore } from './store'

export type DocsUiVersionId = 'separated-0.7.3' | 'unified-0.7.4'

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
  readonly id: DocsUiVersionId
  readonly showSidebarAnalysesTab: boolean
  readonly showLibraryRowAnalysisActions: boolean
  readonly showLibraryRowImportAction: boolean
  readonly showWorkspaceAnalysisToolbar: boolean
  readonly showWorkspaceImportAction: boolean
  resolveAnalysisBackLink(analysis: AnalysisBackTargetInput): AnalysisBackLink
}

/**
 * Baseline 0.7.3 strategy: separate `Documents` and `Analyses` sidebar tabs,
 * inline analysis launch/import actions on `/docs` rows, minimal `/docs/:id` header.
 */
export class SeparatedDocsUiStrategy implements DocsUiStrategy {
  readonly id: DocsUiVersionId = 'separated-0.7.3'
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
 * 0.7.4 Unified strategy: inherits baseline defaults from `SeparatedDocsUiStrategy`
 * and overrides only the delta that consolidates analyses into `/docs/:id`.
 */
export class UnifiedDocsUiStrategy extends SeparatedDocsUiStrategy {
  override readonly id: DocsUiVersionId = 'unified-0.7.4'
  override readonly showSidebarAnalysesTab = false
  override readonly showLibraryRowAnalysisActions = false
  override readonly showLibraryRowImportAction = false
  override readonly showWorkspaceAnalysisToolbar = true
  override readonly showWorkspaceImportAction = true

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

  get id(): DocsUiVersionId {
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

export interface ResolveDocsUiStrategyOptions {
  unifiedDocsView: boolean
  canImportAnalysisJson?: boolean
}

export function resolveDocsUiStrategy(options: ResolveDocsUiStrategyOptions): DocsUiStrategy {
  const base: DocsUiStrategy = options.unifiedDocsView
    ? new UnifiedDocsUiStrategy()
    : new SeparatedDocsUiStrategy()

  return new CapabilityDocsUiDecorator(base, {
    canImportAnalysisJson: options.canImportAnalysisJson ?? true,
  })
}

/**
 * Reactive composable returning the active `DocsUiStrategy` for the current
 * tenant/user OpenFeature evaluation context.
 */
export function useDocsUiStrategy(): ComputedRef<DocsUiStrategy> {
  const flagStore = useFeatureFlagStore()
  return computed(() =>
    resolveDocsUiStrategy({
      unifiedDocsView: flagStore.isEnabled('unifiedDocsView'),
      canImportAnalysisJson: flagStore.loaded ? flagStore.isEnabled('analysisJsonImport') : true,
    }),
  )
}
