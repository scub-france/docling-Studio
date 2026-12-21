import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAnalysisEditorStore } from './store'
import {
  fetchAnalysisEditHistory,
  fetchAnalysisEditor,
  previewAnalysisEdits,
  saveAnalysisEdits,
  setAnalysisEditActive,
} from './api'

vi.mock('./api', () => ({
  fetchAnalysisEditor: vi.fn(),
  fetchAnalysisEditHistory: vi.fn(),
  previewAnalysisEdits: vi.fn(),
  saveAnalysisEdits: vi.fn(),
  setAnalysisEditActive: vi.fn(),
}))

describe('analysis editor selection state', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  it('keeps focus on a moved element', () => {
    const store = useAnalysisEditorStore()

    store.moveElement('moved', 'target', 'after')

    expect(store.selectedElementId).toBe('moved')
    expect(store.hasUnsavedChanges).toBe(true)
    store.discard()
  })

  it('merges the selection in reading order whatever the click order (#392)', () => {
    const store = useAnalysisEditorStore()
    const element = (id: string) => ({
      id,
      selfRef: `#/texts/${id}`,
      parentId: 'body',
      type: 'text',
      text: id,
      headingLevel: null,
      children: [],
      provenance: [],
      editable: true,
      supportedOperations: ['mergeText'],
      nonEditableReason: null,
    })
    store.saved = {
      model: { baseAnalysisId: 'analysis-1', elements: [element('a'), element('b')] },
      readingOrder: ['a', 'b'],
    } as never
    // Picked in the other order: the merge still follows the reading order.
    store.mergeSelection = ['b', 'a']

    store.mergeSelected()

    expect(JSON.parse(store.conflictDetails)).toEqual([
      { type: 'mergeText', elementIds: ['a', 'b'], separator: ' ' },
    ])
    expect(store.selectedElementId).toBe('a')
    expect(store.mergeSelection).toEqual(['a'])
    store.discard()
  })

  it('clears focus when a selected element is deleted as part of a range', () => {
    const store = useAnalysisEditorStore()
    store.selectedElementId = 'selected'
    store.mergeSelection = ['selected', 'other']

    store.queueDeleteElements(store.mergeSelection)

    expect(store.selectedElementId).toBeNull()
    expect(store.mergeSelection).toEqual([])
    expect(store.hasUnsavedChanges).toBe(true)
    store.discard()
  })

  it('persists pending commands with their saved sequence and clears them on discard', () => {
    const values = new Map<string, string>()
    vi.stubGlobal('window', {
      sessionStorage: {
        setItem: (key: string, value: string) => values.set(key, value),
        getItem: (key: string) => values.get(key) ?? null,
        removeItem: (key: string) => values.delete(key),
      },
    })
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.baseAnalysisId = 'analysis-1'
    store.saved = { appliedThroughSequence: 3, model: { elements: [] }, readingOrder: [] } as never

    store.moveElement('moved', 'target', 'after')

    expect(JSON.parse(values.get('analysis-editor-pending:doc-1:analysis-1') ?? '')).toEqual({
      expectedAppliedThroughSequence: 3,
      commands: [
        { type: 'moveElement', elementId: 'moved', targetElementId: 'target', placement: 'after' },
      ],
    })
    store.discard()
    expect(values.has('analysis-editor-pending:doc-1:analysis-1')).toBe(false)
  })

  describe('table corrections', () => {
    const TABLE_ID = 'analysis-1:#/tables/0'
    const saved = {
      appliedThroughSequence: 0,
      model: { elements: [] },
      readingOrder: [],
      result: { pagesJson: '[]' },
    }
    function tableStore() {
      const store = useAnalysisEditorStore()
      store.documentId = 'doc-1'
      store.saved = saved as never
      return store
    }
    // In braces: a function returned from `beforeEach` is run as its cleanup,
    // and `mockReset()` returns the mock.
    beforeEach(() => {
      vi.mocked(previewAnalysisEdits).mockReset()
    })

    it('queues a correction and previews it at once', async () => {
      vi.mocked(previewAnalysisEdits).mockResolvedValue(saved as never)
      const store = tableStore()

      await store.queueTableEdit(TABLE_ID, { operation: 'insertRow', row: 2 })

      expect(store.pendingCommands).toEqual([
        { type: 'editTable', elementId: TABLE_ID, operation: 'insertRow', row: 2 },
      ])
      expect(previewAnalysisEdits).toHaveBeenCalledTimes(1)
      expect(store.tableEditError).toBeNull()
    })

    it('takes back a correction the table refuses, keeps the others, and says why', async () => {
      vi.mocked(previewAnalysisEdits).mockResolvedValue(saved as never)
      const store = tableStore()
      await store.queueTableEdit(TABLE_ID, { operation: 'setCellText', row: 0, col: 0, text: 'a' })

      vi.mocked(previewAnalysisEdits).mockRejectedValueOnce(
        new Error('400: A row cannot be inserted at position 9'),
      )
      await store.queueTableEdit(TABLE_ID, { operation: 'insertRow', row: 8 })

      // The refused row is gone; the cell text typed before it is still pending.
      expect(store.pendingCommands).toEqual([
        {
          type: 'editTable',
          elementId: TABLE_ID,
          operation: 'setCellText',
          row: 0,
          col: 0,
          text: 'a',
        },
      ])
      expect(store.tableEditError).toBe('A row cannot be inserted at position 9')
      // The refusal is not left as a preview error blocking the editor.
      expect(store.previewError).toBeNull()
      // The next correction that applies clears the message.
      await store.queueTableEdit(TABLE_ID, { operation: 'insertRow', row: 1 })
      expect(store.tableEditError).toBeNull()
      expect(store.pendingCommands).toHaveLength(2)
    })

    it('keeps a correction when the preview fails for another reason than a refusal', async () => {
      vi.mocked(previewAnalysisEdits).mockRejectedValue(new Error('Failed to fetch'))
      const store = tableStore()

      await store.queueTableEdit(TABLE_ID, { operation: 'deleteRow', row: 0 })

      // The network is not the table saying no: what was asked is not thrown away.
      expect(store.pendingCommands).toHaveLength(1)
      expect(store.tableEditError).toBeNull()
      expect(store.previewError).toBe('Failed to fetch')
    })
  })

  it('shows a move at once, then takes the order the server replays', async () => {
    const element = (id: string) => ({ id, children: [], supportedOperations: ['moveElement'] })
    const saved = {
      appliedThroughSequence: 0,
      model: { elements: ['a', 'b', 'c'].map(element) },
      readingOrder: ['a', 'b', 'c'],
    }
    let answer: (value: unknown) => void = () => {}
    vi.mocked(previewAnalysisEdits).mockClear()
    vi.mocked(previewAnalysisEdits).mockReturnValue(
      new Promise((resolve) => (answer = resolve)) as never,
    )
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.saved = saved as never

    store.moveElement('c', 'a', 'before')
    // No round trip, no debounce: the order is the one asked for, and the preview is on its way.
    expect(store.readingOrder).toEqual(['c', 'a', 'b'])
    expect(previewAnalysisEdits).toHaveBeenCalledTimes(1)

    // A second move builds on the first.
    store.moveElement('b', 'c', 'before')
    expect(store.readingOrder).toEqual(['b', 'c', 'a'])

    answer({ ...saved, readingOrder: ['b', 'c', 'a'] })
    await Promise.resolve()
    await Promise.resolve()
    expect(store.readingOrder).toEqual(['b', 'c', 'a'])
  })

  it('offers recovery only when the saved sequence still matches', async () => {
    const values = new Map<string, string>([
      [
        'analysis-editor-pending:doc-1:analysis-1',
        JSON.stringify({
          expectedAppliedThroughSequence: 3,
          commands: [{ type: 'deleteElement', elementId: 'element-1' }],
        }),
      ],
    ])
    vi.stubGlobal('window', {
      sessionStorage: {
        setItem: (key: string, value: string) => values.set(key, value),
        getItem: (key: string) => values.get(key) ?? null,
        removeItem: (key: string) => values.delete(key),
      },
    })
    vi.mocked(fetchAnalysisEditor).mockResolvedValue({
      model: { baseAnalysisId: 'analysis-1', elements: [] },
      tree: [],
      result: {},
      appliedThroughSequence: 3,
    } as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
    const store = useAnalysisEditorStore()

    await store.load('doc-1')

    expect(store.recoveredPendingCount).toBe(1)
    expect(store.hasUnsavedChanges).toBe(false)
    store.restoreRecoveredPending()
    expect(store.hasUnsavedChanges).toBe(true)
  })

  it('discards a recovered draft when the saved sequence changed', async () => {
    const values = new Map<string, string>([
      [
        'analysis-editor-pending:doc-1:analysis-1',
        JSON.stringify({
          expectedAppliedThroughSequence: 2,
          commands: [{ type: 'deleteElement', elementId: 'element-1' }],
        }),
      ],
    ])
    vi.stubGlobal('window', {
      sessionStorage: {
        setItem: (key: string, value: string) => values.set(key, value),
        getItem: (key: string) => values.get(key) ?? null,
        removeItem: (key: string) => values.delete(key),
      },
    })
    vi.mocked(fetchAnalysisEditor).mockResolvedValue({
      model: { baseAnalysisId: 'analysis-1', elements: [] },
      tree: [],
      result: {},
      appliedThroughSequence: 3,
    } as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
    const store = useAnalysisEditorStore()

    await store.load('doc-1')

    expect(store.recoveredPendingCount).toBe(0)
    expect(values.has('analysis-editor-pending:doc-1:analysis-1')).toBe(false)
  })

  it('preserves pending edits and exposes a conflict when save returns 409', async () => {
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.baseAnalysisId = 'analysis-1'
    store.saved = { appliedThroughSequence: 3, model: { elements: [] }, readingOrder: [] } as never
    store.moveElement('moved', 'target', 'after')
    vi.mocked(saveAnalysisEdits).mockRejectedValue(new Error('409: The editor stream changed'))

    await store.save()

    expect(store.conflict).toContain('409:')
    expect(store.error).toBeNull()
    expect(store.hasUnsavedChanges).toBe(true)
    expect(store.conflictDetails).toContain('moveElement')
    store.discard()
  })

  it('keeps pending edits and reports a rejected save apart from load errors', async () => {
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.baseAnalysisId = 'analysis-1'
    store.saved = { appliedThroughSequence: 3, model: { elements: [] }, readingOrder: [] } as never
    store.moveElement('moved', 'target', 'after')
    vi.mocked(saveAnalysisEdits).mockRejectedValue(new Error('422: Too many commands'))

    await store.save()

    expect(store.saveError).toBe('422: Too many commands')
    expect(store.error).toBeNull()
    expect(store.conflict).toBeNull()
    expect(store.hasUnsavedChanges).toBe(true)

    store.queueReplaceText('moved', 'Shorter')
    expect(store.saveError).toBeNull()

    await store.save()
    expect(store.saveError).not.toBeNull()
    store.discard()
    expect(store.saveError).toBeNull()
  })

  it('ignores an in-flight preview after discarding edits', async () => {
    let resolvePreview!: (value: never) => void
    vi.mocked(previewAnalysisEdits).mockImplementation(
      () => new Promise((resolve) => (resolvePreview = resolve)),
    )
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.baseAnalysisId = 'analysis-1'
    store.saved = { appliedThroughSequence: 0 } as never
    store.queueReplaceText('element-1', 'Pending')
    const request = store.previewNow()

    store.discard()
    resolvePreview({ result: { contentMarkdown: 'Pending' } } as never)
    await request

    expect(store.preview).toBeNull()
    expect(store.effective).toBe(store.saved)
    expect(store.previewing).toBe(false)
  })

  it('cancels the debounced preview when the editor closes', () => {
    vi.useFakeTimers()
    try {
      vi.mocked(previewAnalysisEdits).mockClear()
      const store = useAnalysisEditorStore()
      store.documentId = 'doc-1'
      store.saved = { appliedThroughSequence: 0 } as never
      store.queueReplaceText('element-1', 'Pending')

      store.cancelPreview()
      vi.advanceTimersByTime(1000)

      expect(previewAnalysisEdits).not.toHaveBeenCalled()
      expect(store.hasUnsavedChanges).toBe(true)
      expect(store.previewing).toBe(false)
      store.discard()
    } finally {
      vi.useRealTimers()
    }
  })

  it('aborts an in-flight preview when the editor closes', async () => {
    let signal!: AbortSignal
    vi.mocked(previewAnalysisEdits).mockImplementation((_doc, _body, s) => {
      signal = s as AbortSignal
      return new Promise(() => {})
    })
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.saved = { appliedThroughSequence: 0 } as never
    store.queueReplaceText('element-1', 'Pending')
    void store.previewNow()

    store.cancelPreview()

    expect(signal.aborted).toBe(true)
    expect(store.previewing).toBe(false)
    store.discard()
  })

  it('undoes and redoes saved edits through the history endpoint', async () => {
    const store = useAnalysisEditorStore()
    store.documentId = 'doc-1'
    store.baseAnalysisId = 'analysis-1'
    store.saved = {
      appliedThroughSequence: 1,
      model: { baseAnalysisId: 'analysis-1', elements: [] },
    } as never
    const original = {
      id: 'command-1',
      sequence: 1,
      commandType: 'replaceText',
      commandVersion: 1,
      payload: { text: 'Edited' },
      commandHash: 'hash',
      createdAt: '2026-01-01T00:00:00Z',
      active: true,
    }
    store.history = [original]
    vi.mocked(setAnalysisEditActive).mockResolvedValueOnce({
      appliedThroughSequence: 2,
      model: { baseAnalysisId: 'analysis-1', elements: [] },
    } as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValueOnce([{ ...original, active: false }])

    await store.undo()

    expect(setAnalysisEditActive).toHaveBeenCalledWith(
      'doc-1',
      { sequence: 1, active: false, expectedAppliedThroughSequence: 1 },
      'analysis-1',
    )
    expect(store.history[0]?.active).toBe(false)
    expect(store.canRedo).toBe(true)

    vi.mocked(setAnalysisEditActive).mockResolvedValueOnce({
      appliedThroughSequence: 3,
      model: { baseAnalysisId: 'analysis-1', elements: [] },
    } as never)
    vi.mocked(fetchAnalysisEditHistory).mockResolvedValueOnce([{ ...original, active: true }])

    await store.redo()

    expect(setAnalysisEditActive).toHaveBeenLastCalledWith(
      'doc-1',
      { sequence: 1, active: true, expectedAppliedThroughSequence: 2 },
      'analysis-1',
    )
    expect(store.history[0]?.active).toBe(true)
  })

  describe('save', () => {
    const entry = {
      id: 'command-1',
      sequence: 1,
      commandType: 'replaceText',
      commandVersion: 1,
      payload: { elementId: 'element-1', text: 'Saved' },
      commandHash: 'hash',
      createdAt: '2026-01-01T00:00:00Z',
      active: true,
    }
    const editor = {
      appliedThroughSequence: 1,
      model: { baseAnalysisId: 'analysis-1', elements: [] },
      tree: [],
      readingOrder: [],
      result: {},
      chunksStale: false,
    }

    function storeWithPendingEdit() {
      const store = useAnalysisEditorStore()
      store.documentId = 'doc-1'
      store.baseAnalysisId = 'analysis-1'
      store.saved = {
        appliedThroughSequence: 0,
        model: { elements: [] },
        readingOrder: [],
      } as never
      store.queueReplaceText('element-1', 'Saved')
      return store
    }

    beforeEach(() => {
      vi.mocked(saveAnalysisEdits).mockReset()
      vi.mocked(fetchAnalysisEditor).mockReset()
      vi.mocked(fetchAnalysisEditHistory).mockReset()
    })

    it('takes the editor and the history from the save answer, in one request', async () => {
      const store = storeWithPendingEdit()
      vi.mocked(saveAnalysisEdits).mockResolvedValue({
        result: {},
        baseAnalysisId: 'analysis-1',
        appliedThroughSequence: 1,
        chunksStale: false,
        editor,
        history: [entry],
      } as never)

      await store.save()

      expect(saveAnalysisEdits).toHaveBeenCalledTimes(1)
      expect(saveAnalysisEdits).toHaveBeenCalledWith(
        'doc-1',
        {
          commands: [{ type: 'replaceText', elementId: 'element-1', text: 'Saved' }],
          expectedAppliedThroughSequence: 0,
        },
        'analysis-1',
      )
      expect(fetchAnalysisEditor).not.toHaveBeenCalled()
      expect(fetchAnalysisEditHistory).not.toHaveBeenCalled()
      expect(store.saved).toEqual(editor)
      expect(store.history).toEqual([entry])
      expect(store.hasUnsavedChanges).toBe(false)
      expect(store.saveError).toBeNull()
    })

    it('reads the editor and the history again when the save answer lacks them', async () => {
      const store = storeWithPendingEdit()
      vi.mocked(saveAnalysisEdits).mockResolvedValue({
        result: {},
        baseAnalysisId: 'analysis-1',
        appliedThroughSequence: 1,
        chunksStale: false,
      } as never)
      vi.mocked(fetchAnalysisEditor).mockResolvedValue(editor as never)
      vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([entry])

      await store.save()

      expect(fetchAnalysisEditor).toHaveBeenCalledWith('doc-1', undefined, 'analysis-1')
      expect(fetchAnalysisEditHistory).toHaveBeenCalledWith('doc-1', 'analysis-1')
      expect(store.saved).toEqual(editor)
      expect(store.history).toEqual([entry])
      expect(store.hasUnsavedChanges).toBe(false)
    })

    it('tracks headEditId across load and saves, sending expectedHeadEditId each time', async () => {
      vi.mocked(fetchAnalysisEditor).mockResolvedValueOnce({
        model: { baseAnalysisId: 'analysis-1', elements: [] },
        tree: [],
        readingOrder: [],
        result: {},
        appliedThroughSequence: 0,
        headEditId: null,
        chunksStale: false,
      } as never)
      vi.mocked(fetchAnalysisEditHistory).mockResolvedValueOnce([])

      const store = useAnalysisEditorStore()
      await store.load('doc-1')
      expect(store.headEditId).toBeNull()

      store.queueReplaceText('element-1', 'First')
      vi.mocked(saveAnalysisEdits).mockResolvedValueOnce({
        result: {},
        baseAnalysisId: 'analysis-1',
        appliedThroughSequence: 1,
        headEditId: 'edit-1',
        chunksStale: false,
        editor: { ...editor, appliedThroughSequence: 1, headEditId: 'edit-1' },
        history: [{ ...entry, id: 'edit-1', sequence: 1 }],
      } as never)

      await store.save()

      expect(saveAnalysisEdits).toHaveBeenLastCalledWith(
        'doc-1',
        {
          commands: [{ type: 'replaceText', elementId: 'element-1', text: 'First' }],
          expectedAppliedThroughSequence: 0,
          expectedHeadEditId: null,
        },
        'analysis-1',
      )
      expect(store.headEditId).toBe('edit-1')

      store.queueReplaceText('element-1', 'Second')
      vi.mocked(saveAnalysisEdits).mockResolvedValueOnce({
        result: {},
        baseAnalysisId: 'analysis-1',
        appliedThroughSequence: 2,
        headEditId: 'edit-2',
        chunksStale: false,
        editor: { ...editor, appliedThroughSequence: 2, headEditId: 'edit-2' },
        history: [
          { ...entry, id: 'edit-1', sequence: 1 },
          { ...entry, id: 'edit-2', sequence: 2 },
        ],
      } as never)

      await store.save()

      expect(saveAnalysisEdits).toHaveBeenLastCalledWith(
        'doc-1',
        {
          commands: [{ type: 'replaceText', elementId: 'element-1', text: 'Second' }],
          expectedAppliedThroughSequence: 1,
          expectedHeadEditId: 'edit-1',
        },
        'analysis-1',
      )
      expect(store.headEditId).toBe('edit-2')
    })

    it('preserves edits on structured 409 Conflict and updates headEditId on reloadAfterConflict', async () => {
      vi.mocked(fetchAnalysisEditor).mockResolvedValueOnce({
        model: { baseAnalysisId: 'analysis-1', elements: [] },
        tree: [],
        readingOrder: [],
        result: {},
        appliedThroughSequence: 1,
        headEditId: 'edit-1',
        chunksStale: false,
      } as never)
      vi.mocked(fetchAnalysisEditHistory).mockResolvedValueOnce([
        { ...entry, id: 'edit-1', sequence: 1 },
      ])

      const store = useAnalysisEditorStore()
      await store.load('doc-1')
      store.queueReplaceText('element-1', 'My concurrent change')

      const conflictError = Object.assign(
        new Error('409: Another editor saved a newer revision.'),
        {
          status: 409 as const,
          info: {
            message: 'Another editor saved a newer revision.',
            currentHeadEditId: 'edit-2',
            expectedHeadEditId: 'edit-1',
          },
        },
      )
      vi.mocked(saveAnalysisEdits).mockRejectedValueOnce(conflictError)

      await store.save()

      expect(store.conflict).toContain('409:')
      expect(store.conflictInfo?.currentHeadEditId).toBe('edit-2')
      expect(store.hasUnsavedChanges).toBe(true)
      expect(store.pendingCommands).toEqual([
        { type: 'replaceText', elementId: 'element-1', text: 'My concurrent change' },
      ])
      expect(store.headEditId).toBe('edit-1')

      vi.mocked(fetchAnalysisEditor).mockResolvedValueOnce({
        model: { baseAnalysisId: 'analysis-1', elements: [] },
        tree: [],
        readingOrder: [],
        result: {},
        appliedThroughSequence: 2,
        headEditId: 'edit-2',
        chunksStale: false,
      } as never)
      vi.mocked(fetchAnalysisEditHistory).mockResolvedValueOnce([
        { ...entry, id: 'edit-1', sequence: 1 },
        { ...entry, id: 'edit-2', sequence: 2 },
      ])

      await store.reloadAfterConflict()

      expect(store.conflict).toBeNull()
      expect(store.conflictInfo).toBeNull()
      expect(store.headEditId).toBe('edit-2')
      expect(store.saved?.appliedThroughSequence).toBe(2)
    })
  })
})
