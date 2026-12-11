// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import type { Analysis } from '../../../shared/types'
import { fetchPageReviews } from '../../page-review/api'
import AnalysisWorkspace from './AnalysisWorkspace.vue'

vi.mock('../../ask/api', () => ({
  fetchAskThread: vi.fn(),
  deleteAskThread: vi.fn(),
  streamAsk: vi.fn(),
}))
vi.mock('../../page-review/api', () => ({
  fetchPageReviews: vi.fn(),
  verifyPage: vi.fn(),
  unverifyPage: vi.fn(),
}))
vi.mock('vue-router', async () => {
  const { RouterLinkStub: RouterLink } = await import('@vue/test-utils')
  return { onBeforeRouteLeave: vi.fn(), RouterLink }
})
vi.mock('../../document', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../document')>()
  const vue = await import('vue')
  return {
    ...actual,
    fetchDocumentTree: vi.fn().mockResolvedValue([]),
    usePdfDocument: () => ({ document: vue.shallowRef(null), failed: vue.ref(false) }),
  }
})

const PAGES = [
  {
    page_number: 1,
    width: 100,
    height: 100,
    elements: [
      { type: 'title', bbox: [10, 10, 90, 20], content: 'Guide', level: 1, self_ref: '#/texts/0' },
      { type: 'text', bbox: [10, 30, 90, 50], content: 'First', level: 1, self_ref: '#/texts/1' },
      { type: 'table', bbox: [10, 60, 90, 80], content: '| a |', level: 1, self_ref: '#/tables/0' },
    ],
  },
  {
    page_number: 2,
    width: 100,
    height: 100,
    elements: [
      {
        type: 'text',
        bbox: [10, 30, 90, 50],
        content: 'Last words',
        level: 1,
        self_ref: '#/texts/2',
      },
    ],
  },
]

/** Page 1 reads fairly: its paragraph is less sure (under 0.80), its table low (under 0.70). */
function confidenceJson(withBlocks: boolean): string {
  return JSON.stringify({
    mean: 0.83,
    grade: 'good',
    parse: 1,
    layout: 0.74,
    ocr: 0.71,
    table: null,
    pages: [
      {
        page_number: 1,
        mean: 0.76,
        grade: 'fair',
        parse: 1,
        layout: 0.58,
        ocr: 0.71,
        table: null,
        blocks: withBlocks
          ? [
              { bbox: [10, 10, 90, 20], score: 0.93 },
              { bbox: [10, 30, 90, 50], score: 0.78 },
              { bbox: [10, 60, 90, 80], score: 0.52 },
            ]
          : [],
      },
      {
        page_number: 2,
        mean: 0.9,
        grade: 'excellent',
        parse: 1,
        layout: 0.8,
        ocr: null,
        table: null,
        blocks: [],
      },
    ],
  })
}

const ANALYSIS: Analysis = {
  id: 'analysis-1',
  documentId: 'doc-1',
  documentFilename: 'guide.pdf',
  status: 'COMPLETED',
  contentMarkdown: '# Guide',
  contentHtml: null,
  pagesJson: JSON.stringify(PAGES),
  chunksJson: null,
  confidenceJson: confidenceJson(true),
  hasDocumentJson: true,
  errorMessage: null,
  progressCurrent: null,
  progressTotal: null,
  startedAt: null,
  completedAt: null,
  createdAt: '2026-01-01T00:00:00Z',
}

const hook = (name: string) => `[data-e2e="${name}"]`
let pinia: Pinia

function mountViewer(props: Record<string, unknown> = {}): VueWrapper {
  return mount(AnalysisWorkspace, {
    props: { analysis: ANALYSIS, editing: false, confidenceOpen: true, ...props },
    global: { plugins: [pinia], stubs: { PageRaster: true, RouterLink: RouterLinkStub } },
    attachTo: document.body,
  })
}

