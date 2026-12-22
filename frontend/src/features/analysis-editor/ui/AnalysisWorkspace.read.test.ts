// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import type { Analysis } from '../../../shared/types'
import { fetchDocumentTree } from '../../document'
import { useFeatureFlagStore } from '../../feature-flags/store'
import { fetchAskThread, streamAsk } from '../../ask/api'
import { useAskStore } from '../../ask/store'
import type { AskMessage } from '../../ask/types'
import { fetchPageReviews, unverifyPage, verifyPage } from '../../page-review/api'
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
// The PDF is never fetched: the page is drawn from its boxes alone. The
// outline comes from the mock below.
vi.mock('../../document', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../document')>()
  const vue = await import('vue')
  return {
    ...actual,
    fetchDocumentTree: vi.fn(),
    usePdfDocument: () => ({ document: vue.shallowRef(null), failed: vue.ref(false) }),
  }
})

const TABLE = '| a | b |\n|---|---|\n| 1 | 2 |'
const PAGES = [
  {
    page_number: 1,
    width: 100,
    height: 100,
    elements: [
      { type: 'title', bbox: [10, 10, 90, 20], content: 'Guide', level: 1, self_ref: '#/texts/0' },
      {
        type: 'text',
        bbox: [10, 30, 90, 50],
        content: 'First paragraph',
        level: 1,
        self_ref: '#/texts/1',
      },
      { type: 'table', bbox: [10, 60, 90, 80], content: TABLE, level: 1, self_ref: '#/tables/0' },
    ],
  },
  {
    page_number: 2,
    width: 100,
    height: 100,
    elements: [
      {
        type: 'section_header',
        bbox: [10, 10, 90, 20],
        content: 'Second section',
        level: 1,
        self_ref: '#/texts/2',
      },
      // No self_ref: keyed by its page and index, "2:1".
      { type: 'text', bbox: [10, 30, 90, 50], content: 'Last words', level: 1 },
    ],
  },
]

const ANALYSIS: Analysis = {
  id: 'analysis-1',
  documentId: 'doc-1',
  documentFilename: 'guide.pdf',
  status: 'COMPLETED',
  contentMarkdown: '# Guide',
  contentHtml: null,
  pagesJson: JSON.stringify(PAGES),
  chunksJson: null,
  hasDocumentJson: true,
  errorMessage: null,
  progressCurrent: null,
  progressTotal: null,
  startedAt: null,
  completedAt: null,
  createdAt: '2026-01-01T00:00:00Z',
}

/** A section of the second page, as Ask read it. */
const SECTION = {
  rank: 1,
  ref: '#/texts/2',
  title: 'Second section',
  breadcrumb: 'Second section',
  pageStart: 2,
  pageEnd: 2,
  estTokens: 40,
  score: 1,
  read: true,
  snippet: 'Last words of the guide.',
}
const SECTION_READ = {
  ref: '#/texts/2',
  title: 'Second section',
  pageStart: 2,
  pageEnd: 2,
  tokens: 40,
  elementRefs: ['#/texts/2', '2:1'],
}
const citation = (n: number, ref: string, page: number, marks: object[] = []) => ({
  n,
  ref,
  label: ref.includes('tables') ? 'table' : 'text',
  sectionRef: '#/texts/0',
  sectionTitle: 'Guide',
  page,
  bbox: null,
  quote: `quote ${n}`,
  verified: true,
  marks,
})
const QUESTION: AskMessage = {
  id: 'u1',
  role: 'user',
  content: 'What are the last words?',
  createdAt: '2026-12-09T10:00:00Z',
  scope: null,
}
/** An answer with three citations: words placed on page 1, a table without marks, words on page 2. */
const ANSWER: AskMessage = {
  id: 'm1',
  role: 'assistant',
  content: 'It starts with a paragraph ⟦1⟧, holds a table ⟦2⟧ and ends there ⟦3⟧.',
  createdAt: '2026-12-09T10:00:04Z',
  level: 'answer',
  found: true,
  confidence: 'ok',
  sectionCount: 2,
  candidates: [SECTION],
  reads: [SECTION_READ],
  citations: [
    citation(1, '#/texts/1', 1, [
      { page: 1, rect: [0.1, 0.3, 0.9, 0.35] },
      { page: 1, rect: [0.1, 0.36, 0.5, 0.41] },
    ]),
    citation(2, '#/tables/0', 1),
    citation(3, '#/texts/2', 2, [{ page: 2, rect: [0.1, 0.5, 0.6, 0.55] }]),
  ],
  sources: { sectionsRead: 1, sectionsTotal: 2, tokensRead: 40, tokensTotal: 90, percent: 44 },
  modelId: 'model-x',
  appliedSequence: 0,
  stale: false,
}
/** Where no model writes: the section read is the result. */
const FOUND: AskMessage = { ...ANSWER, content: '', level: 'find', citations: [], modelId: null }

