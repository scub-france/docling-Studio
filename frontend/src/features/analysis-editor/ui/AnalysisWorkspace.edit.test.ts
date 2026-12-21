// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { createPinia, type Pinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import type { Analysis } from '../../../shared/types'
import AnalysisWorkspace from './AnalysisWorkspace.vue'
import AnalysisEditorToolbar from './AnalysisEditorToolbar.vue'
import {
  fetchAnalysisEditHistory,
  fetchAnalysisEditor,
  previewAnalysisEdits,
  saveAnalysisEdits,
  setAnalysisEditActive,
} from '../api'
import { fetchAskThread } from '../../ask/api'
import { fetchDocumentTree } from '../../document'
import { useFeatureFlagStore } from '../../feature-flags/store'
import { fetchPageReviews } from '../../page-review/api'
import { useAnalysisEditorStore } from '../store'

vi.mock('../api', () => ({
  fetchAnalysisEditor: vi.fn(),
  fetchAnalysisEditHistory: vi.fn(),
  previewAnalysisEdits: vi.fn(),
  saveAnalysisEdits: vi.fn(),
  setAnalysisEditActive: vi.fn(),
}))
vi.mock('vue-router', async () => {
  const { RouterLinkStub: RouterLink } = await import('@vue/test-utils')
  return { onBeforeRouteLeave: vi.fn(), RouterLink }
})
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
// The PDF is never fetched: the page is drawn from its boxes alone. The
// outline as parsed comes from the mock below.
vi.mock('../../document', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../document')>()
  const vue = await import('vue')
  return {
    ...actual,
    fetchDocumentTree: vi.fn().mockResolvedValue([]),
    usePdfDocument: () => ({ document: vue.shallowRef(null), failed: vue.ref(false) }),
  }
})

const HEADING = {
  id: 'analysis-1:#/texts/0',
  selfRef: '#/texts/0',
  parentId: null,
  type: 'section_header',
  text: 'Introduction',
  headingLevel: 1,
  children: [],
  provenance: [{ page: 1, bbox: [10, 10, 90, 20] }],
  editable: true,
  supportedOperations: ['replaceText', 'setHeadingLevel', 'deleteElement'],
  nonEditableReason: null,
}
const FIRST = {
  ...HEADING,
  id: 'analysis-1:#/texts/1',
  selfRef: '#/texts/1',
  type: 'text',
  text: 'Accessible paragraph',
  headingLevel: null,
  provenance: [{ page: 1, bbox: [10, 30, 90, 50] }],
  supportedOperations: [
    'replaceText',
    'mergeText',
    'moveElement',
    'deleteElement',
    'deleteElements',
  ],
}
const SECOND = {
  ...FIRST,
  id: 'analysis-1:#/texts/2',
  selfRef: '#/texts/2',
  text: 'Second paragraph',
  provenance: [{ page: 1, bbox: [10, 60, 90, 80] }],
}
const ELEMENTS = [HEADING, FIRST, SECOND]

const PAGES = [
  {
    page_number: 1,
    width: 100,
    height: 100,
    elements: ELEMENTS.map((element) => ({
      type: element.type,
      bbox: element.provenance[0].bbox,
      content: element.text,
      level: element.headingLevel ?? 0,
      self_ref: element.selfRef,
    })),
  },
]

const editorResponse = {
  model: { baseAnalysisId: 'analysis-1', elements: ELEMENTS },
  tree: [],
  readingOrder: ELEMENTS.map((element) => element.id),
  result: { contentMarkdown: '## Introduction', pagesJson: JSON.stringify(PAGES) },
  appliedThroughSequence: 0,
  chunksStale: false,
}

/** The analysis the page hands the workspace: its pages are the draft's. */
const ANALYSIS: Analysis = {
  id: 'analysis-1',
  documentId: 'doc-1',
  documentFilename: 'guide.pdf',
  status: 'COMPLETED',
  contentMarkdown: '## Introduction',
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

/** The toolbar and the workspace while editing, wired as the analysis page wires them. */
const Harness = defineComponent({
  setup() {
    const historyOpen = ref(false)
    return () =>
      h('div', [
        h(AnalysisEditorToolbar, {
          historyOpen: historyOpen.value,
          onToggleHistory: () => (historyOpen.value = !historyOpen.value),
        }),
        h(AnalysisWorkspace, {
          analysis: ANALYSIS,
          editing: true,
          historyOpen: historyOpen.value,
          'onUpdate:historyOpen': (value: boolean) => (historyOpen.value = value),
        }),
      ])
  },
})

/** The verification of ANALYSIS with its one page verified, changed since or not. */
function reviewState(modifiedSince: boolean) {
  return {
    analysisId: ANALYSIS.id,
    pageCount: 1,
    verifiedCount: modifiedSince ? 0 : 1,
    pages: [{ pageNumber: 1, verifiedAt: '2026-01-02T00:00:00Z', modifiedSince }],
  }
}

async function mountEditor(response: object = editorResponse, history: unknown[] = []) {
  vi.mocked(fetchAnalysisEditor).mockResolvedValue(response as never)
  vi.mocked(fetchAnalysisEditHistory).mockResolvedValue(history as never)
  const pinia: Pinia = createPinia()
  const wrapper = mount(Harness, {
    global: { plugins: [pinia], stubs: { PageRaster: true } },
    attachTo: document.body,
  })
  await flushPromises()
  return { wrapper, store: useAnalysisEditorStore(pinia) }
}

const slug = (ref: string) => ref.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '')
const block = (ref: string) => `[data-e2e="analysis-editor-block-${slug(ref)}"]`
const station = (ref: string) => `[data-e2e="analysis-editor-station-${slug(ref)}"]`
const hook = (name: string) => `[data-e2e="${name}"]`

/** The workspace alone, reading until a test turns editing on. */
async function mountWorkspace(props: Record<string, unknown> = {}) {
  const pinia = createPinia()
  const wrapper = mount(AnalysisWorkspace, {
    props: { analysis: ANALYSIS, editing: false, ...props },
    global: { plugins: [pinia], stubs: { PageRaster: true } },
    attachTo: document.body,
  })
  await flushPromises()
  return { wrapper, store: useAnalysisEditorStore(pinia) }
}

