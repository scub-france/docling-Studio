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

  describe('saving', () => {
    const insertRow = { operation: 'insertRow', row: 1 } as const
    const snapshot = (appliedThroughSequence: number) =>
      ({
        appliedThroughSequence,
        model: { baseAnalysisId: 'analysis-1', elements: [] },
        readingOrder: [],
        result: {},
      }) as never

    /** A server that appends what it is sent, and refuses a stale sequence. */
    function startServer(): unknown[] {
      const stream: unknown[] = []
      vi.mocked(saveAnalysisEdits).mockImplementation(async (_id, body) => {
        if (body.expectedAppliedThroughSequence !== stream.length) throw new Error('409: stale')
        stream.push(...body.commands)
        return { appliedThroughSequence: stream.length } as never
      })
      vi.mocked(fetchAnalysisEditor).mockImplementation(async () => snapshot(stream.length))
      vi.mocked(fetchAnalysisEditHistory).mockResolvedValue([])
      vi.mocked(previewAnalysisEdits).mockImplementation(async () => snapshot(stream.length))
      return stream
    }

    it.each([
      ['the history', fetchAnalysisEditHistory],
      ['the editor', fetchAnalysisEditor],
    ])('does not send saved edits again when %s cannot be read back', async (_what, read) => {
      const stream = startServer()
      const store = useAnalysisEditorStore()
      await store.load('doc-1', 'analysis-1')
      await store.queueTableEdit('table', insertRow)
      vi.mocked(read).mockRejectedValueOnce(new Error('429: Too many requests'))

      await store.save()

      expect(store.hasUnsavedChanges).toBe(false)
      expect(store.saveError).toBeNull()
      expect(store.refreshError).toBe('429: Too many requests')
      // The history on screen is behind: undo waits for it.
      expect(store.canChangeSavedHistory).toBe(false)
      await store.save()
      expect(stream).toHaveLength(1)

      // The next edit is saved after the first one, with no false conflict.
      await store.queueTableEdit('table', { operation: 'insertRow', row: 4 })
      await store.save()
      expect(store.conflict).toBeNull()
      expect(stream).toHaveLength(2)
      expect(store.refreshError).toBeNull()
    })

    const type = (text: string) => ({ type: 'replaceText', elementId: 'a', text })

    it('keeps the text typed while the save is on its way, and saves it next', async () => {
      const stream = startServer()
      const store = useAnalysisEditorStore()
      await store.load('doc-1', 'analysis-1')
      store.queueReplaceText('a', 'Hello')
      vi.mocked(previewAnalysisEdits).mockClear()

      const saving = store.save()
      store.queueReplaceText('a', 'Hello w')
      store.queueReplaceText('a', 'Hello world')
      await saving

      expect(stream).toEqual([type('Hello')])
      expect(store.pendingCommands).toEqual([type('Hello world')])
      // Previewed once, on the sequence the save left.
      expect(previewAnalysisEdits).toHaveBeenCalledTimes(1)
      expect(vi.mocked(previewAnalysisEdits).mock.calls[0][1]).toEqual({
        commands: [type('Hello world')],
        expectedAppliedThroughSequence: 1,
      })
      await store.save()
      expect(stream).toEqual([type('Hello'), type('Hello world')])
      expect(store.hasUnsavedChanges).toBe(false)
    })

    it('folds the text typed meanwhile back into the draft when the save fails', async () => {
      startServer()
      const store = useAnalysisEditorStore()
      await store.load('doc-1', 'analysis-1')
      store.queueReplaceText('a', 'Hello')
      vi.mocked(saveAnalysisEdits).mockRejectedValueOnce(new Error('Failed to fetch'))

      const saving = store.save()
      store.queueReplaceText('a', 'Hello world')
      await saving

      expect(store.pendingCommands).toEqual([type('Hello world')])
      expect(store.saveError).toBe('Failed to fetch')
    })

    it('applies a table correction made during a save once it is over', async () => {
      const stream = startServer()
      const store = useAnalysisEditorStore()
      await store.load('doc-1', 'analysis-1')
      await store.queueTableEdit('table', insertRow)

      const saving = store.save()
      const correction = store.queueTableEdit('table', { operation: 'deleteRow', row: 0 })
      await Promise.all([saving, correction])

      expect(stream).toHaveLength(1)
      expect(store.pendingCommands).toEqual([
        { type: 'editTable', elementId: 'table', operation: 'deleteRow', row: 0 },
      ])
    })

    it('reads the saved edits back on demand', async () => {
      startServer()
      const store = useAnalysisEditorStore()
      await store.load('doc-1', 'analysis-1')
      await store.queueTableEdit('table', insertRow)
      vi.mocked(fetchAnalysisEditor).mockRejectedValueOnce(new Error('Failed to fetch'))
      await store.save()

      await store.refreshSaved()

      expect(store.refreshError).toBeNull()
      expect(store.canChangeSavedHistory).toBe(true)
    })
  })
})