/** The verification of ANALYSIS, with `marks` as `page number -> modified since`. */
function reviewState(marks: Record<number, boolean> = {}) {
  const pages = Object.entries(marks).map(([page, modifiedSince]) => ({
    pageNumber: Number(page),
    verifiedAt: '2026-01-02T00:00:00Z',
    modifiedSince,
  }))
  return {
    analysisId: ANALYSIS.id,
    pageCount: 2,
    verifiedCount: pages.filter((page) => !page.modifiedSince).length,
    pages,
  }
}

const slug = (ref: string) => ref.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '')
const block = (ref: string) => `[data-e2e="analysis-editor-block-${slug(ref)}"]`
const hook = (name: string) => `[data-e2e="${name}"]`

let pinia: Pinia

/** Ask shown, at a level, on an analysis whose thread holds `messages`. */
function enableAsk(level: 'find' | 'answer' = 'answer', messages: AskMessage[] = []): void {
  const flags = useFeatureFlagStore(pinia)
  flags.loaded = true
  flags.askVisible = true
  flags.askLevel = level
  vi.mocked(fetchAskThread).mockResolvedValue({ analysisId: ANALYSIS.id, messages })
}

/** The workspace in read mode, as the analysis page mounts it before Edit. */
function mountViewer(props: Record<string, unknown> = {}): VueWrapper {
  return mount(AnalysisWorkspace, {
    props: { analysis: ANALYSIS, editing: false, ...props },
    global: { plugins: [pinia], stubs: { PageRaster: true, RouterLink: RouterLinkStub } },
    attachTo: document.body,
  })
}

async function showView(wrapper: VueWrapper, view: 'overview' | 'page' | 'twin') {
  await wrapper.get(hook(`analysis-view-${view}`)).trigger('click')
  await flushPromises()
}

async function axeViolations(element: Element) {
  // jsdom has no canvas; axe then skips its icon-ligature check quietly.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const results = await axe.run(element, { rules: { 'color-contrast': { enabled: false } } })
  return results.violations
}

