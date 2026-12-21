// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AnalysisDetailPage from './AnalysisDetailPage.vue'
import { deleteAnalysis, fetchAnalysis, fetchAnalysisSummaries } from '../features/analysis/api'
import { useAnalysisStore } from '../features/analysis/store'
import { AnalysisActionsMenu, useAnalysisEditorStore } from '../features/analysis-editor'
import { ROUTES } from '../shared/routing/names'
import { useAskStore } from '../features/ask/store'
import { fetchDocumentPages } from '../features/document/api'
import { useFeatureFlagStore } from '../features/feature-flags/store'

vi.mock('../features/analysis/api', () => ({
  fetchAnalysis: vi.fn(),
  fetchAnalysisSummaries: vi.fn(),
  deleteAnalysis: vi.fn(),
}))
vi.mock('../features/document/api', () => ({ fetchDocumentPages: vi.fn() }))
const { push } = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('vue-router', () => ({
  RouterLink: { template: '<a><slot /></a>' },
  onBeforeRouteLeave: vi.fn(),
  useRouter: () => ({ push }),
}))

describe('AnalysisDetailPage', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(fetchAnalysisSummaries).mockResolvedValue([])
    vi.mocked(fetchDocumentPages).mockResolvedValue([])
    vi.mocked(fetchAnalysis).mockResolvedValue({
      id: 'analysis-1',
      documentId: 'doc-1',
      documentFilename: 'fixture.pdf',
      status: 'COMPLETED',
      hasDocumentJson: true,
      createdAt: '2025-01-01T00:00:00Z',
    } as never)
  })

  // The spies on confirm, alert and console go after each test.
  afterEach(() => vi.restoreAllMocks())

  const menu = (wrapper: ReturnType<typeof mount>) => wrapper.findComponent(AnalysisActionsMenu)

  async function render(): Promise<ReturnType<typeof mount>> {
    const wrapper = mount(AnalysisDetailPage, {
      props: { id: 'analysis-1' },
      global: { stubs: ['AnalysisWorkspace'] },
    })
    await flushPromises()
    return wrapper
  }

  it('shows the analysis read only when the editor flag is off', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.analysisEditorEnabled = false

    const wrapper = await render()
    expect(wrapper.find('[data-e2e="analysis-editor-toolbar"]').exists()).toBe(false)
    expect(wrapper.findComponent({ name: 'AnalysisWorkspace' }).props('editing')).toBe(false)
    expect(menu(wrapper).props('edited')).toBe(false)
    wrapper.unmount()
  })

  it('makes an analysis that can be edited editable from the start, with no mode to enter', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.analysisEditorEnabled = true

    const wrapper = await render()
    const workspace = () => wrapper.findAllComponents({ name: 'AnalysisWorkspace' })
    expect(wrapper.find('[data-e2e="analysis-edit-toggle"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="analysis-inspect-toggle"]').exists()).toBe(false)
    expect(workspace()).toHaveLength(1)
    expect(workspace()[0].props('editing')).toBe(true)
    // Undo, redo and save sit in the header; the menu downloads the edited result.
    expect(wrapper.find('[data-e2e="analysis-editor-toolbar"]').exists()).toBe(true)
    expect(menu(wrapper).props('edited')).toBe(true)

    // The editor is switched off: the same workspace goes on, read only.
    flags.analysisEditorEnabled = false
    await flushPromises()
    expect(workspace()).toHaveLength(1)
    expect(workspace()[0].props('editing')).toBe(false)
    wrapper.unmount()
  })

  it('keeps read only an analysis that is not complete, or kept no Docling document', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.analysisEditorEnabled = true
    const base = { id: 'analysis-1', documentId: 'doc-1', createdAt: '2025-01-01T00:00:00Z' }
    for (const analysis of [
      { ...base, status: 'COMPLETED', hasDocumentJson: false },
      { ...base, status: 'RUNNING', hasDocumentJson: true },
      { ...base, status: 'FAILED', hasDocumentJson: true },
    ]) {
      vi.mocked(fetchAnalysis).mockResolvedValue(analysis as never)
      const wrapper = await render()
      expect(wrapper.findComponent({ name: 'AnalysisWorkspace' }).props('editing')).toBe(false)
      expect(wrapper.find('[data-e2e="analysis-editor-toolbar"]').exists()).toBe(false)
      // The header carries no status: the page body says it.
      expect(wrapper.find('[data-e2e="analysis-detail-status"]').exists()).toBe(false)
      wrapper.unmount()
    }
  })

  it('heads the page with the name of the document alone, the rest behind its menu', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.analysisEditorEnabled = true

    const wrapper = await render()
    // The document names the page, with no trail above it, and no
    // status badge.
    expect(wrapper.find('.ui-eyebrow').exists()).toBe(false)
    expect(wrapper.get('h1').text()).toBe('fixture.pdf')
    expect(wrapper.find('[data-e2e="analysis-detail-status"]').exists()).toBe(false)
    // With nothing to save, the header is that of a viewer: no Save, no Discard,
    // no orange button; undo and redo stay within reach, the history in the menu.
    expect(wrapper.findAll('.ui-btn--primary')).toHaveLength(0)
    expect(wrapper.find('[data-e2e="analysis-editor-save"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="analysis-editor-discard"]').exists()).toBe(false)
    await wrapper.get('[data-e2e="analysis-actions-trigger"]').trigger('click')
    expect(wrapper.find('[data-e2e="analysis-editor-history"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('deletes the analysis from its menu, once confirmed, and goes back to its document', async () => {
    vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    vi.mocked(deleteAnalysis).mockResolvedValue(undefined as never)
    const wrapper = await render()
    const remove = async () => {
      await wrapper.get('[data-e2e="analysis-actions-trigger"]').trigger('click')
      await wrapper.get('[data-e2e="analysis-delete"]').trigger('click')
      await flushPromises()
    }

    await remove()
    expect(deleteAnalysis).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()

    // Edits not yet saved go with the analysis, so leaving does not ask about them.
    const editor = useAnalysisEditorStore()
    editor.pendingCommands = [{ type: 'delete_element', elementId: 'e1' }] as never
    await remove()
    expect(deleteAnalysis).toHaveBeenCalledWith('analysis-1')
    expect(editor.hasUnsavedChanges).toBe(false)
    expect(push).toHaveBeenCalledWith({ name: ROUTES.DOC_WORKSPACE, params: { id: 'doc-1' } })
    wrapper.unmount()
  })

  it('stops following an analysis deleted while it runs, so the next one can start', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(deleteAnalysis).mockResolvedValue(undefined as never)
    const wrapper = await render()
    // The document page started this analysis and is polling it.
    const analyses = useAnalysisStore()
    analyses.currentAnalysis = { id: 'analysis-1', status: 'RUNNING' } as never
    analyses.running = true

    await wrapper.get('[data-e2e="analysis-actions-trigger"]').trigger('click')
    await wrapper.get('[data-e2e="analysis-delete"]').trigger('click')
    await flushPromises()
    expect(analyses.running).toBe(false)
    expect(analyses.currentAnalysis).toBeNull()
    wrapper.unmount()
  })

  it('stays on the analysis and says so when it cannot be deleted', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const alert = vi.spyOn(window, 'alert').mockImplementation(() => {})
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.mocked(deleteAnalysis).mockRejectedValue(new Error('500'))
    const wrapper = await render()

    await wrapper.get('[data-e2e="analysis-actions-trigger"]').trigger('click')
    await wrapper.get('[data-e2e="analysis-delete"]').trigger('click')
    await flushPromises()
    expect(alert).toHaveBeenCalledOnce()
    expect(push).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('mounts sized PDF pages before the full Docling analysis resolves', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.analysisEditorEnabled = true
    let resolveAnalysis!: (value: Awaited<ReturnType<typeof fetchAnalysis>>) => void
    vi.mocked(fetchAnalysis).mockReturnValue(
      new Promise((resolve) => {
        resolveAnalysis = resolve
      }),
    )
    vi.mocked(fetchAnalysisSummaries).mockResolvedValue([
      {
        id: 'analysis-1',
        documentId: 'doc-1',
        documentFilename: 'fixture.pdf',
        status: 'COMPLETED',
        createdAt: '2025-01-01T00:00:00Z',
      } as never,
    ])
    vi.mocked(fetchDocumentPages).mockResolvedValue([
      {
        page_number: 1,
        width: 612,
        height: 792,
        elements: [],
      },
    ])

    const wrapper = mount(AnalysisDetailPage, {
      props: { id: 'analysis-1' },
      global: { stubs: ['AnalysisWorkspace'] },
    })
    await flushPromises()
    const workspace = wrapper.findComponent({ name: 'AnalysisWorkspace' })
    expect((workspace.props('analysis') as { pagesJson: string }).pagesJson).toContain(
      'page_number',
    )
    // The frame shows as loading until the content arrives.
    expect(workspace.props('loading')).toBe(true)
    expect(workspace.props('editing')).toBe(false)
    resolveAnalysis({
      id: 'analysis-1',
      documentId: 'doc-1',
      documentFilename: 'fixture.pdf',
      status: 'COMPLETED',
      hasDocumentJson: true,
      createdAt: '2025-01-01T00:00:00Z',
      pagesJson: '[{"page_number":1,"width":612,"height":792,"elements":[]}]',
    } as never)
    await flushPromises()
    // The frame cannot be edited; the analysis itself can, as soon as it is there.
    expect(workspace.props('loading')).toBe(false)
    expect(workspace.props('editing')).toBe(true)
    wrapper.unmount()
  })

  it('shows an error when the full analysis fails after the page manifest loads', async () => {
    vi.mocked(fetchAnalysisSummaries).mockResolvedValue([
      {
        id: 'analysis-1',
        documentId: 'doc-1',
        documentFilename: 'fixture.pdf',
        status: 'COMPLETED',
        createdAt: '2025-01-01T00:00:00Z',
      } as never,
    ])
    vi.mocked(fetchDocumentPages).mockResolvedValue([
      { page_number: 1, width: 612, height: 792, elements: [] },
    ])
    vi.mocked(fetchAnalysis).mockRejectedValue(new Error('failed'))

    const wrapper = await render()
    expect(wrapper.find('.state--error').exists()).toBe(true)
    expect(wrapper.find('analysis-workspace-stub').exists()).toBe(false)
    wrapper.unmount()
  })
  it('opens the full analysis when the summary list cannot be loaded', async () => {
    vi.mocked(fetchAnalysisSummaries).mockRejectedValue(new Error('offline'))

    const wrapper = await render()
    expect(wrapper.find('.state--error').exists()).toBe(false)
    expect(wrapper.find('analysis-workspace-stub').exists()).toBe(true)
    expect(fetchDocumentPages).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('opens the full analysis when the page manifest cannot be loaded', async () => {
    vi.mocked(fetchAnalysisSummaries).mockResolvedValue([
      { id: 'analysis-1', documentId: 'doc-1', status: 'COMPLETED' } as never,
    ])
    vi.mocked(fetchDocumentPages).mockRejectedValue(new Error('missing'))

    const wrapper = await render()
    expect(wrapper.find('analysis-workspace-stub').exists()).toBe(true)
    expect(fetchAnalysis).toHaveBeenCalledWith('analysis-1')
    wrapper.unmount()
  })

  it('shows an error when the analysis is neither summarised nor loadable', async () => {
    vi.mocked(fetchAnalysis).mockRejectedValue(new Error('not found'))

    const wrapper = await render()
    expect(wrapper.find('.state--error').exists()).toBe(true)
    expect(fetchDocumentPages).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('passes the deep link to the workspace', async () => {
    const wrapper = mount(AnalysisDetailPage, {
      props: { id: 'analysis-1', focusRef: '#/texts/3', page: 2 },
      global: { stubs: ['AnalysisWorkspace'] },
    })
    await flushPromises()
    const workspace = wrapper.findComponent({ name: 'AnalysisWorkspace' })
    expect(workspace.props('focusRef')).toBe('#/texts/3')
    expect(workspace.props('page')).toBe(2)
    wrapper.unmount()
  })

  it('toggles the Ask panel from the header, whether or not a model writes answers', async () => {
    for (const askLevel of ['find', 'answer'] as const) {
      const flags = useFeatureFlagStore()
      flags.loaded = true
      flags.askVisible = true
      flags.askLevel = askLevel

      const wrapper = await render()
      const ask = wrapper.get('[data-e2e="ask-tab"]')
      const workspace = () => wrapper.findComponent({ name: 'AnalysisWorkspace' })
      expect(ask.text()).toBe('Demander')
      expect(ask.attributes('aria-expanded')).toBe('false')
      expect(workspace().props('askOpen')).toBe(false)

      await ask.trigger('click')
      expect(ask.attributes('aria-expanded')).toBe('true')
      expect(workspace().props('askOpen')).toBe(true)

      // The panel closes itself through the model.
      workspace().vm.$emit('update:askOpen', false)
      await flushPromises()
      expect(ask.attributes('aria-expanded')).toBe('false')
      wrapper.unmount()
    }
  })

  it('counts the questions asked on the Ask button', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.askVisible = true
    flags.askLevel = 'answer'
    const wrapper = await render()
    expect(wrapper.find('.detail-ask-count').exists()).toBe(false)

    const ask = useAskStore()
    ask.turns = [{ id: 't1' }, { id: 't2' }] as never
    await flushPromises()
    expect(wrapper.get('.detail-ask-count').text()).toBe('2')
    wrapper.unmount()
  })

  it('has no Ask button when Ask is hidden, or when the backend cannot answer at all', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.askVisible = false
    flags.askLevel = 'answer'
    const hidden = await render()
    expect(hidden.find('[data-e2e="ask-tab"]').exists()).toBe(false)
    hidden.unmount()

    flags.askVisible = true
    flags.askLevel = 'off'
    const off = await render()
    expect(off.find('[data-e2e="ask-tab"]').exists()).toBe(false)
    off.unmount()
  })
})
