// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { createPinia, type Pinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import axe from 'axe-core'
import AnalysisEditor from './AnalysisEditor.vue'
import AnalysisEditorToolbar from './AnalysisEditorToolbar.vue'
import {
  fetchAnalysisEditHistory,
  fetchAnalysisEditor,
  saveAnalysisEdits,
  setAnalysisEditActive,
} from '../api'
import { useAnalysisEditorStore } from '../store'

vi.mock('../api', () => ({
  fetchAnalysisEditor: vi.fn(),
  fetchAnalysisEditHistory: vi.fn(),
  previewAnalysisEdits: vi.fn(),
  saveAnalysisEdits: vi.fn(),
  setAnalysisEditActive: vi.fn(),
}))
vi.mock('vue-router', () => ({ onBeforeRouteLeave: vi.fn() }))
// The PDF is never fetched: the page is drawn from its boxes alone.
vi.mock('../../document', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../document')>()
  const vue = await import('vue')
  return {
    ...actual,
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
  tree: ELEMENTS.map((element) => ({
    elementId: element.id,
    type: element.type,
    label: element.text,
    children: [],
  })),
  readingOrder: ELEMENTS.map((element) => element.id),
  result: { contentMarkdown: '## Introduction', pagesJson: JSON.stringify(PAGES) },
  appliedThroughSequence: 0,
  chunksStale: false,
}

/** The toolbar and the editor, wired as the analysis page wires them. */
const Harness = defineComponent({
  setup() {
    const panel = ref<'structure' | 'history' | null>(null)
    return () =>
      h('div', [
        h(AnalysisEditorToolbar, {
          historyOpen: panel.value === 'history',
          onToggleHistory: () => (panel.value = panel.value === 'history' ? null : 'history'),
        }),
        h(AnalysisEditor, {
          documentId: 'doc-1',
          analysisId: 'analysis-1',
          panel: panel.value,
          'onUpdate:panel': (value: 'structure' | 'history' | null) => (panel.value = value),
        }),
      ])
  },
})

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

const block = (ref: string) =>
  `[data-e2e="analysis-editor-block-${ref.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '')}"]`

async function axeViolations(element: Element) {
  // jsdom has no canvas; axe then skips its icon-ligature check quietly.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const results = await axe.run(element, { rules: { 'color-contrast': { enabled: false } } })
  return results.violations
}

describe('AnalysisEditor', () => {
  afterEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('has no detectable Axe violations with a block selected and each drawer open', async () => {
    const { wrapper } = await mountEditor()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get('[data-e2e="analysis-editor-edit-text"]').trigger('click')
    expect(await axeViolations(wrapper.element)).toEqual([])

    await wrapper.get('[data-e2e="analysis-editor-structure-toggle"]').trigger('click')
    expect(wrapper.find('[role="tree"]').exists()).toBe(true)
    expect(await axeViolations(wrapper.element)).toEqual([])

    await wrapper.get('[data-e2e="analysis-editor-history"]').trigger('click')
    expect(wrapper.find('[data-e2e="analysis-edit-history"]').exists()).toBe(true)
    expect(await axeViolations(wrapper.element)).toEqual([])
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

    const historyButton = wrapper.get('[data-e2e="analysis-editor-history"]')
    expect(historyButton.attributes('aria-expanded')).toBe('false')
    await historyButton.trigger('click')
    expect(historyButton.attributes('aria-expanded')).toBe('true')
    await wrapper.get('[data-e2e="analysis-editor-history-toggle-1"]').trigger('click')
    await flushPromises()

    expect(setAnalysisEditActive).toHaveBeenCalledWith(
      'doc-1',
      { sequence: 1, active: false, expectedAppliedThroughSequence: 1 },
      'analysis-1',
    )
    expect(wrapper.get('[data-e2e="analysis-editor-history-toggle-1"]').text()).toBe('Réappliquer')

    await wrapper.get('[data-e2e="analysis-editor-history-close"]').trigger('click')
    expect(wrapper.find('[data-e2e="analysis-edit-history"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps the editor and the pending edits on screen when a save is rejected', async () => {
    vi.mocked(saveAnalysisEdits).mockRejectedValue(new Error('422: text is too long'))
    const { wrapper } = await mountEditor()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    await wrapper.get('[data-e2e="analysis-editor-edit-text"]').trigger('click')
    await wrapper.get('[data-e2e="analysis-editor-text"]').setValue('Edited')
    expect(wrapper.get('[data-e2e="analysis-editor-unsaved"]').text()).toBe(
      '1 modification non enregistrée',
    )

    await wrapper.get('[data-e2e="analysis-editor-save"]').trigger('click')
    await flushPromises()

    const banner = wrapper.get('[data-e2e="analysis-editor-save-error"]')
    expect(banner.text()).toContain("Le serveur a refusé l'enregistrement.")
    expect(banner.text()).toContain('422: text is too long')
    expect(wrapper.find(block(FIRST.selfRef)).exists()).toBe(true)
    expect(wrapper.find('[data-e2e="analysis-editor-unsaved"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="analysis-editor-saved"]').exists()).toBe(false)

    await wrapper.get('[data-e2e="analysis-editor-discard"]').trigger('click')
    expect(wrapper.find('[data-e2e="analysis-editor-save-error"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="analysis-editor-unsaved"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('adds a block to the selection with Shift-click, merges it and veils the merged box', async () => {
    const { wrapper, store } = await mountEditor()

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(store.selectedElementId).toBe(FIRST.id)
    await wrapper.get(block(SECOND.selfRef)).trigger('click', { shiftKey: true })
    expect(store.mergeSelection).toEqual([FIRST.id, SECOND.id])
    expect(wrapper.get('[data-e2e="analysis-editor-selection-count"]').text()).toBe(
      '2 élément(s) sélectionné(s)',
    )

    // A second additive click takes the block out again.
    await wrapper.get(block(SECOND.selfRef)).trigger('click', { metaKey: true })
    expect(store.mergeSelection).toEqual([])
    expect(store.selectedElementId).toBe(FIRST.id)

    await wrapper.get(block(SECOND.selfRef)).trigger('click', { ctrlKey: true })
    await wrapper.get('[data-e2e="analysis-editor-merge"]').trigger('click')
    expect(store.pendingCommands).toEqual([
      { type: 'mergeText', elementIds: [FIRST.id, SECOND.id], separator: ' ' },
    ])
    expect(wrapper.get('.veil').text()).toBe('Fusionné')
    expect(wrapper.find(`${block(FIRST.selfRef)} .edit-dot`).exists()).toBe(true)
    wrapper.unmount()
  })

  it('selects rows with the structure select mode', async () => {
    const { wrapper, store } = await mountEditor()

    await wrapper.get('[data-e2e="analysis-editor-structure-toggle"]').trigger('click')
    expect(wrapper.find('[data-e2e="analysis-editor-merge-select"]').exists()).toBe(false)
    const toggle = wrapper.get('[data-e2e="analysis-editor-select-mode"]')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-pressed')).toBe('true')

    const boxes = wrapper.findAll('[data-e2e="analysis-editor-merge-select"]')
    expect(boxes).toHaveLength(3)
    await boxes[1].trigger('click')
    await boxes[2].trigger('click')
    expect(store.mergeSelection).toEqual([FIRST.id, SECOND.id])
    wrapper.unmount()
  })

  it('changes a heading level from the block bar', async () => {
    const { wrapper, store } = await mountEditor()

    await wrapper.get(block(HEADING.selfRef)).trigger('click')
    expect(wrapper.find('[data-e2e="analysis-editor-edit-text"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="analysis-editor-choose-move"]').exists()).toBe(false)
    await wrapper.get('[data-e2e="analysis-editor-heading-level"]').setValue('2')

    expect(store.pendingCommands).toEqual([
      { type: 'setHeadingLevel', elementId: HEADING.id, level: 2 },
    ])
    wrapper.unmount()
  })

  it('shows matching page and tree numbers from the current preview order', async () => {
    const { wrapper, store } = await mountEditor()
    await wrapper.get('[data-e2e="analysis-editor-structure-toggle"]').trigger('click')

    const toggle = wrapper.get('[data-e2e="analysis-editor-reading-order-toggle"]')
    expect(toggle.attributes('aria-pressed')).toBe('false')
    expect(wrapper.find('.order-badge').exists()).toBe(false)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-pressed')).toBe('true')
    const numbers = () => ({
      page: wrapper.findAll('.order-badge').map((badge) => badge.text()),
      tree: wrapper.findAll('.order-number').map((number) => number.text()),
    })
    expect(numbers()).toEqual({ page: ['1', '2', '3'], tree: ['1', '2', '3'] })
    expect(wrapper.findAll('[role="treeitem"]')[1].attributes('aria-label')).toContain('Ordre 2')

    store.preview = {
      ...editorResponse,
      readingOrder: [HEADING.id, SECOND.id, FIRST.id],
    } as never
    await flushPromises()
    expect(numbers()).toEqual({ page: ['1', '3', '2'], tree: ['1', '3', '2'] })

    await toggle.trigger('click')
    expect(numbers()).toEqual({ page: [], tree: [] })
    wrapper.unmount()
  })

  it('shows the Markdown only once the editor has loaded', async () => {
    let resolve: (value: unknown) => void = () => {}
    vi.mocked(fetchAnalysisEditor).mockReturnValue(new Promise((done) => (resolve = done)) as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
    const wrapper = mount(Harness, {
      global: { plugins: [createPinia()], stubs: { PageRaster: true } },
    })
    await flushPromises()

    await wrapper.get('[data-e2e="analysis-editor-markdown-tab"]').trigger('click')
    expect(wrapper.find('[data-e2e="analysis-editor-markdown"]').exists()).toBe(false)

    resolve(editorResponse)
    await flushPromises()
    expect(wrapper.get('[data-e2e="analysis-editor-markdown"]').text()).toBe('## Introduction')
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

    const frames = wrapper.findAll('[data-e2e="analysis-editor-page"]')
    expect(frames.map((frame) => frame.attributes('data-page'))).toEqual(['1', '2'])
    expect(wrapper.get('[data-e2e="analysis-editor-page-number"]').text()).toBe('1 / 2')
    expect(wrapper.get('[data-e2e="page-prev"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-e2e="page-next"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('lights the row of a hovered block and the block of a hovered row', async () => {
    const { wrapper } = await mountEditor()
    await wrapper.get('[data-e2e="analysis-editor-structure-toggle"]').trigger('click')
    const row = (label: string) => wrapper.get(`[data-e2e="analysis-editor-tree-item-${label}"]`)

    await wrapper.get(block(FIRST.selfRef)).trigger('mouseenter')
    expect(row('accessible-paragraph').classes()).toContain('structure-row--hovered')
    expect(row('second-paragraph').classes()).not.toContain('structure-row--hovered')
    expect(wrapper.get(`${block(FIRST.selfRef)} .block-tag`).text()).toBe('Texte')

    await row('second-paragraph').trigger('mouseenter')
    expect(wrapper.get(block(SECOND.selfRef)).classes()).toContain('block--linked')
    expect(wrapper.get(block(FIRST.selfRef)).classes()).not.toContain('block--linked')

    await row('second-paragraph').trigger('mouseleave')
    expect(wrapper.find('.block--linked').exists()).toBe(false)
    expect(wrapper.find('.block-tag').exists()).toBe(false)
    wrapper.unmount()
  })

  it('opens the folded section of a block picked on the page', async () => {
    const [heading, first, second] = editorResponse.tree
    const { wrapper } = await mountEditor({
      ...editorResponse,
      tree: [{ ...heading, children: [first, second] }],
    })
    await wrapper.get('[data-e2e="analysis-editor-structure-toggle"]').trigger('click')
    const paragraph = '[data-e2e="analysis-editor-tree-item-accessible-paragraph"]'

    await wrapper.get('[aria-label="Replier la section"]').trigger('click')
    expect(wrapper.find(paragraph).exists()).toBe(false)

    await wrapper.get(block(FIRST.selfRef)).trigger('click')
    expect(wrapper.get(paragraph).attributes('aria-selected')).toBe('true')
    wrapper.unmount()
  })

  it('clears the selection with Escape, then closes the drawer', async () => {
    const { wrapper, store } = await mountEditor()
    await wrapper.get('[data-e2e="analysis-editor-structure-toggle"]').trigger('click')
    await wrapper.get(block(FIRST.selfRef)).trigger('click')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(store.selectedElementId).toBeNull()
    expect(wrapper.find('[data-e2e="analysis-editor-structure"]').exists()).toBe(true)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.find('[data-e2e="analysis-editor-structure"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('undoes and redoes a pending edit with Ctrl+Z and Ctrl+Shift+Z', async () => {
    const { wrapper, store } = await mountEditor()
    store.queueDelete(SECOND.id)
    await flushPromises()
    expect(wrapper.get('.veil').text()).toBe('Supprimé')

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true }))
    await flushPromises()
    expect(store.pendingCommands).toEqual([])
    expect(wrapper.find('.veil').exists()).toBe(false)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Z', ctrlKey: true, shiftKey: true }))
    await flushPromises()
    expect(store.pendingCommands).toHaveLength(1)
    wrapper.unmount()
  })
})