describe('AnalysisWorkspace, reading', () => {
  const stored = new Map<string, string>()
  beforeEach(() => {
    pinia = createPinia()
    setActivePinia(pinia)
    stored.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => stored.get(key) ?? null,
      setItem: (key: string, value: string) => stored.set(key, value),
    })
    vi.mocked(fetchPageReviews).mockResolvedValue(reviewState())
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('draws the analysis read only, keyed by self_ref or by page and index', async () => {
    const wrapper = mountViewer()
    await flushPromises()

    expect(wrapper.attributes('data-e2e')).toBe('parse-tab')
    const pages = wrapper.findAll(hook('analysis-editor-page'))
    expect(pages.map((page) => page.attributes('data-page'))).toEqual(['1', '2'])
    expect(wrapper.find(block('#/texts/1')).exists()).toBe(true)
    expect(wrapper.find(block('2:1')).exists()).toBe(true)

    // Shift-click never adds to the selection in read mode.
    await wrapper.get(block('#/texts/0')).trigger('click')
    await wrapper.get(block('#/texts/1')).trigger('click', { shiftKey: true })
    expect(wrapper.findAll('[aria-pressed="true"].block')).toHaveLength(1)
    expect(wrapper.get(block('#/texts/1')).attributes('aria-pressed')).toBe('true')
    wrapper.unmount()
  })

  it('shows the facts of a selected block in the info bar, and closes it', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(false)

    await wrapper.get(block('#/texts/1')).trigger('click')
    const bar = wrapper.get(hook('analysis-info-bar'))
    expect(bar.text()).toContain('Texte')
    expect(wrapper.get(hook('analysis-info-facts')).text()).toBe('n° 2 · p. 1 · 80 × 20 pt')
    // The read view edits nothing: no edit bar.
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(false)

    await wrapper.get(hook('analysis-info-close')).trigger('click')
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('opens the block panel on a block picked in Page view: its text and details, read only', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)

    await wrapper.get(block('#/texts/1')).trigger('click')
    const panel = wrapper.get(hook('analysis-editor-text-panel'))
    expect(panel.get(hook('analysis-panel-text')).text()).toBe('First paragraph')
    expect(panel.find(hook('analysis-editor-text')).exists()).toBe(false)
    const details = panel.get(hook('analysis-editor-details-panel')).text()
    expect(details).toContain('#/texts/1')
    expect(details).toContain('p1 · 10, 30, 90, 50')
    expect(details).toContain('#2')
    // Nothing is laid over the page: the panel is beside the scene.
    expect(wrapper.find(`.scene ${hook('analysis-editor-text-panel')}`).exists()).toBe(false)

    // It follows the selection.
    await wrapper.get(block('#/tables/0')).trigger('click')
    expect(panel.get(hook('analysis-panel-text')).text()).toContain('| a | b |')
    await wrapper.get(block('#/texts/1')).trigger('click')

    // The info bar's Details closes it, and it then waits to be asked for.
    await wrapper.get(hook('analysis-info-details')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    await wrapper.get(block('#/texts/0')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps Ask on the right when a block is picked while it is open', async () => {
    enableAsk()
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    await wrapper.get(block('#/texts/1')).trigger('click')
    expect(wrapper.find(hook('ask-panel')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('lights the blocks read before and after the one in focus', async () => {
    const wrapper = mountViewer()
    await flushPromises()

    // The paragraph is read second: the title before it, the table after it.
    await wrapper.get(block('#/texts/1')).trigger('mouseenter')
    expect(wrapper.get(block('#/texts/0')).classes()).toContain('block--near')
    expect(wrapper.get(block('#/tables/0')).classes()).toContain('block--near')
    expect(wrapper.get(block('#/texts/1')).classes()).not.toContain('block--near')
    // Their stations carry the numbers: the blocks do not repeat them.
    expect(wrapper.find('.block-rank').exists()).toBe(false)

    // Without the reading line, blocks say nothing of the order.
    await wrapper.get(hook('analysis-editor-reading-order-toggle')).trigger('click')
    expect(wrapper.find('.block--near').exists()).toBe(false)
    wrapper.unmount()
  })

  it('puts the rank on the blocks where the stations are too crowded to carry it', async () => {
    // Three one-line blocks a hair apart: their stations shrink to dots.
    const line = (index: number, top: number) => ({
      type: 'text',
      bbox: [10, top, 90, top + 1.2],
      content: `Line ${index}`,
      level: 1,
      self_ref: `#/texts/${index}`,
    })
    const pages = [
      {
        page_number: 1,
        width: 100,
        height: 100,
        elements: [line(0, 10), line(1, 11.4), line(2, 12.8)],
      },
    ]
    const wrapper = mountViewer({ analysis: { ...ANALYSIS, pagesJson: JSON.stringify(pages) } })
    await flushPromises()
    expect(wrapper.find('.block-rank').exists()).toBe(false)

    await wrapper.get(block('#/texts/1')).trigger('mouseenter')
    expect(wrapper.findAll('.block-rank').map((chip) => chip.text())).toEqual(['1', '2', '3'])
    expect(wrapper.get(`${block('#/texts/1')} .block-rank`).classes()).toContain(
      'block-rank--focus',
    )
    wrapper.unmount()
  })

  it('offers to view a table, not to edit it: the editor only changes text', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    await wrapper.get(block('#/tables/0')).trigger('click')

    const bar = wrapper.get(hook('analysis-info-bar'))
    expect(bar.find(hook('analysis-info-edit')).exists()).toBe(false)
    await bar.get(hook('analysis-info-view-table')).trigger('click')
    expect(wrapper.findComponent({ name: 'TableModal' }).props('content')).toBe(TABLE)

    // A paragraph has nothing to view at full size.
    await wrapper.findComponent({ name: 'TableModal' }).vm.$emit('close')
    await wrapper.get(block('#/texts/1')).trigger('click')
    expect(wrapper.find(hook('analysis-info-view-table')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('opens the structure from the dock, loaded once; a row selects its element', async () => {
    vi.mocked(fetchDocumentTree).mockResolvedValue([
      {
        ref: '#/texts/0',
        type: 'title',
        label: 'Guide',
        children: [{ ref: '#/texts/1', type: 'text', label: 'First paragraph', children: [] }],
      },
      { ref: '#/texts/2', type: 'section_header', label: 'Second section', children: [] },
    ])
    const wrapper = mountViewer()
    await flushPromises()
    expect(fetchDocumentTree).not.toHaveBeenCalled()

    await wrapper.get(hook('analysis-structure-toggle')).trigger('click')
    await flushPromises()
    expect(fetchDocumentTree).toHaveBeenCalledWith('doc-1', 'analysis-1')
    const drawer = wrapper.get(hook('analysis-structure'))
    expect(drawer.findAll(hook('analysis-structure-row')).map((row) => row.text())).toEqual([
      'HGuide',
      'HSecond section',
    ])

    await drawer.findAll(hook('analysis-structure-row'))[1].trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('analysis-info-bar')).text()).toContain('Titre de section')

    // Closed and opened again: the outline is not fetched twice.
    await drawer.get(hook('analysis-structure-close')).trigger('click')
    await wrapper.get(hook('analysis-structure-toggle')).trigger('click')
    await flushPromises()
    expect(fetchDocumentTree).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('counts the blocks beside the structure title once the content is there, not 0 before', async () => {
    vi.mocked(fetchDocumentTree).mockResolvedValue([])
    stored.set('docling-structure-open', 'on')
    const frame = {
      ...ANALYSIS,
      pagesJson: JSON.stringify(PAGES.map((page) => ({ ...page, elements: [] }))),
    }
    const wrapper = mountViewer({ analysis: frame, loading: true })
    await flushPromises()
    expect(wrapper.find(hook('analysis-structure-count')).exists()).toBe(false)

    await wrapper.setProps({ analysis: ANALYSIS, loading: false })
    await flushPromises()
    // Five blocks over the two pages.
    expect(wrapper.get(hook('analysis-structure-count')).text()).toBe('5 blocs')
    wrapper.unmount()
  })

  it('says when the structure could not be loaded', async () => {
    vi.mocked(fetchDocumentTree).mockRejectedValue(new Error('500'))
    // Left open on the last visit: the drawer opens with the page.
    stored.set('docling-structure-open', 'on')
    const wrapper = mountViewer()
    await flushPromises()
    expect(wrapper.get(hook('analysis-structure')).text()).toContain(
      'La structure n’a pas pu être chargée.',
    )
    wrapper.unmount()
  })

  it('shows the verified mark of each page in the Overview, and of the page in view in the dock', async () => {
    vi.mocked(fetchPageReviews).mockResolvedValue(reviewState({ 1: false, 2: true }))
    const wrapper = mountViewer()
    await flushPromises()

    expect(fetchPageReviews).toHaveBeenCalledWith(ANALYSIS.id)
    // Page view: the dock carries the mark of the page in view, the first.
    const dock = wrapper.get(hook('analysis-page-review-toggle'))
    expect(dock.attributes('data-review')).toBe('verified')
    expect(dock.attributes('aria-pressed')).toBe('true')

    await showView(wrapper, 'overview')
    const marks = wrapper.findAll(hook('analysis-page-review'))
    expect(marks.map((mark) => mark.attributes('data-review'))).toEqual(['verified', 'modified'])
    expect(marks.map((mark) => mark.attributes('aria-pressed'))).toEqual(['true', 'false'])
    // The Overview has no page in view, so the dock has no mark to show.
    expect(wrapper.find(hook('analysis-page-review-toggle')).exists()).toBe(false)
  })

  it('verifies a page from its thumbnail, and unverifies it from the dock', async () => {
    vi.mocked(verifyPage).mockResolvedValue(reviewState({ 1: false }))
    vi.mocked(unverifyPage).mockResolvedValue(reviewState())
    const wrapper = mountViewer()
    await flushPromises()
    await showView(wrapper, 'overview')
    const marks = () => wrapper.findAll(hook('analysis-page-review'))
    expect(marks().map((mark) => mark.attributes('data-review'))).toEqual(['todo', 'todo'])

    await marks()[0].trigger('click')
    await flushPromises()

    expect(verifyPage).toHaveBeenCalledWith(ANALYSIS.id, 1)
    expect(marks().map((mark) => mark.attributes('data-review'))).toEqual(['verified', 'todo'])

    await showView(wrapper, 'page')
    await wrapper.get(hook('analysis-page-review-toggle')).trigger('click')
    await flushPromises()

    expect(unverifyPage).toHaveBeenCalledWith(ANALYSIS.id, 1)
    expect(wrapper.get(hook('analysis-page-review-toggle')).attributes('data-review')).toBe('todo')
  })

  it('has no verified marks on an analysis that is not completed', async () => {
    const wrapper = mountViewer({ analysis: { ...ANALYSIS, status: 'FAILED', pagesJson: null } })
    await flushPromises()

    expect(fetchPageReviews).not.toHaveBeenCalled()
    expect(wrapper.find(hook('analysis-page-review-toggle')).exists()).toBe(false)
  })

  it('has no verified marks when they could not be read', async () => {
    vi.mocked(fetchPageReviews).mockRejectedValue(new Error('offline'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const wrapper = mountViewer()
    await flushPromises()

    expect(wrapper.find(hook('analysis-page-review-toggle')).exists()).toBe(false)
    await showView(wrapper, 'overview')
    expect(wrapper.findAll(hook('analysis-page-review'))).toHaveLength(0)
  })

  it('clears the selection with Escape', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    await wrapper.get(block('#/texts/1')).trigger('click')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('selects the element of a deep link in Page view', async () => {
    const wrapper = mountViewer({ focusRef: '#/texts/2', page: 2 })
    await flushPromises()

    expect(wrapper.get('[data-view]').attributes('data-view')).toBe('page')
    expect(wrapper.get(block('#/texts/2')).attributes('aria-pressed')).toBe('true')
    expect(wrapper.get(hook('analysis-info-facts')).text()).toContain('p. 2')

    // A new link on the same page selects again, from another view.
    await showView(wrapper, 'twin')
    await wrapper.setProps({ focusRef: '2:1', page: 2 })
    await flushPromises()
    expect(wrapper.get('[data-view]').attributes('data-view')).toBe('page')
    expect(wrapper.get(block('2:1')).attributes('aria-pressed')).toBe('true')
    wrapper.unmount()
  })

  it('opens the page of a deep link that names no element it has', async () => {
    const wrapper = mountViewer({ focusRef: '#/texts/99', page: 2 })
    await flushPromises()

    expect(wrapper.get(hook('analysis-editor-page-number')).text()).toBe('2 / 2')
    expect(wrapper.find('[aria-pressed="true"].block').exists()).toBe(false)
    wrapper.unmount()
  })

  it('waits for the content before following a deep link', async () => {
    const frame = {
      ...ANALYSIS,
      pagesJson: JSON.stringify(PAGES.map((page) => ({ ...page, elements: [] }))),
    }
    const wrapper = mountViewer({ analysis: frame, loading: true, focusRef: '#/texts/1' })
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toBe("Chargement de l'analyse…")
    expect(wrapper.find(block('#/texts/1')).exists()).toBe(false)

    await wrapper.setProps({ analysis: ANALYSIS, loading: false })
    await flushPromises()
    expect(wrapper.get(block('#/texts/1')).attributes('aria-pressed')).toBe('true')
    wrapper.unmount()
  })

  it.each([
    [{ status: 'RUNNING' }, ['Analyse en cours...']],
    [{ status: 'PENDING' }, ['Analyse en cours...']],
    [{ status: 'FAILED', errorMessage: 'Out of memory' }, ["L'analyse a échoué", 'Out of memory']],
    [{ pagesJson: null }, ["Aucune analyse — lancez d'abord une analyse."]],
  ])('says why there is nothing to show (%o)', async (change, messages) => {
    const wrapper = mountViewer({ analysis: { ...ANALYSIS, ...change } })
    await flushPromises()

    const state = wrapper.get(hook('analysis-view-state'))
    expect(state.classes()).toContain('ui-empty')
    for (const message of messages) expect(state.text()).toContain(message)
    expect(wrapper.find(hook('analysis-editor-page')).exists()).toBe(false)
    expect(wrapper.attributes('data-e2e')).toBe('parse-tab')
    wrapper.unmount()
  })

  it('opens a table of Side by side at full size', async () => {
    const wrapper = mountViewer()
    await flushPromises()
    await showView(wrapper, 'twin')

    // Only the table row offers it.
    const open = wrapper.findAll(hook('analysis-twin-table-open'))
    expect(open).toHaveLength(1)
    await wrapper.get(block('#/texts/1')).trigger('click')
    await open[0].trigger('click')
    expect(document.body.querySelector(hook('table-modal'))?.textContent).toContain('Tableau')

    // Escape closes the table, not the selection under it.
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(document.body.querySelector(hook('table-modal'))).toBeNull()
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('has no Ask panel, and reads no thread, when Ask is off', async () => {
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect(wrapper.find(hook('ask-panel')).exists()).toBe(false)
    expect(fetchAskThread).not.toHaveBeenCalled()

    // Shown, but the backend can do nothing: still no panel.
    const flags = useFeatureFlagStore(pinia)
    flags.loaded = true
    flags.askVisible = true
    flags.askLevel = 'off'
    await flushPromises()
    expect(wrapper.find(hook('ask-panel')).exists()).toBe(false)
    expect(fetchAskThread).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('opens Ask on the thread of the analysis, with no trace under the scene', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    expect(fetchAskThread).toHaveBeenCalledWith('analysis-1')
    const panel = wrapper.get(hook('ask-panel'))
    expect(panel.attributes('data-level')).toBe('answer')
    expect(wrapper.get(hook('ask-question')).text()).toBe('What are the last words?')
    expect(wrapper.findAll(hook('ask-source'))).toHaveLength(3)
    // The old trace is gone: nothing sits under the scene any more.
    expect(wrapper.find(hook('trace-panel')).exists()).toBe(false)
    expect(wrapper.find('.workspace-trace').exists()).toBe(false)
    wrapper.unmount()
  })

  it('reads the thread only once the analysis is complete', async () => {
    enableAsk()
    const wrapper = mountViewer({ analysis: { ...ANALYSIS, status: 'RUNNING' }, askOpen: true })
    await flushPromises()
    expect(fetchAskThread).not.toHaveBeenCalled()

    await wrapper.setProps({ analysis: ANALYSIS })
    await flushPromises()
    expect(fetchAskThread).toHaveBeenCalledWith('analysis-1')
    wrapper.unmount()
  })

  it('asks about the analysis on screen, by its id', async () => {
    enableAsk()
    vi.mocked(streamAsk).mockResolvedValue()
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    await wrapper.get(hook('ask-composer-input')).setValue('What is it about?')
    await wrapper.get(hook('ask-run-btn')).trigger('submit')
    await flushPromises()
    expect(vi.mocked(streamAsk).mock.calls[0].slice(0, 2)).toEqual([
      'analysis-1',
      { question: 'What is it about?' },
    ])
    wrapper.unmount()
  })

  it('offers first questions written from the document', async () => {
    enableAsk()
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect(wrapper.findAll(hook('ask-starter')).map((starter) => starter.text())).toEqual([
      'Que montre le tableau de la page 1 ?',
      'Résumer « Second section »',
      'De quoi parle ce document ?',
    ])
    wrapper.unmount()
  })

  it('passes the quoted words over with a highlighter on their page, a numbered tab beside them', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    const [first, second] = wrapper.findAll(hook('analysis-editor-page'))
    const width = parseFloat((first.element as HTMLElement).style.width)
    const height = parseFloat((first.element as HTMLElement).style.height)

    // Citation 1: one stroke per line, placed from fractions of the page.
    const strokes = first.findAll(`${hook('ask-mark')}[data-n="1"]`)
    expect(strokes).toHaveLength(2)
    const style = (strokes[0].element as HTMLElement).style
    const centre = {
      x: parseFloat(style.left) + parseFloat(style.width) / 2,
      y: parseFloat(style.top) + parseFloat(style.height) / 2,
    }
    expect(centre.x).toBeCloseTo(0.5 * width)
    expect(centre.y).toBeCloseTo(0.325 * height)
    expect(style.getPropertyValue('--pen')).toBe('#ffe14d')

    // Its tab is level with its first line.
    const flag = first.get(`${hook('ask-flag')}[data-n="1"]`)
    expect(flag.text()).toBe('1')
    expect(parseFloat((flag.element as HTMLElement).style.top) + 10).toBeCloseTo(0.325 * height)

    // Citation 3 is on the second page, in its own colour.
    expect(first.find(`${hook('ask-mark')}[data-n="3"]`).exists()).toBe(false)
    const third = second.get(`${hook('ask-mark')}[data-n="3"]`)
    expect((third.element as HTMLElement).style.getPropertyValue('--pen')).toBe('#a8ec8f')
    expect(second.find(`${hook('ask-flag')}[data-n="3"]`).exists()).toBe(true)
    wrapper.unmount()
  })

  it('lights the block of a citation the page cannot place, in the colour of the citation', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    expect(wrapper.find(`${hook('ask-mark')}[data-n="2"]`).exists()).toBe(false)
    const table = wrapper.get(block('#/tables/0'))
    expect(table.classes()).toContain('block--cited')
    expect((table.element as HTMLElement).style.getPropertyValue('--pen')).toBe('#ff9ec4')
    // Its tab is level with the block.
    const flag = wrapper.get(`${hook('ask-flag')}[data-n="2"]`)
    expect((flag.element as HTMLElement).style.top).toBe((table.element as HTMLElement).style.top)
    // The blocks quoted with their words are not lit whole.
    expect(wrapper.get(block('#/texts/1')).classes()).not.toContain('block--cited')
    wrapper.unmount()
  })

  it('marks nothing on the page for a quote the document does not hold', async () => {
    const citations = ANSWER.citations!.map((item) => ({ ...item, verified: false }))
    enableAsk('answer', [QUESTION, { ...ANSWER, citations }])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    expect(wrapper.find(hook('ask-mark')).exists()).toBe(false)
    expect(wrapper.find(hook('ask-flag')).exists()).toBe(false)
    expect(wrapper.find('.block--cited').exists()).toBe(false)
    // Its source still leads to the block the model pointed at.
    await wrapper.get(`${hook('ask-source')}[data-n="3"]`).trigger('click')
    await flushPromises()
    expect((wrapper.get('.page-scroller').element as HTMLElement).scrollTop).toBeGreaterThan(0)
    wrapper.unmount()
  })

  it('draws nothing of Ask on the page once the panel is closed', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect(wrapper.find(hook('ask-mark')).exists()).toBe(true)

    await wrapper.setProps({ askOpen: false })
    await flushPromises()
    expect(wrapper.find(hook('ask-mark')).exists()).toBe(false)
    expect(wrapper.find(hook('ask-flag')).exists()).toBe(false)
    expect(wrapper.find('.block--cited').exists()).toBe(false)
    wrapper.unmount()
  })

  it('goes to the passage of a citation, from its source or its mark in the answer', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    const scroller = wrapper.get('.page-scroller').element as HTMLElement
    const firstPage = wrapper.get(hook('analysis-editor-page')).element as HTMLElement
    expect(scroller.scrollTop).toBe(0)

    // The words are on the second page: the column goes down to them.
    await wrapper.get(`${hook('ask-source')}[data-n="3"]`).trigger('click')
    await flushPromises()
    expect(scroller.scrollTop).toBeGreaterThan(parseFloat(firstPage.style.height))
    expect(useAskStore(pinia).focus).toMatchObject({ n: 3 })

    // And back up to the first page, from the mark in the answer.
    await wrapper.get(`${hook('ask-cite')}[data-n="1"]`).trigger('click')
    await flushPromises()
    expect(scroller.scrollTop).toBeLessThan(parseFloat(firstPage.style.height))
    // Nothing is selected for it: Ask keeps the right side.
    expect(wrapper.find('[aria-pressed="true"].block').exists()).toBe(false)
    expect(wrapper.find(hook('ask-panel')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('comes to the first passage quoted as a question is answered, and stays there for the next', async () => {
    enableAsk('answer')
    const [first, , third] = ANSWER.citations!
    vi.mocked(streamAsk).mockImplementation(async (_id, _request, onEvent) => {
      onEvent({ event: 'delta', data: { text: 'It ends there ⟦1⟧' } })
      // The first quote is on the second page.
      onEvent({ event: 'citation', data: { ...third, n: 1 } })
      await Promise.resolve()
      onEvent({ event: 'citation', data: { ...first, n: 2 } })
      onEvent({
        event: 'done',
        data: {
          messageId: 'm9',
          found: true,
          answer: 'It ends there ⟦1⟧',
          modelId: 'stub',
          durationMs: 1,
        },
      })
    })
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    const scroller = wrapper.get('.page-scroller').element as HTMLElement
    const firstPage = wrapper.get(hook('analysis-editor-page')).element as HTMLElement
    expect(scroller.scrollTop).toBe(0)

    await wrapper.get(hook('ask-composer-input')).setValue('What are the last words?')
    await wrapper.get(hook('ask-run-btn')).trigger('submit')
    await flushPromises()

    // The page went down to the first quote, and did not come back up for the second.
    expect(scroller.scrollTop).toBeGreaterThan(parseFloat(firstPage.style.height))
    expect(useAskStore(pinia).focus).toMatchObject({ n: 1 })
    wrapper.unmount()
  })

  it('does not move the page for a conversation read back', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect((wrapper.get('.page-scroller').element as HTMLElement).scrollTop).toBe(0)
    expect(useAskStore(pinia).focus).toBeNull()
    wrapper.unmount()
  })

  it('turns to the page of a citation in Side by side, and leaves the Overview for it', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    await showView(wrapper, 'twin')
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('1')
    await wrapper.get(`${hook('ask-source')}[data-n="3"]`).trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('2')
    // The citation without marks goes to its block, back on the first page.
    await wrapper.get(`${hook('ask-source')}[data-n="2"]`).trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('1')

    await showView(wrapper, 'overview')
    await wrapper.get(`${hook('ask-source')}[data-n="1"]`).trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-view]').attributes('data-view')).toBe('page')
    wrapper.unmount()
  })

  it('where no model writes, lights the blocks of the sections read and goes to them', async () => {
    enableAsk('find', [QUESTION, FOUND])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    expect(wrapper.get(hook('ask-panel')).attributes('data-level')).toBe('find')
    expect(wrapper.get(hook('ask-turn')).attributes('data-level')).toBe('find')
    expect(wrapper.find(hook('ask-find-note')).exists()).toBe(true)
    // The elements of the section read, and only them.
    expect(wrapper.get(block('#/texts/2')).classes()).toContain('block--highlight')
    expect(wrapper.get(block('2:1')).classes()).toContain('block--highlight')
    expect(wrapper.get(block('#/texts/1')).classes()).not.toContain('block--highlight')
    expect(wrapper.find(hook('ask-mark')).exists()).toBe(false)

    // The result goes to its section: in Side by side, to its page.
    await showView(wrapper, 'twin')
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('1')
    await wrapper.get(`${hook('ask-candidate')} .candidate-main`).trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('2')

    await wrapper.setProps({ askOpen: false })
    await flushPromises()
    expect(wrapper.find('.block--highlight').exists()).toBe(false)
    wrapper.unmount()
  })

  it('asks inside the section of the selected block, until the selection goes', async () => {
    enableAsk()
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('document')

    // A paragraph under a heading: the heading is its section.
    await wrapper.get(block('2:1')).trigger('click')
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('#/texts/2')
    expect(wrapper.get(hook('ask-scope')).text()).toBe('Second section')
    // A heading is its own section.
    await wrapper.get(block('#/texts/0')).trigger('click')
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('#/texts/0')

    // Escape drops the selection first, and the scope with it; then it closes Ask.
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe('document')
    expect(wrapper.emitted('update:askOpen')).toBeUndefined()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(wrapper.emitted('update:askOpen')).toEqual([[false]])
    wrapper.unmount()
  })

  it('closes Ask from its own button', async () => {
    enableAsk()
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    await wrapper.get(hook('ask-close')).trigger('click')
    expect(wrapper.emitted('update:askOpen')).toEqual([[false]])
    wrapper.unmount()
  })

  it('forgets the conversation when the page is left', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    const ask = useAskStore(pinia)
    expect(ask.turns).toHaveLength(1)
    wrapper.unmount()
    expect(ask.turns).toEqual([])
    expect(ask.analysisId).toBeNull()
  })

  it('has no detectable Axe violations with a block selected, in each view and with Ask open', async () => {
    enableAsk('answer', [QUESTION, ANSWER])
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()

    await wrapper.get(block('#/texts/1')).trigger('click')
    expect(await axeViolations(wrapper.element)).toEqual([])

    await showView(wrapper, 'twin')
    expect(await axeViolations(wrapper.element)).toEqual([])

    await showView(wrapper, 'overview')
    expect(await axeViolations(wrapper.element)).toEqual([])
    wrapper.unmount()
  })
})
