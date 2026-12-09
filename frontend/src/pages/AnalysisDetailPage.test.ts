// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AnalysisDetailPage from './AnalysisDetailPage.vue'
import { fetchAnalysis, fetchAnalysisSummaries } from '../features/analysis/api'
import { fetchDocumentPages } from '../features/document/api'
import { useFeatureFlagStore } from '../features/feature-flags/store'

vi.mock('../features/analysis/api', () => ({
  fetchAnalysis: vi.fn(),
  fetchAnalysisSummaries: vi.fn(),
}))
vi.mock('../features/document/api', () => ({ fetchDocumentPages: vi.fn() }))
vi.mock('vue-router', () => ({
  RouterLink: { template: '<a><slot /></a>' },
  onBeforeRouteLeave: vi.fn(),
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

  async function render(): Promise<ReturnType<typeof mount>> {
    const wrapper = mount(AnalysisDetailPage, {
      props: { id: 'analysis-1' },
      global: { stubs: ['AnalysisWorkspace', 'DownloadDropdown'] },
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
    expect(wrapper.get('download-dropdown-stub').attributes('edited')).toBe('false')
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
    // Status, undo, history and save sit in the header; the download gives the edited result.
    expect(wrapper.find('[data-e2e="analysis-editor-toolbar"]').exists()).toBe(true)
    expect(wrapper.get('download-dropdown-stub').attributes('edited')).toBe('true')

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
      wrapper.unmount()
    }
  })

  it('heads the page with the state, the counts and the title', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.analysisEditorEnabled = true
    vi.mocked(fetchAnalysis).mockResolvedValue({
      id: 'analysis-1',
      documentId: 'doc-1',
      documentFilename: 'fixture.pdf',
      status: 'COMPLETED',
      hasDocumentJson: true,
      createdAt: '2025-01-01T00:00:00Z',
      pagesJson: JSON.stringify([
        { page_number: 1, width: 612, height: 792, elements: [{}, {}] },
        { page_number: 2, width: 612, height: 792, elements: [{}] },
      ]),
    } as never)

    const wrapper = await render()
    const eyebrow = () => wrapper.get('.ui-eyebrow').text()
    expect(wrapper.get('h1').text()).toBe('fixture.pdf')
    expect(eyebrow()).toBe('Documents/COMPLETED·3 blocs·2 pages')
    // With nothing to save, the header is that of a viewer: no Save, no Discard,
    // no orange button; undo, redo and the history stay within reach.
    expect(wrapper.findAll('.ui-btn--primary')).toHaveLength(0)
    expect(wrapper.find('[data-e2e="analysis-editor-save"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="analysis-editor-discard"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="analysis-editor-history"]').exists()).toBe(true)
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
      global: { stubs: ['AnalysisWorkspace', 'DownloadDropdown'] },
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
      global: { stubs: ['AnalysisWorkspace', 'DownloadDropdown'] },
    })
    await flushPromises()
    const workspace = wrapper.findComponent({ name: 'AnalysisWorkspace' })
    expect(workspace.props('focusRef')).toBe('#/texts/3')
    expect(workspace.props('page')).toBe(2)
    wrapper.unmount()
  })

  it('toggles the Ask drawer from the header when the reasoning flag is on', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.reasoningAvailable = true
    flags.askVisible = true

    const wrapper = await render()
    const ask = wrapper.get('[data-e2e="ask-tab"]')
    const workspace = () => wrapper.findComponent({ name: 'AnalysisWorkspace' })
    expect(ask.attributes('aria-expanded')).toBe('false')
    expect(workspace().props('askOpen')).toBe(false)

    await ask.trigger('click')
    expect(ask.attributes('aria-expanded')).toBe('true')
    expect(workspace().props('askOpen')).toBe(true)

    // The drawer closes itself through the model.
    workspace().vm.$emit('update:askOpen', false)
    await flushPromises()
    expect(ask.attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })

  it('has no Ask button when the reasoning flag is off', async () => {
    const flags = useFeatureFlagStore()
    flags.loaded = true
    flags.reasoningAvailable = false

    const wrapper = await render()
    expect(wrapper.find('[data-e2e="ask-tab"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
