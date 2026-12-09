// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import type { Analysis } from '../../../shared/types'
import { fetchDocumentTree } from '../../document'
import { useFeatureFlagStore } from '../../feature-flags/store'
import { fetchPageReviews, unverifyPage, verifyPage } from '../../page-review/api'
import { runReasoning } from '../../reasoning/api'
import { useReasoningStore } from '../../reasoning/store'
import AnalysisWorkspace from './AnalysisWorkspace.vue'

vi.mock('../../reasoning/api', () => ({ runReasoning: vi.fn() }))
vi.mock('../../page-review/api', () => ({
  fetchPageReviews: vi.fn(),
  verifyPage: vi.fn(),
  unverifyPage: vi.fn(),
}))
vi.mock('vue-router', () => ({ onBeforeRouteLeave: vi.fn() }))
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

const TRACE = {
  answer: 'It is about guides.',
  converged: true,
  totalDurationMs: 100,
  tokensIn: 0,
  tokensOut: 0,
  modelId: 'model-x',
  steps: [
    {
      id: 's1',
      kind: 'read' as const,
      title: 'Read the first paragraph',
      summary: 'x',
      durationMs: 50,
      tokenCount: 0,
      citations: ['#/texts/1'],
      payload: { canAnswer: false, iteration: 1, sectionRef: '#/texts/1' },
    },
    {
      id: 's2',
      kind: 'read' as const,
      title: 'Read the second section',
      summary: 'y',
      durationMs: 50,
      tokenCount: 0,
      citations: ['#/texts/2', '2:1'],
      payload: { canAnswer: true, iteration: 2, sectionRef: '#/texts/2' },
    },
  ],
}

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

function enableAsk(): void {
  const flags = useFeatureFlagStore(pinia)
  flags.loaded = true
  flags.reasoningAvailable = true
  flags.askVisible = true
}

/** The workspace in read mode, as the analysis page mounts it before Edit. */
function mountViewer(props: Record<string, unknown> = {}): VueWrapper {
  return mount(AnalysisWorkspace, {
    props: { analysis: ANALYSIS, editing: false, ...props },
    global: { plugins: [pinia], stubs: { PageRaster: true } },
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
    [{ pagesJson: null }, ["Aucune analyse — lancez d'abord un parse."]],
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

  it('has no Ask drawer when the reasoning flag is off', async () => {
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect(wrapper.find(hook('ask-panel')).exists()).toBe(false)
    expect(wrapper.find(hook('trace-panel')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('opens the Ask drawer and the trace, and links a step with the elements it read', async () => {
    enableAsk()
    vi.mocked(runReasoning).mockResolvedValue(TRACE)
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    expect(wrapper.find(hook('ask-panel')).exists()).toBe(true)
    // No question asked yet: the trace strip leaves the stage its full height.
    expect(wrapper.find(hook('trace-panel')).exists()).toBe(false)

    await wrapper.get(hook('ask-composer-input')).setValue('What is it about?')
    await wrapper.get(hook('ask-run-btn')).trigger('click')
    await flushPromises()
    expect(runReasoning).toHaveBeenCalledWith('doc-1', 'What is it about?', undefined)

    // The first step is selected with the run: what it read is pointed out.
    expect(wrapper.get(block('#/texts/1')).classes()).toContain('block--highlight')
    expect(wrapper.get(block('#/texts/2')).classes()).not.toContain('block--highlight')

    // In Side by side, a step on the second page turns to it.
    await showView(wrapper, 'twin')
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('1')
    await wrapper.findAll(hook('trace-row'))[1].trigger('click')
    await flushPromises()
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('2')
    expect(wrapper.get(block('#/texts/2')).classes()).toContain('block--highlight')
    expect(wrapper.get(block('2:1')).classes()).toContain('block--highlight')

    // And back: picking an element finds the step that read it.
    const reasoning = useReasoningStore(pinia)
    await wrapper.get(hook('page-prev')).trigger('click')
    await wrapper.get(block('#/texts/1')).trigger('click')
    expect(reasoning.selectedStepId).toBe('s1')

    // Closing the drawer hides the trace and its marks.
    await wrapper.setProps({ askOpen: false })
    await flushPromises()
    expect(wrapper.find(hook('trace-panel')).exists()).toBe(false)
    expect(wrapper.find('.block--highlight').exists()).toBe(false)
    wrapper.unmount()
  })

  it('closes the Ask drawer from its own button', async () => {
    enableAsk()
    const wrapper = mountViewer({ askOpen: true })
    await flushPromises()
    await wrapper.get(hook('ask-close')).trigger('click')
    expect(wrapper.emitted('update:askOpen')).toEqual([[false]])
    wrapper.unmount()
  })

  it('has no detectable Axe violations with a block selected, in each view and with Ask open', async () => {
    enableAsk()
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