async function showView(wrapper: VueWrapper, view: 'overview' | 'page' | 'twin') {
  await wrapper.get(hook(`analysis-view-${view}`)).trigger('click')
  await flushPromises()
}
const currentView = (wrapper: VueWrapper) => wrapper.get('[data-view]').attributes('data-view')

async function axeViolations(element: Element) {
  // jsdom has no canvas; axe then skips its icon-ligature check quietly.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const results = await axe.run(element, { rules: { 'color-contrast': { enabled: false } } })
  return results.violations
}

describe('AnalysisWorkspace, editing', () => {
  // A storage of its own per test: the reading-line switch is remembered there.
  const stored = new Map<string, string>()
  beforeEach(() => {
    stored.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => stored.get(key) ?? null,
      setItem: (key: string, value: string) => stored.set(key, value),
    })
    vi.mocked(fetchPageReviews).mockResolvedValue(reviewState(false))
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('has no detectable Axe violations with a block selected in each view and the history open', async () => {
    const { wrapper } = await mountEditor()

    // A block picked in Page view brings the block panel with it.
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-editor-details-panel')).exists()).toBe(true)
    expect(await axeViolations(wrapper.element)).toEqual([])

    await showView(wrapper, 'twin')
    expect(wrapper.find(hook('analysis-editor-text')).exists()).toBe(true)
    expect(await axeViolations(wrapper.element)).toEqual([])

    await showView(wrapper, 'overview')
    expect(await axeViolations(wrapper.element)).toEqual([])

    await showView(wrapper, 'page')
    await wrapper.get(hook('analysis-editor-history')).trigger('click')
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(true)
    expect(await axeViolations(wrapper.element)).toEqual([])
    wrapper.unmount()
  })

  it('opens on the element selected while reading, once loaded', async () => {
    vi.mocked(fetchAnalysisEditor).mockResolvedValue(editorResponse as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
    const { wrapper, store } = await mountWorkspace()
    await wrapper.get(block(SECOND.selfRef)).trigger('click')
    await wrapper.setProps({ editing: true })
    await flushPromises()

    expect(store.selectedElementId).toBe(SECOND.id)
    expect(wrapper.get(block(SECOND.selfRef)).attributes('aria-pressed')).toBe('true')
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('starts with nothing selected without an element to open on', async () => {
    const { wrapper, store } = await mountEditor()
    expect(store.selectedElementId).toBeNull()
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps the selection when the view changes', async () => {
    const { wrapper, store } = await mountEditor()
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(currentView(wrapper)).toBe('page')

    await showView(wrapper, 'twin')
    expect(currentView(wrapper)).toBe('twin')
    expect(wrapper.get(hook('analysis-view-twin')).attributes('aria-pressed')).toBe('true')
    expect(wrapper.get(block(FIRST.selfRef)).attributes('aria-pressed')).toBe('true')
    // The selected row of an editable element is its text field.
    expect(
      wrapper.find(`${hook('analysis-editor-twin-row-accessible-paragraph')} textarea`).exists(),
    ).toBe(true)

    await showView(wrapper, 'overview')
    expect(wrapper.get(block(FIRST.selfRef)).classes()).toContain('block--selected')
    // No bar in the Overview, and no page counter.
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-page-number')).exists()).toBe(false)

    await showView(wrapper, 'page')
    expect(store.selectedElementId).toBe(FIRST.id)
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('opens Side by side on a block clicked in the Overview', async () => {
    const { wrapper, store } = await mountEditor()
    await showView(wrapper, 'overview')
    expect(wrapper.get('[role="group"][aria-label="Page 1"]').text()).toContain('3 blocs')

    await wrapper.get(block(SECOND.selfRef)).trigger('click', { shiftKey: true })
    await flushPromises()
    expect(currentView(wrapper)).toBe('twin')
    // A click in the Overview always selects one block.
    expect(store.selectedElementId).toBe(SECOND.id)
    expect(store.mergeSelection).toEqual([])
    wrapper.unmount()
  })

  it('keeps the bar and the text off the page: a docked bar, a panel beside the scene', async () => {
    const { wrapper, store } = await mountEditor()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    // Nothing is laid over the page: the bar is not inside it.
    const barOnPage = `${hook('analysis-editor-page')} ${hook('analysis-editor-block-bar')}`
    expect(wrapper.find(barOnPage).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(true)
    // The panel came with the pick; Edit text puts the cursor in its field.
    const panel = wrapper.get(hook('analysis-editor-text-panel'))
    expect(document.activeElement).not.toBe(panel.get(hook('analysis-editor-text')).element)
    await wrapper.get(hook('analysis-editor-edit-text')).trigger('click')
    await flushPromises()

    expect(currentView(wrapper)).toBe('page')
    expect(wrapper.find(`.scene ${hook('analysis-editor-text-panel')}`).exists()).toBe(false)
    const field = panel.get(hook('analysis-editor-text'))
    expect((field.element as HTMLTextAreaElement).value).toBe('Accessible paragraph')
    expect(document.activeElement).toBe(field.element)

    await field.setValue('Edited')
    expect(store.pendingCommands).toEqual([
      { type: 'replaceText', elementId: FIRST.id, text: 'Edited' },
    ])

    // The panel stays open from block to block and follows the selection.
    await wrapper.get(block(SECOND.selfRef)).trigger('click')
    await flushPromises()
    const next = wrapper.get(hook('analysis-editor-text')).element as HTMLTextAreaElement
    expect(next.value).toBe('Second paragraph')
    expect(wrapper.get(hook('analysis-editor-details-panel')).text()).toContain('#/texts/2')

    await wrapper.get(hook('analysis-editor-text-done')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    // The block stays selected: only the panel closed.
    expect(store.selectedElementId).toBe(SECOND.id)
    wrapper.unmount()
  })

  it('offers Save and Discard only while there is something to save', async () => {
    const { wrapper } = await mountEditor()
    expect(wrapper.find(hook('analysis-editor-save')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-discard')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-unsaved')).exists()).toBe(false)

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get(hook('analysis-editor-text')).setValue('Edited')
    expect(wrapper.get(hook('analysis-editor-unsaved')).text()).toBe(
      '1 modification non enregistrée',
    )
    expect(wrapper.get(hook('analysis-editor-save')).classes()).toContain('ui-btn--primary')

    await wrapper.get(hook('analysis-editor-discard')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-save')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps the block panel to Page view: it steps aside in Side by side and comes back', async () => {
    const { wrapper } = await mountEditor()
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(true)

    // The row shows the text there: the panel would repeat it.
    await showView(wrapper, 'twin')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)

    await showView(wrapper, 'page')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('shows one drawer on the right at a time: the block panel or the history', async () => {
    const { wrapper } = await mountEditor()
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-editor-details-panel')).exists()).toBe(true)

    await wrapper.get(hook('analysis-editor-history')).trigger('click')
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)

    // The history was opened on purpose: picking another block leaves it there.
    await wrapper.get(block(SECOND.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)

    await wrapper.get(hook('analysis-editor-details')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('stops following the selection once the panel is closed by hand, until it is asked for', async () => {
    const { wrapper } = await mountEditor()
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get(hook('analysis-editor-text-done')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    expect(localStorage.getItem('docling-block-panel')).toBe('off')

    await wrapper.get(block(SECOND.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)

    await wrapper.get(hook('analysis-editor-details')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(true)
    expect(localStorage.getItem('docling-block-panel')).toBe('on')
    wrapper.unmount()
  })

  it('does not open the panel for a block picked in Side by side, where the row shows its text', async () => {
    const { wrapper } = await mountEditor()
    await showView(wrapper, 'twin')
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await flushPromises()
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('moves a row by dragging its grip in Side by side, and shows the new order at once', async () => {
    // The server has not answered yet: what shows is the order asked for.
    vi.mocked(previewAnalysisEdits).mockReturnValueOnce(new Promise(() => {}) as never)
    const { wrapper, store } = await mountEditor()
    await showView(wrapper, 'twin')
    const rowIds = () =>
      wrapper.findAll('[data-row-id]').map((row) => row.attributes('data-row-id'))
    expect(rowIds()).toEqual([HEADING.id, FIRST.id, SECOND.id])
    // The heading cannot move: no grip on its row.
    const grips = wrapper.findAll(hook('analysis-editor-twin-grip'))
    expect(grips).toHaveLength(2)

    const dataTransfer = {
      setData: vi.fn(),
      setDragImage: vi.fn(),
      effectAllowed: '',
      dropEffect: '',
    }
    const first = wrapper.findAll('[data-row-id]')[1]
    await grips[1].trigger('dragstart', { dataTransfer })
    // jsdom lays nothing out: a pointer above 0 is the upper half of the row.
    await first.trigger('dragover', { dataTransfer, clientY: -1 })
    expect(first.classes()).toContain('twin-row--drop-before')
    await first.trigger('drop', { dataTransfer })

    expect(store.pendingCommands).toEqual([
      { type: 'moveElement', elementId: SECOND.id, targetElementId: FIRST.id, placement: 'before' },
    ])
    // The order follows before the server has answered, and the moved element stays selected.
    expect(rowIds()).toEqual([HEADING.id, SECOND.id, FIRST.id])
    expect(store.selectedElementId).toBe(SECOND.id)
    expect(wrapper.find('.twin-row--drop-before').exists()).toBe(false)
    wrapper.unmount()
  })

  it('offers no grip while the analysis is read only', async () => {
    const { wrapper } = await mountWorkspace()
    await showView(wrapper, 'twin')
    expect(wrapper.find(hook('analysis-editor-twin-grip')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('types in the row itself in Side by side, where the bar offers no Edit text', async () => {
    const { wrapper, store } = await mountEditor()
    await showView(wrapper, 'twin')

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await flushPromises()
    expect(wrapper.find(hook('analysis-editor-edit-text')).exists()).toBe(false)
    const field = wrapper.get(hook('analysis-editor-text'))
    await field.setValue('Edited')
    expect(store.pendingCommands).toEqual([
      { type: 'replaceText', elementId: FIRST.id, text: 'Edited' },
    ])
    wrapper.unmount()
  })

  it('says so when a block cannot be edited, instead of an empty bar', async () => {
    const TABLE = {
      ...FIRST,
      id: 'analysis-1:#/tables/0',
      selfRef: '#/tables/0',
      type: 'document_index',
      text: '| a | b |',
      provenance: [{ page: 1, bbox: [10, 84, 90, 96] }],
      editable: false,
      supportedOperations: [],
      nonEditableReason: 'Document index elements are not editable yet.',
    }
    const elements = [...ELEMENTS, TABLE]
    const pages = [
      {
        ...PAGES[0],
        elements: [
          ...PAGES[0].elements,
          {
            type: 'table',
            bbox: [10, 84, 90, 96],
            content: TABLE.text,
            level: 0,
            self_ref: TABLE.selfRef,
          },
        ],
      },
    ]
    const { wrapper } = await mountEditor({
      ...editorResponse,
      model: { baseAnalysisId: 'analysis-1', elements },
      readingOrder: elements.map((element) => element.id),
      result: { contentMarkdown: '', pagesJson: JSON.stringify(pages) },
    })

    await wrapper.get(block(TABLE.selfRef)).trigger('click')
    const bar = wrapper.get(hook('analysis-editor-block-bar'))
    // Its type has a name, not the raw Docling label.
    expect(bar.text()).toContain('Sommaire')
    expect(bar.get(hook('analysis-editor-not-editable')).text()).toBe('Non modifiable')
    expect(bar.find(hook('analysis-editor-edit-text')).exists()).toBe(false)
    expect(bar.find(hook('analysis-editor-delete')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('corrects a table in its workbench, beside its crop, and comes back with Escape', async () => {
    const GRID = {
      rowCount: 1,
      colCount: 2,
      cells: [0, 1].map((col) => ({
        row: 0,
        col,
        rowSpan: 1,
        colSpan: 1,
        text: col ? 'b' : 'a',
        columnHeader: false,
        rowHeader: false,
        bbox: [10 + col * 40, 84, 50 + col * 40, 96],
      })),
    }
    const TABLE = {
      ...FIRST,
      id: 'analysis-1:#/tables/0',
      selfRef: '#/tables/0',
      type: 'table',
      text: '| a | b |',
      provenance: [{ page: 1, bbox: [10, 84, 90, 96] }],
      editable: false,
      supportedOperations: ['editTable'],
      nonEditableReason: null,
      table: GRID,
    }
    const elements = [...ELEMENTS, TABLE]
    const pages = [
      {
        ...PAGES[0],
        elements: [
          ...PAGES[0].elements,
          {
            type: 'table',
            bbox: [10, 84, 90, 96],
            content: TABLE.text,
            level: 0,
            self_ref: '#/tables/0',
          },
        ],
      },
    ]
    const response = {
      ...editorResponse,
      model: { baseAnalysisId: 'analysis-1', elements },
      readingOrder: elements.map((element) => element.id),
      result: { contentMarkdown: '', pagesJson: JSON.stringify(pages) },
    }
    vi.mocked(previewAnalysisEdits).mockResolvedValue(response as never)
    const { wrapper, store } = await mountEditor(response)

    await wrapper.get(block(TABLE.selfRef)).trigger('click')
    const bar = wrapper.get(hook('analysis-editor-block-bar'))
    // A table is no longer "not editable": it has its own way in.
    expect(bar.find(hook('analysis-editor-not-editable')).exists()).toBe(false)
    expect(bar.find(hook('analysis-editor-edit-text')).exists()).toBe(false)

    await bar.get(hook('analysis-editor-edit-table')).trigger('click')
    await flushPromises()

    const bench = wrapper.get(hook('analysis-table-editor'))
    expect(bench.attributes('data-cols')).toBe('2')
    // The scene steps aside without being taken down: its view comes back as it was.
    expect((wrapper.get('[data-view]').element as HTMLElement).style.display).toBe('none')
    expect(wrapper.find(hook('analysis-editor-text-panel')).exists()).toBe(false)

    await bench.get(hook('analysis-table-cell-0-1')).trigger('click')
    await bench.get(hook('analysis-table-cell-input')).setValue('B')
    await bench.get(hook('analysis-table-insert-column')).trigger('click')
    await flushPromises()

    expect(store.pendingCommands).toEqual([
      {
        type: 'editTable',
        elementId: TABLE.id,
        operation: 'setCellText',
        row: 0,
        col: 1,
        text: 'B',
      },
      { type: 'editTable', elementId: TABLE.id, operation: 'insertColumn', col: 2 },
    ])
    // Structure corrections are previewed at once, not after a pause.
    expect(previewAnalysisEdits).toHaveBeenCalled()
    expect(wrapper.find(hook('analysis-editor-unsaved')).exists()).toBe(true)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()

    expect(wrapper.find(hook('analysis-table-editor')).exists()).toBe(false)
    expect((wrapper.get('[data-view]').element as HTMLElement).style.display).toBe('')
    // The table is still the selected block: Escape closed one thing only.
    expect(store.selectedElementId).toBe(TABLE.id)
    wrapper.unmount()
    // The preview of this test must not answer the tests that follow.
    vi.mocked(previewAnalysisEdits).mockReset()
  })

  it('outlines every block when asked, and remembers it', async () => {
    const { wrapper } = await mountEditor()
    expect(wrapper.findAll('.block--shown')).toHaveLength(0)

    await wrapper.get(hook('analysis-show-blocks-toggle')).trigger('click')
    expect(wrapper.findAll('.block--shown')).toHaveLength(ELEMENTS.length)
    expect(localStorage.getItem('docling-show-blocks')).toBe('on')

    await wrapper.get(hook('analysis-show-blocks-toggle')).trigger('click')
    expect(wrapper.findAll('.block--shown')).toHaveLength(0)
    wrapper.unmount()
  })

  it('shows the outline as parsed until the draft brings its own', async () => {
    vi.mocked(fetchDocumentTree).mockResolvedValue([
      { ref: HEADING.selfRef, type: 'section_header', label: 'As parsed', children: [] },
    ])
    let resolve: (value: unknown) => void = () => {}
    vi.mocked(fetchAnalysisEditor).mockReturnValue(new Promise((done) => (resolve = done)) as never)
    const { wrapper } = await mountWorkspace({ editing: true })
    await wrapper.get(hook('analysis-structure-toggle')).trigger('click')
    await flushPromises()

    // The draft is still on its way: the drawer is not empty meanwhile.
    const rows = () => wrapper.findAll(hook('analysis-structure-row')).map((row) => row.text())
    expect(rows()).toEqual(['HAs parsed'])

    resolve({
      ...editorResponse,
      tree: [{ elementId: HEADING.id, type: 'section_header', label: 'Edited', children: [] }],
    })
    await flushPromises()
    expect(rows()).toEqual(['HEdited'])
    wrapper.unmount()
  })

  it('keeps the outline as parsed when the draft cannot be loaded', async () => {
    vi.mocked(fetchDocumentTree).mockResolvedValue([
      { ref: HEADING.selfRef, type: 'section_header', label: 'As parsed', children: [] },
    ])
    vi.mocked(fetchAnalysisEditor).mockRejectedValue(new Error('500: editor unavailable'))
    const { wrapper } = await mountWorkspace({ editing: true })
    await wrapper.get(hook('analysis-structure-toggle')).trigger('click')
    await flushPromises()
    expect(wrapper.findAll(hook('analysis-structure-row')).map((row) => row.text())).toEqual([
      'HAs parsed',
    ])
    wrapper.unmount()
  })

  it('opens the structure of the draft from the dock; a row selects its element', async () => {
    const tree = [
      {
        elementId: HEADING.id,
        type: 'section_header',
        label: 'Introduction',
        children: [
          { elementId: FIRST.id, type: 'text', label: 'Accessible paragraph', children: [] },
        ],
      },
    ]
    const { wrapper, store } = await mountEditor({ ...editorResponse, tree })
    expect(wrapper.find(hook('analysis-structure')).exists()).toBe(false)

    await wrapper.get(hook('analysis-structure-toggle')).trigger('click')
    const drawer = wrapper.get(hook('analysis-structure'))
    expect(drawer.findAll(hook('analysis-structure-row')).map((row) => row.text())).toEqual([
      'HIntroduction',
    ])

    await drawer.get(hook('analysis-structure-filter-all')).trigger('click')
    await drawer.findAll(hook('analysis-structure-row'))[1].trigger('click')
    await flushPromises()
    expect(store.selectedElementId).toBe(FIRST.id)
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(true)

    await drawer.get(hook('analysis-structure-close')).trigger('click')
    expect(wrapper.find(hook('analysis-structure')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('moves a block one step earlier or later in the reading order', async () => {
    // The server has not answered yet: each step counts from the order the last one gave.
    vi.mocked(previewAnalysisEdits).mockReturnValueOnce(new Promise(() => {}) as never)
    const { wrapper, store } = await mountEditor()
    const earlier = () => wrapper.get(hook('analysis-editor-move-earlier'))
    const later = () => wrapper.get(hook('analysis-editor-move-later'))

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await earlier().trigger('click')
    await later().trigger('click')
    expect(store.pendingCommands).toEqual([
      {
        type: 'moveElement',
        elementId: FIRST.id,
        targetElementId: HEADING.id,
        placement: 'before',
      },
      // Now first of the page, one step later puts it back after the heading.
      { type: 'moveElement', elementId: FIRST.id, targetElementId: HEADING.id, placement: 'after' },
    ])

    // The last block has nowhere later to go.
    await wrapper.get(block(SECOND.selfRef)).trigger('click')
    expect(earlier().attributes('disabled')).toBeUndefined()
    expect(later().attributes('disabled')).toBeDefined()

    // A heading here does not support moves: no arrows, rather than two dead ones.
    await wrapper.get(block(HEADING.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-editor-move-earlier')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-move-later')).exists()).toBe(false)
    await wrapper.get(block(SECOND.selfRef)).trigger('click')

    // Without the reading line, the bar does not offer to move.
    await wrapper.get(hook('analysis-editor-reading-order-toggle')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-move-earlier')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('adds a block to the selection with Shift-click, merges it and veils the merged box', async () => {
    const { wrapper, store } = await mountEditor()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(store.selectedElementId).toBe(FIRST.id)
    await wrapper.get(block(SECOND.selfRef)).trigger('click', { shiftKey: true })
    expect(store.mergeSelection).toEqual([FIRST.id, SECOND.id])
    expect(wrapper.get(hook('analysis-editor-selection-count')).text()).toBe(
      '2 élément(s) sélectionné(s)',
    )

    // A second additive click takes the block out again.
    await wrapper.get(block(SECOND.selfRef)).trigger('click', { metaKey: true })
    expect(store.mergeSelection).toEqual([])
    expect(store.selectedElementId).toBe(FIRST.id)

    await wrapper.get(block(SECOND.selfRef)).trigger('click', { ctrlKey: true })
    await wrapper.get(hook('analysis-editor-merge')).trigger('click')
    expect(store.pendingCommands).toEqual([
      { type: 'mergeText', elementIds: [FIRST.id, SECOND.id], separator: ' ' },
    ])
    expect(wrapper.get('.scene-veil').text()).toBe('Fusionné')
    expect(wrapper.find(`${block(FIRST.selfRef)} .edit-dot`).exists()).toBe(true)
    wrapper.unmount()
  })

  it('changes a heading level from the block bar', async () => {
    const { wrapper, store } = await mountEditor()

    await wrapper.get(block(HEADING.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-editor-edit-text')).exists()).toBe(true)
    await wrapper.get(hook('analysis-editor-heading-level')).setValue('2')

    expect(store.pendingCommands).toEqual([
      { type: 'setHeadingLevel', elementId: HEADING.id, level: 2 },
    ])
    wrapper.unmount()
  })

  it('ranks the stations of the reading line and flags a step back up the page', async () => {
    const { wrapper, store } = await mountEditor()
    const rankOf = (ref: string) => wrapper.get(station(ref)).text()

    expect([HEADING, FIRST, SECOND].map((element) => rankOf(element.selfRef))).toEqual([
      '1',
      '2',
      '3',
    ])
    expect(wrapper.find('.thread-back').exists()).toBe(false)

    store.preview = { ...editorResponse, readingOrder: [HEADING.id, SECOND.id, FIRST.id] } as never
    await flushPromises()
    expect([HEADING, FIRST, SECOND].map((element) => rankOf(element.selfRef))).toEqual([
      '1',
      '3',
      '2',
    ])
    expect(wrapper.find('.thread-back').exists()).toBe(true)
    expect(wrapper.get(station(FIRST.selfRef)).classes()).toContain('station--back')

    // A station selects its block; hovering one lights the other.
    await wrapper.get(station(SECOND.selfRef)).trigger('click')
    expect(store.selectedElementId).toBe(SECOND.id)
    await wrapper.get(station(FIRST.selfRef)).trigger('mouseenter')
    expect(wrapper.get(block(FIRST.selfRef)).classes()).toContain('block--hot')
    await wrapper.get(block(HEADING.selfRef)).trigger('mouseenter')
    expect(wrapper.get(station(HEADING.selfRef)).classes()).toContain('station--hot')

    const toggle = wrapper.get(hook('analysis-editor-reading-order-toggle'))
    expect(toggle.attributes('aria-checked')).toBe('true')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-checked')).toBe('false')
    expect(wrapper.find('.station').exists()).toBe(false)
    expect(stored.get('docling-reading-line')).toBe('off')
    wrapper.unmount()
  })

  it('lists an element with no box after the element read before it', async () => {
    const note = {
      ...SECOND,
      id: 'analysis-1:#/texts/3',
      selfRef: '#/texts/3',
      text: 'Floating note',
      provenance: [],
    }
    const { wrapper } = await mountEditor({
      ...editorResponse,
      model: { baseAnalysisId: 'analysis-1', elements: [HEADING, FIRST, note, SECOND] },
      readingOrder: [HEADING.id, FIRST.id, note.id, SECOND.id],
    })
    await showView(wrapper, 'twin')

    const rows = wrapper.findAll('[data-row-id]').map((row) => row.attributes('data-e2e'))
    expect(rows).toEqual([
      'analysis-editor-twin-row-introduction',
      'analysis-editor-twin-row-accessible-paragraph',
      'analysis-editor-twin-row-floating-note',
      'analysis-editor-twin-row-second-paragraph',
    ])
    expect(wrapper.find(station('#/texts/3')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('swaps the rows of Side by side for the Markdown with the switch', async () => {
    const { wrapper } = await mountEditor()
    await showView(wrapper, 'twin')
    const toggle = wrapper.get(hook('analysis-editor-markdown-switch'))
    expect(toggle.attributes('aria-checked')).toBe('false')

    await toggle.trigger('click')
    expect(toggle.attributes('aria-checked')).toBe('true')
    expect(wrapper.get(hook('analysis-editor-markdown')).text()).toBe('## Introduction')
    expect(wrapper.find('[data-row-id]').exists()).toBe(false)
    wrapper.unmount()
  })

  it("shows the Markdown as parsed until the draft is there, then the draft's", async () => {
    let resolve: (value: unknown) => void = () => {}
    vi.mocked(fetchAnalysisEditor).mockReturnValue(new Promise((done) => (resolve = done)) as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
    const wrapper = mount(Harness, {
      global: { plugins: [createPinia()], stubs: { PageRaster: true } },
    })
    await flushPromises()

    // The analysis as parsed holds the scene meanwhile, with its own Markdown.
    await showView(wrapper, 'twin')
    await wrapper.get(hook('analysis-editor-markdown-switch')).trigger('click')
    expect(wrapper.get(hook('analysis-editor-markdown')).text()).toBe('## Introduction')

    // The draft arrives: its Markdown takes over, in place.
    resolve({
      ...editorResponse,
      result: { ...editorResponse.result, contentMarkdown: '## Edited introduction' },
    })
    await flushPromises()
    expect(wrapper.get(hook('analysis-editor-markdown')).text()).toBe('## Edited introduction')
    wrapper.unmount()
  })

  it('draws every page in one column and counts them', async () => {
    const second = {
      ...PAGES[0],
      page_number: 2,
      elements: [{ ...PAGES[0].elements[2], self_ref: '#/texts/9' }],
    }
    const { wrapper } = await mountEditor({
      ...editorResponse,
      result: { ...editorResponse.result, pagesJson: JSON.stringify([PAGES[0], second]) },
    })

    const frames = wrapper.findAll(hook('analysis-editor-page'))
    expect(frames.map((frame) => frame.attributes('data-page'))).toEqual(['1', '2'])
    expect(wrapper.get(hook('analysis-editor-page-number')).text()).toBe('1 / 2')
    expect(wrapper.get(hook('page-prev')).attributes('disabled')).toBeDefined()
    expect(wrapper.get(hook('page-next')).attributes('disabled')).toBeUndefined()

    // Side by side turns one page at a time.
    await showView(wrapper, 'twin')
    await wrapper.get(hook('page-next')).trigger('click')
    expect(wrapper.get(hook('analysis-editor-page')).attributes('data-page')).toBe('2')
    expect(wrapper.get(hook('analysis-editor-page-number')).text()).toBe('2 / 2')
    wrapper.unmount()
  })

  it('offers revert and reapply for a saved history entry in the history drawer', async () => {
    const entry = {
      id: 'command-1',
      sequence: 1,
      commandVersion: 1,
      commandType: 'replaceText',
      payload: { elementId: FIRST.id, text: 'Accessible paragraph' },
      commandHash: 'hash',
      createdAt: '2026-01-01T00:00:00Z',
      active: true,
    }
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValueOnce([entry] as never)
    const { wrapper } = await mountEditor({ ...editorResponse, appliedThroughSequence: 1 }, [entry])
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([{ ...entry, active: false }] as never)
    vi.mocked(setAnalysisEditActive).mockResolvedValue({
      ...editorResponse,
      appliedThroughSequence: 2,
    } as never)

    const historyButton = wrapper.get(hook('analysis-editor-history'))
    expect(historyButton.attributes('aria-expanded')).toBe('false')
    await historyButton.trigger('click')
    expect(historyButton.attributes('aria-expanded')).toBe('true')
    await wrapper.get(hook('analysis-editor-history-toggle-1')).trigger('click')
    await flushPromises()

    expect(setAnalysisEditActive).toHaveBeenCalledWith(
      'doc-1',
      { sequence: 1, active: false, expectedAppliedThroughSequence: 1 },
      'analysis-1',
    )
    expect(wrapper.get(hook('analysis-editor-history-toggle-1')).text()).toBe('Réappliquer')

    await wrapper.get(hook('analysis-editor-history-close')).trigger('click')
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('draws what Ask quotes on the draft, by its refs, and reads the thread again after a save', async () => {
    vi.mocked(fetchAnalysisEditor).mockResolvedValue(editorResponse as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
    const cite = (n: number, ref: string, marks: object[]) => ({
      n,
      ref,
      label: 'text',
      sectionRef: HEADING.selfRef,
      sectionTitle: 'Introduction',
      page: 1,
      bbox: null,
      quote: `quote ${n}`,
      verified: true,
      marks,
    })
    const answer = {
      id: 'm1',
      role: 'assistant' as const,
      content: 'It is accessible ⟦1⟧, twice ⟦2⟧.',
      createdAt: '2026-12-09T10:00:04Z',
      level: 'answer' as const,
      found: true,
      citations: [
        cite(1, FIRST.selfRef, [{ page: 1, rect: [0.1, 0.3, 0.9, 0.35] }]),
        cite(2, SECOND.selfRef, []),
      ],
      stale: false,
    }
    const question = { id: 'u1', role: 'user' as const, content: 'Is it?', createdAt: '' }
    vi.mocked(fetchAskThread).mockResolvedValue({
      analysisId: ANALYSIS.id,
      messages: [question, answer],
    })
    const pinia = createPinia()
    const flags = useFeatureFlagStore(pinia)
    flags.loaded = true
    flags.askVisible = true
    flags.askLevel = 'answer'
    const wrapper = mount(AnalysisWorkspace, {
      props: { analysis: ANALYSIS, editing: true, askOpen: true },
      global: { plugins: [pinia], stubs: { PageRaster: true } },
      attachTo: document.body,
    })
    await flushPromises()
    const store = useAnalysisEditorStore(pinia)
    expect(wrapper.attributes('data-draft')).toBe('ready')

    // The words placed on the page, and the block of the citation that has none.
    expect(wrapper.find(`${hook('ask-mark')}[data-n="1"]`).exists()).toBe(true)
    expect(wrapper.get(block(SECOND.selfRef)).classes()).toContain('block--cited')
    expect(wrapper.get(block(FIRST.selfRef)).classes()).not.toContain('block--cited')
    expect(wrapper.findAll(hook('ask-flag')).map((flag) => flag.text())).toEqual(['1', '2'])

    // A block picked in the draft: its section is the scope, and Ask keeps the right side.
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(store.selectedElementId).toBe(FIRST.id)
    expect(wrapper.get(hook('ask-scope')).attributes('data-scope')).toBe(HEADING.selfRef)
    expect(wrapper.get(hook('ask-scope')).text()).toBe('Introduction')
    expect(wrapper.find(hook('analysis-editor-details-panel')).exists()).toBe(false)

    // A citation pointed at goes to its block without selecting it.
    await wrapper.get(`${hook('ask-source')}[data-n="2"]`).trigger('click')
    await flushPromises()
    expect(store.selectedElementId).toBe(FIRST.id)

    // A saved edit can leave an answer behind: the thread says so.
    expect(fetchAskThread).toHaveBeenCalledTimes(1)
    vi.mocked(fetchAskThread).mockResolvedValue({
      analysisId: ANALYSIS.id,
      messages: [question, { ...answer, stale: true }],
    })
    store.saved = { ...store.saved!, appliedThroughSequence: 1 }
    await flushPromises()
    expect(fetchAskThread).toHaveBeenCalledTimes(2)
    expect(wrapper.get(hook('ask-turn')).text()).toContain('L’analyse a été modifiée')
    wrapper.unmount()
  })

  it('holds the verified mark of a page while it has unsaved edits, and reads it again once saved', async () => {
    vi.mocked(saveAnalysisEdits).mockResolvedValue({} as never)
    const { wrapper } = await mountEditor()
    const mark = () => wrapper.get(hook('analysis-page-review-toggle'))
    expect(mark().attributes('data-review')).toBe('verified')
    expect(mark().attributes('disabled')).toBeUndefined()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get(hook('analysis-editor-edit-text')).trigger('click')
    await flushPromises()
    await wrapper.get(hook('analysis-editor-text')).setValue('Edited')

    // What the page shows is no longer what was verified, nor what is saved.
    expect(mark().attributes('data-review')).toBe('modified')
    expect(mark().attributes('disabled')).toBeDefined()

    vi.mocked(fetchAnalysisEditor).mockResolvedValue({
      ...editorResponse,
      appliedThroughSequence: 1,
    } as never)
    vi.mocked(fetchPageReviews).mockResolvedValue(reviewState(true))
    await wrapper.get(hook('analysis-editor-save')).trigger('click')
    await flushPromises()

    expect(fetchPageReviews).toHaveBeenCalledTimes(2)
    expect(mark().attributes('data-review')).toBe('modified')
    // Saved: the page can be verified again.
    expect(mark().attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('keeps the editor and the pending edits on screen when a save is rejected', async () => {
    vi.mocked(saveAnalysisEdits).mockRejectedValue(new Error('422: text is too long'))
    const { wrapper } = await mountEditor()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get(hook('analysis-editor-edit-text')).trigger('click')
    await flushPromises()
    await wrapper.get(hook('analysis-editor-text')).setValue('Edited')
    expect(wrapper.get(hook('analysis-editor-unsaved')).text()).toBe(
      '1 modification non enregistrée',
    )

    await wrapper.get(hook('analysis-editor-save')).trigger('click')
    await flushPromises()

    const banner = wrapper.get(hook('analysis-editor-save-error'))
    expect(banner.text()).toContain("Le serveur a refusé l'enregistrement.")
    expect(banner.text()).toContain('422: text is too long')
    expect(wrapper.find(block(FIRST.selfRef)).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-unsaved')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-saved')).exists()).toBe(false)

    await wrapper.get(hook('analysis-editor-discard')).trigger('click')
    expect(wrapper.find(hook('analysis-editor-save-error')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-unsaved')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows a non-destructive conflict banner on 409 and reloads the latest revision on click', async () => {
    vi.mocked(fetchAnalysisEditor).mockResolvedValueOnce({
      ...editorResponse,
      appliedThroughSequence: 1,
      headEditId: 'edit-1',
    } as never)
    const { wrapper, store } = await mountEditor()
    expect(store.headEditId).toBe('edit-1')

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get(hook('analysis-editor-edit-text')).trigger('click')
    await flushPromises()
    await wrapper.get(hook('analysis-editor-text')).setValue('My pending text')

    vi.mocked(saveAnalysisEdits).mockRejectedValueOnce(
      Object.assign(new Error('409: Another editor saved a newer revision.'), {
        status: 409 as const,
        info: {
          message: 'Another editor saved a newer revision.',
          currentHeadEditId: 'edit-2',
          expectedHeadEditId: 'edit-1',
        },
      }),
    )

    await wrapper.get(hook('analysis-editor-save')).trigger('click')
    await flushPromises()

    // Non-destructive: pending edits stay queued and the conflict banner explains why.
    const banner = wrapper.get(hook('analysis-editor-conflict'))
    expect(banner.text()).toContain('Un autre collaborateur')
    expect(wrapper.find(hook('analysis-editor-unsaved')).exists()).toBe(true)
    expect(store.pendingCommands).toHaveLength(1)

    vi.mocked(fetchAnalysisEditor).mockResolvedValueOnce({
      ...editorResponse,
      appliedThroughSequence: 2,
      headEditId: 'edit-2',
    } as never)

    await wrapper.get(hook('analysis-editor-conflict-reload')).trigger('click')
    await flushPromises()

    expect(wrapper.find(hook('analysis-editor-conflict')).exists()).toBe(false)
    expect(store.headEditId).toBe('edit-2')
    expect(store.saved?.appliedThroughSequence).toBe(2)
    wrapper.unmount()
  })

  it('clears the selection with Escape, then closes the history', async () => {
    const { wrapper, store } = await mountEditor()
    await wrapper.get(hook('analysis-editor-history')).trigger('click')
    await wrapper.get(block(FIRST.selfRef)).trigger('click')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(store.selectedElementId).toBeNull()
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(true)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find(hook('analysis-edit-history')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('undoes and redoes a pending edit with Ctrl+Z and Ctrl+Shift+Z', async () => {
    const { wrapper, store } = await mountEditor()
    store.queueDelete(SECOND.id)
    await flushPromises()
    expect(wrapper.get('.scene-veil').text()).toBe('Supprimé')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true }))
    await flushPromises()
    expect(store.pendingCommands).toEqual([])
    expect(wrapper.find('.scene-veil').exists()).toBe(false)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Z', ctrlKey: true, shiftKey: true }))
    await flushPromises()
    expect(store.pendingCommands).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('AnalysisWorkspace, from reading to editing and back', () => {
  // A second page, so the page in view can be told apart from the first.
  const CLOSING = {
    ...SECOND,
    id: 'analysis-1:#/texts/3',
    selfRef: '#/texts/3',
    text: 'Closing words',
    provenance: [{ page: 2, bbox: [10, 10, 90, 30] }],
  }
  const TWO_PAGES = [
    PAGES[0],
    {
      page_number: 2,
      width: 100,
      height: 100,
      elements: [
        {
          type: 'text',
          bbox: CLOSING.provenance[0].bbox,
          content: CLOSING.text,
          level: 0,
          self_ref: CLOSING.selfRef,
        },
      ],
    },
  ]
  const twoPageResponse = {
    ...editorResponse,
    model: { baseAnalysisId: 'analysis-1', elements: [...ELEMENTS, CLOSING] },
    readingOrder: [...ELEMENTS, CLOSING].map((element) => element.id),
    result: { contentMarkdown: '## Introduction', pagesJson: JSON.stringify(TWO_PAGES) },
  }
  const twoPageAnalysis = { ...ANALYSIS, pagesJson: JSON.stringify(TWO_PAGES) }

  const stored = new Map<string, string>()
  beforeEach(() => {
    stored.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => stored.get(key) ?? null,
      setItem: (key: string, value: string) => stored.set(key, value),
    })
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('keeps the scene, its view, the page in view and the selection when the draft arrives', async () => {
    let resolve: (value: unknown) => void = () => {}
    vi.mocked(fetchAnalysisEditor).mockReturnValue(new Promise((done) => (resolve = done)) as never)
    const { wrapper, store } = await mountWorkspace({ analysis: twoPageAnalysis, editing: true })
    const scene = wrapper.get('.scene').element
    expect(wrapper.attributes('data-editor')).toBe('analysis-editor')

    // While the draft loads, the analysis as parsed is on the scene, and usable.
    expect(wrapper.find('.scene-loading').exists()).toBe(false)
    await showView(wrapper, 'twin')
    await wrapper.get(hook('page-next')).trigger('click')
    await wrapper.get(block(CLOSING.selfRef)).trigger('click')
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(false)

    resolve(twoPageResponse)
    await flushPromises()
    expect(wrapper.get('.scene').element).toBe(scene)
    expect(currentView(wrapper)).toBe('twin')
    expect(wrapper.get(hook('analysis-editor-page-number')).text()).toBe('2 / 2')
    // What was selected as parsed is selected in the draft, with its edit bar.
    expect(store.selectedElementId).toBe(CLOSING.id)
    expect(wrapper.get(block(CLOSING.selfRef)).attributes('aria-pressed')).toBe('true')
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('goes on read only, on the same scene, when editing is switched off', async () => {
    vi.mocked(fetchAnalysisEditor).mockResolvedValue(editorResponse as never)
    const { wrapper, store } = await mountWorkspace({ editing: true })
    await flushPromises()
    const scene = wrapper.get('.scene').element
    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(store.selectedElementId).toBe(FIRST.id)

    await wrapper.setProps({ editing: false })
    await flushPromises()
    expect(wrapper.get('.scene').element).toBe(scene)
    expect(wrapper.attributes('data-editor')).toBeUndefined()
    expect(wrapper.get(block(FIRST.selfRef)).attributes('aria-pressed')).toBe('true')
    expect(wrapper.find(hook('analysis-info-bar')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(false)
    // The panel stays, now read only: the text as parsed, no field.
    const panel = wrapper.get(hook('analysis-editor-text-panel'))
    expect(panel.get(hook('analysis-panel-text')).text()).toBe('Accessible paragraph')
    expect(panel.find(hook('analysis-editor-text')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('selects in the draft the element of a deep link, and the table opens from the edit bar', async () => {
    vi.mocked(fetchAnalysisEditor).mockResolvedValue(editorResponse as never)
    const { wrapper, store } = await mountWorkspace({ editing: true, focusRef: SECOND.selfRef })
    await flushPromises()
    expect(store.selectedElementId).toBe(SECOND.id)
    expect(wrapper.find(hook('analysis-editor-block-bar')).exists()).toBe(true)
    // A paragraph is not a table.
    expect(wrapper.find(hook('analysis-editor-view-table')).exists()).toBe(false)

    // A link followed later, with the draft on screen, moves the selection too.
    await wrapper.setProps({ focusRef: FIRST.selfRef })
    await flushPromises()
    expect(store.selectedElementId).toBe(FIRST.id)
    wrapper.unmount()
  })

  it('keeps the scene and says why when the draft cannot be loaded', async () => {
    vi.mocked(fetchAnalysisEditor).mockRejectedValue(new Error('500: editor unavailable'))
    const { wrapper } = await mountWorkspace()
    const scene = wrapper.get('.scene').element

    await wrapper.setProps({ editing: true })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toBe('500: editor unavailable')
    expect(wrapper.get('.scene').element).toBe(scene)
    expect(wrapper.find(block(FIRST.selfRef)).exists()).toBe(true)
    wrapper.unmount()
  })
})
