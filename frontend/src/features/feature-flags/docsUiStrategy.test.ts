import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { ROUTES } from '@/shared/routing/names'
import {
  CapabilityDocsUiDecorator,
  SeparatedDocsUiStrategy,
  UnifiedDocsUiStrategy,
  listRegisteredDocsUiStrategies,
  registerDocsUiStrategy,
  resolveDocsUiStrategy,
  useDocsUiStrategy,
} from './docsUiStrategy'
import { SeparatedDocsUiStrategy as LegacySeparatedDocsUiStrategy } from './legacy/SeparatedDocsUiStrategy'
import { useFeatureFlagStore } from './store'

describe('DocsUiStrategy registry, hierarchy & decorators', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('registers separated and unified strategies out of the box', () => {
    expect(listRegisteredDocsUiStrategies()).toEqual(['separated', 'unified'])
    expect(SeparatedDocsUiStrategy).toBe(LegacySeparatedDocsUiStrategy)
  })

  it('SeparatedDocsUiStrategy exposes 0.7.3 separated tabs and library row actions', () => {
    const strategy = new SeparatedDocsUiStrategy()
    expect(strategy.id).toBe('separated')
    expect(strategy.showSidebarAnalysesTab).toBe(true)
    expect(strategy.showLibraryRowAnalysisActions).toBe(true)
    expect(strategy.showLibraryRowImportAction).toBe(true)
    expect(strategy.showWorkspaceAnalysisToolbar).toBe(false)
    expect(strategy.showWorkspaceImportAction).toBe(false)
    expect(
      strategy.resolveAnalysisBackLink({ documentId: 'doc-1', documentFilename: 'paper.pdf' }),
    ).toEqual({
      to: { name: ROUTES.ANALYSIS_LIBRARY },
      labelKey: 'analyses.title',
    })
  })

  it('UnifiedDocsUiStrategy inherits SeparatedDocsUiStrategy and overrides 0.7.4 deltas', () => {
    const strategy = new UnifiedDocsUiStrategy()
    expect(strategy).toBeInstanceOf(SeparatedDocsUiStrategy)
    expect(strategy.id).toBe('unified')
    expect(strategy.showSidebarAnalysesTab).toBe(false)
    expect(strategy.showLibraryRowAnalysisActions).toBe(false)
    expect(strategy.showLibraryRowImportAction).toBe(false)
    expect(strategy.showWorkspaceAnalysisToolbar).toBe(true)
    expect(strategy.showWorkspaceImportAction).toBe(true)
    expect(
      strategy.resolveAnalysisBackLink({ documentId: 'doc-1', documentFilename: 'paper.pdf' }),
    ).toEqual({
      to: { name: ROUTES.DOC_WORKSPACE, params: { id: 'doc-1' } },
      labelKey: 'docs.title',
      customLabel: 'paper.pdf',
    })
  })

  it('CapabilityDocsUiDecorator masks JSON import across strategies without mutating other flags', () => {
    const decoratedSeparated = new CapabilityDocsUiDecorator(new SeparatedDocsUiStrategy(), {
      canImportAnalysisJson: false,
    })
    expect(decoratedSeparated.showLibraryRowAnalysisActions).toBe(true)
    expect(decoratedSeparated.showLibraryRowImportAction).toBe(false)

    const decoratedUnified = resolveDocsUiStrategy({
      strategyKey: 'unified',
      canImportAnalysisJson: false,
    })
    expect(decoratedUnified.showWorkspaceAnalysisToolbar).toBe(true)
    expect(decoratedUnified.showWorkspaceImportAction).toBe(false)
  })

  it('supports registering a 3rd custom strategy variant dynamically via registerDocsUiStrategy', () => {
    class HybridDocsUiStrategy extends UnifiedDocsUiStrategy {
      override readonly id = 'hybrid-v0.8'
      override readonly showSidebarAnalysesTab = true
    }

    const unregister = registerDocsUiStrategy('hybrid-v0.8', () => new HybridDocsUiStrategy())
    try {
      const flagStore = useFeatureFlagStore()
      flagStore.loaded = true
      flagStore.docsStrategy = 'hybrid-v0.8'

      const strategy = useDocsUiStrategy()
      expect(strategy.value.id).toBe('hybrid-v0.8')
      expect(strategy.value.showSidebarAnalysesTab).toBe(true)
      expect(strategy.value.showWorkspaceAnalysisToolbar).toBe(true)
    } finally {
      unregister()
    }
  })

  it('falls back to unified when an unknown strategy key is supplied and reacts live to store updates', () => {
    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.docsStrategy = 'unknown-future-key'
    flagStore.analysisJsonImportEnabled = true

    const strategy = useDocsUiStrategy()
    expect(strategy.value.id).toBe('unified')
    expect(strategy.value.showWorkspaceImportAction).toBe(true)

    flagStore.analysisJsonImportEnabled = false
    expect(strategy.value.showWorkspaceImportAction).toBe(false)

    flagStore.docsStrategy = 'separated'
    expect(strategy.value.id).toBe('separated')
    expect(strategy.value.showSidebarAnalysesTab).toBe(true)
    expect(strategy.value.showLibraryRowImportAction).toBe(false)
  })
})
