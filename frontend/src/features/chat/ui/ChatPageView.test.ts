// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { fetchAnalysis } from '@/features/analysis'
import { ROUTES } from '@/shared/routing/names'
import { penOfDocument } from '../colours'
import { turnOf } from '../fixtures/streams'
import ChatPageView from './ChatPageView.vue'

const reveal = vi.fn(async () => {})
// The scene itself is the editor's, tested there: here, what it is given and asked.
vi.mock('@/features/analysis-editor', async () => {
  const { buildReadElements } = await import('@/features/analysis-editor/readElements')
  const { ZOOM_LEVELS, computePageBox } = await import('@/features/analysis-editor/editorView')
  const AnalysisScene = defineComponent({
    name: 'AnalysisScene',
    inheritAttrs: false,
    props: {
      documentId: String,
      pages: Array,
      elements: Array,
      quotes: Array,
      quoteFocus: Object,
      readonly: Boolean,
      reviews: Object,
      confidence: Object,
      view: String,
      initialZoom: Number,
      highlightIds: Object,
    },
    setup(_, { expose }) {
      expose({ reveal })
      return () => h('div', { 'data-e2e': 'scene-stub' })
    },
  })
  return { AnalysisScene, buildReadElements, ZOOM_LEVELS, computePageBox }
})
vi.mock('@/features/analysis', () => ({ fetchAnalysis: vi.fn() }))
vi.mock('@/features/page-review/api', () => ({
  fetchPageReviews: vi.fn(async (analysisId: string) => ({
    analysisId,
    pageCount: 2,
    verifiedCount: 1,
    pages: [{ pageNumber: 1, verifiedAt: '2026-12-10T10:00:00Z', modifiedSince: false }],
  })),
}))

const hook = (name: string) => `[data-e2e="${name}"]`
const TURN = turnOf('mismatch_and_figures')
const PAGES = [
  {
    page_number: 1,
    width: 612,
    height: 792,
    elements: [
      {
        type: 'text',
        bbox: [72, 100, 500, 120],
        content: 'Replace the water filter.',
        level: 0,
        self_ref: '#/texts/5',
      },
    ],
  },
]
const analysis = (id: string) => ({
  id,
  documentId: 'doc-manual',
  documentFilename: 'manual.pdf',
  status: 'COMPLETED',
  pagesJson: JSON.stringify(PAGES),
  confidenceJson: null,
})

function mountPage(n = 1, citations = TURN.citations) {
  return mount(ChatPageView, {
    props: { citations, citation: citations[n - 1] },
    global: { stubs: { RouterLink: RouterLinkStub } },
    attachTo: document.body,
  })
}
const sceneOf = (wrapper: ReturnType<typeof mountPage>) =>
  wrapper.findComponent({ name: 'AnalysisScene' })

beforeEach(() => {
  setActivePinia(createPinia())
  reveal.mockClear()
  vi.mocked(fetchAnalysis).mockReset()
  vi.mocked(fetchAnalysis).mockImplementation(async (id) => analysis(id) as never)
})

describe('ChatPageView', () => {
  it('loads the analysis the turn read and hands it to a read-only scene', async () => {
    const wrapper = mountPage()
    expect(fetchAnalysis).toHaveBeenCalledWith('analysis-manual')
    expect(sceneOf(wrapper).exists()).toBe(false)
    await flushPromises()
    const scene = sceneOf(wrapper)
    expect(scene.props('documentId')).toBe('doc-manual')
    expect(scene.props('readonly')).toBe(true)
    expect(scene.props('view')).toBe('page')
    expect(scene.props('pages')).toEqual(PAGES)
    expect(scene.props('elements')).toEqual([
      expect.objectContaining({ id: '#/texts/5', editable: false }),
    ])
    // The verified pages are read through the feature that owns them.
    expect(scene.props('reviews').statuses.get(1)).toBe('verified')
    wrapper.unmount()
  })

  it('passes the words of every citation of the document, in its colour, and brings the mark into view', async () => {
    const wrapper = mountPage(2)
    await flushPromises()
    const scene = sceneOf(wrapper)
    const quotes = scene.props('quotes') as { n: number; color: string }[]
    expect(quotes.map((quote) => quote.n)).toEqual([1, 2])
    expect(quotes.every((quote) => quote.color === penOfDocument('D1').color)).toBe(true)
    expect(scene.props('quoteFocus')).toMatchObject({ n: 2 })
    expect(reveal).toHaveBeenLastCalledWith(TURN.citations[1].ref)
    wrapper.unmount()
  })

  it('steps through the citations of the turn, round and round, and reveals each', async () => {
    // A third citation of the same passage, so that the round has a middle.
    const three = [...TURN.citations, { ...TURN.citations[1], n: 3 }]
    const wrapper = mountPage(3, three)
    await flushPromises()
    expect(wrapper.get(hook('chat-page-count')).text()).toBe('3 / 3')
    await wrapper.get(hook('chat-page-next')).trigger('click')
    await wrapper.get(hook('chat-page-previous')).trigger('click')
    expect(wrapper.emitted('go')).toEqual([[1], [2]])
    await wrapper.setProps({ citation: TURN.citations[0] })
    await flushPromises()
    expect(reveal).toHaveBeenLastCalledWith(TURN.citations[0].ref)
    expect(fetchAnalysis).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('names the citation, its document, section and page, and leads to the analysis', async () => {
    const wrapper = mountPage(2)
    await flushPromises()
    const disc = wrapper.get(hook('chat-page-cite'))
    expect(disc.text()).toBe('2?')
    expect(disc.attributes('data-certainty')).toBe('uncertain')
    expect(wrapper.text()).toContain('manual.pdf › 2 Maintenance')
    const studio = wrapper.findComponent(RouterLinkStub)
    expect(studio.props('to')).toEqual({
      name: ROUTES.ANALYSIS_DETAIL,
      params: { id: 'analysis-manual' },
      query: { ref: '#/texts/5', page: 1 },
    })
    wrapper.unmount()
  })

  it('takes the focus when it unfolds, and folds back on demand', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const close = wrapper.get(hook('chat-page-close'))
    expect(document.activeElement).toBe(close.element)
    await close.trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('says so when the analysis is gone, and shows no scene', async () => {
    vi.mocked(fetchAnalysis).mockRejectedValue(new Error('404: Analysis not found'))
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find(hook('chat-page-failed')).exists()).toBe(true)
    expect(sceneOf(wrapper).exists()).toBe(false)
    expect(wrapper.find(hook('chat-page-studio')).exists()).toBe(false)
    wrapper.unmount()
  })
})
