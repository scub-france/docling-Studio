import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { ROUTES } from '@/shared/routing/names'
import {
  CapabilityDocsUiDecorator,
  SeparatedDocsUiStrategy,
  UnifiedDocsUiStrategy,
  resolveDocsUiStrategy,
  useDocsUiStrategy,
} from './docsUiStrategy'
import { useFeatureFlagStore } from './store'

describe('DocsUiStrategy hierarchy & decorators', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('SeparatedDocsUiStrategy exposes 0.7.3 separated tabs and library row actions', () => {
    const strategy = new SeparatedDocsUiStrategy()
    expect(strategy.id).toBe('separated-0.7.3')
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
    expect(strategy.id).toBe('unified-0.7.4')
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

  it('CapabilityDocsUiDecorator masks JSON import across both strategies without mutating other flags', () => {
    const decoratedSeparated = new CapabilityDocsUiDecorator(new SeparatedDocsUiStrategy(), {
      canImportAnalysisJson: false,
    })
    expect(decoratedSeparated.showLibraryRowAnalysisActions).toBe(true)
    expect(decoratedSeparated.showLibraryRowImportAction).toBe(false)

    const decoratedUnified = resolveDocsUiStrategy({
      unifiedDocsView: true,
      canImportAnalysisJson: false,
    })
    expect(decoratedUnified.showWorkspaceAnalysisToolbar).toBe(true)
    expect(decoratedUnified.showWorkspaceImportAction).toBe(false)
  })

  it('useDocsUiStrategy reacts live when OpenFeature flags flip', () => {
    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
    flagStore.unifiedDocsViewEnabled = true
    flagStore.analysisJsonImportEnabled = true

    const strategy = useDocsUiStrategy()
    expect(strategy.value.id).toBe('unified-0.7.4')
    expect(strategy.value.showSidebarAnalysesTab).toBe(false)
    expect(strategy.value.showWorkspaceImportAction).toBe(true)

    flagStore.analysisJsonImportEnabled = false
    expect(strategy.value.showWorkspaceImportAction).toBe(false)

    flagStore.unifiedDocsViewEnabled = false
    expect(strategy.value.id).toBe('separated-0.7.3')
    expect(strategy.value.showSidebarAnalysesTab).toBe(true)
    expect(strategy.value.showLibraryRowImportAction).toBe(false)
  })
})