describe('AnalysisWorkspace, Docling confidence', () => {
  beforeEach(() => {
    pinia = createPinia()
    setActivePinia(pinia)
    const stored = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => stored.get(key) ?? null,
      setItem: (key: string, value: string) => stored.set(key, value),
    })
    vi.mocked(fetchPageReviews).mockResolvedValue({
      analysisId: ANALYSIS.id,
      pageCount: 2,
      verifiedCount: 0,
      pages: [],
    })
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('shows the page in view, its criteria and its uncertain blocks', async () => {
    const wrapper = mountViewer()
    await flushPromises()

    const panel = wrapper.get(hook('confidence-panel'))
    expect(panel.attributes('data-level')).toBe('page')
    expect(wrapper.get(hook('confidence-panel-title')).text()).toBe('Page 1')
    expect(wrapper.get(hook('confidence-score')).text()).toBe('0,76')
    expect(wrapper.get(hook('confidence-grade')).text()).toBe('Moyenne')
    expect(wrapper.get(hook('confidence-layout')).text()).toBe('0,58')
    // A criterion Docling did not measure says so instead of showing a zero.
    expect(wrapper.find(hook('confidence-table')).exists()).toBe(false)
    expect(panel.text()).toContain('non mesuré par Docling')
    expect(wrapper.get(hook('confidence-uncertain-count')).text()).toBe('2 sur 3')
    const rows = wrapper.findAll(hook('confidence-uncertain-block'))
    // Under 0.80, lowest first.
    expect(rows.map((row) => row.text().slice(-4))).toEqual(['0,52', '0,78'])
    wrapper.unmount()
  })

  it('writes each block score in the margin and dashes the uncertain block', async () => {
    const wrapper = mountViewer()
    await flushPromises()

    const marks = wrapper.findAll(hook('confidence-mark'))
    expect(marks.map((mark) => mark.text())).toEqual(['0,93', '0,78', '0,52'])
    // The colour code: quiet when sure, amber when less sure, red when low.
    expect(marks.map((mark) => mark.attributes('data-tone'))).toEqual(['sure', 'unsure', 'low'])
    expect(wrapper.findAll('.block--unsure')).toHaveLength(1)
    expect(wrapper.findAll('.block--low')).toHaveLength(1)
    expect(wrapper.get('[data-e2e="analysis-editor-block-tables-0"]').classes()).toContain(
      'block--low',
    )
    wrapper.unmount()
  })

  it('selects a block from the panel or the margin, and keeps the panel', async () => {
    const wrapper = mountViewer()
    await flushPromises()

    await wrapper.get(hook('confidence-uncertain-block')).trigger('click')
    const table = wrapper.get('[data-e2e="analysis-editor-block-tables-0"]')
    expect(table.attributes('aria-pressed')).toBe('true')
    expect(wrapper.get(hook('confidence-uncertain-block')).attributes('aria-pressed')).toBe('true')

    await wrapper.findAll(hook('confidence-mark'))[0].trigger('click')
    expect(
      wrapper.get('[data-e2e="analysis-editor-block-texts-0"]').attributes('aria-pressed'),
    ).toBe('true')
    // Picking a block does not swap the confidence panel for the block panel.
    expect(wrapper.find(hook('confidence-panel')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('writes the score of each block on its row in Side by side, numbers off the margin', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    await wrapper.get(hook('analysis-view-twin')).trigger('click')
    await flushPromises()

    expect(wrapper.get(hook('confidence-panel')).attributes('data-level')).toBe('page')
    const scores = wrapper.findAll(hook('confidence-row-score'))
    expect(scores.map((score) => score.text())).toEqual(['0,93', '0,78', '0,52'])
    expect(scores.map((score) => score.attributes('data-tone'))).toEqual(['sure', 'unsure', 'low'])
    // The page keeps the rails and the dashes; the numbers are on the rows.
    const marks = wrapper.findAll(hook('confidence-mark'))
    expect(marks).toHaveLength(3)
    expect(marks.every((mark) => mark.classes().includes('conf-mark--bare'))).toBe(true)
    expect(wrapper.findAll('.block--unsure, .block--low')).toHaveLength(2)

    wrapper.unmount()
  })

  it('keeps only the low blocks marked while the panel is closed, in Page and Side by side', async () => {
    const wrapper = mountViewer({ confidenceOpen: false })
    await flushPromises()

    expect(wrapper.find(hook('confidence-panel')).exists()).toBe(false)
    // The table, under 0.70, is what the reader should not miss; the rest waits for the panel.
    const marks = wrapper.findAll(hook('confidence-mark'))
    expect(marks.map((mark) => mark.text())).toEqual(['0,52'])
    expect(marks[0].attributes('data-tone')).toBe('low')
    expect(wrapper.findAll('.block--low')).toHaveLength(1)
    expect(wrapper.findAll('.block--unsure')).toHaveLength(0)

    await wrapper.get(hook('analysis-view-twin')).trigger('click')
    await flushPromises()
    expect(wrapper.findAll(hook('confidence-row-score')).map((score) => score.text())).toEqual([
      '0,52',
    ])
    wrapper.unmount()
  })

  it('speaks of the whole document in the Overview, and opens a page to look at', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    await wrapper.get(hook('analysis-view-overview')).trigger('click')
    await flushPromises()

    expect(wrapper.get(hook('confidence-panel')).attributes('data-level')).toBe('document')
    expect(wrapper.get(hook('confidence-score')).text()).toBe('0,83')
    // Each thumbnail carries the score of its page; the margin is for Page view.
    expect(wrapper.findAll(hook('confidence-page-score')).map((score) => score.text())).toEqual([
      '0,76',
      '0,90',
    ])
    expect(wrapper.findAll(hook('confidence-mark'))).toHaveLength(0)
    // Only the page under "good" is to look at first.
    expect(wrapper.find(hook('confidence-review-2')).exists()).toBe(false)

    await wrapper.get(hook('confidence-review-1')).trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('confidence-panel')).attributes('data-level')).toBe('page')
    expect(wrapper.get(hook('confidence-panel-title')).text()).toBe('Page 1')
    wrapper.unmount()
  })

  it('says so when the engine gave no detail by block', async () => {
    const wrapper = mountViewer({
      analysis: { ...ANALYSIS, confidenceJson: confidenceJson(false) },
    })
    await flushPromises()

    expect(wrapper.find(hook('confidence-no-blocks')).exists()).toBe(true)
    expect(wrapper.findAll(hook('confidence-uncertain-block'))).toHaveLength(0)
    expect(wrapper.findAll(hook('confidence-mark'))).toHaveLength(0)
    expect(wrapper.get(hook('confidence-score')).text()).toBe('0,76')
    wrapper.unmount()
  })

  it('has no panel for an analysis without scores, and closes the one asked for', async () => {
    const wrapper = mountViewer({ analysis: { ...ANALYSIS, confidenceJson: null } })
    await flushPromises()

    expect(wrapper.emitted('update:confidenceOpen')).toEqual([[false]])
    expect(wrapper.find(hook('confidence-panel')).exists()).toBe(false)
    expect(wrapper.findAll(hook('confidence-page-score'))).toHaveLength(0)
    wrapper.unmount()
  })

  it('gives way to Ask, and closes from its own button', async () => {
    const wrapper = mountViewer()
    await flushPromises()

    await wrapper.get(hook('confidence-panel-close')).trigger('click')
    expect(wrapper.emitted('update:confidenceOpen')?.at(-1)).toEqual([false])

    await wrapper.setProps({ confidenceOpen: true, askOpen: true })
    await flushPromises()
    expect(wrapper.emitted('update:confidenceOpen')?.at(-1)).toEqual([false])
    wrapper.unmount()
  })

  it('has no detectable Axe violations with the panel open, on a page and on the document', async () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    const check = async (element: Element) =>
      (await axe.run(element, { rules: { 'color-contrast': { enabled: false } } })).violations
    const wrapper = mountViewer()
    await flushPromises()
    expect(await check(wrapper.element)).toEqual([])

    await wrapper.get(hook('analysis-view-overview')).trigger('click')
    await flushPromises()
    expect(await check(wrapper.element)).toEqual([])
    wrapper.unmount()
  })
})
