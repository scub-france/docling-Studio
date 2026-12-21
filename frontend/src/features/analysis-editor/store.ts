import { computed, ref, type Ref } from 'vue'
import { acceptHMRUpdate, defineStore } from 'pinia'
import * as api from './api'
import {
  findSavedRedoTarget,
  findSavedUndoTarget,
  queueCommand,
  redoPending,
  undoPending,
  type CommandStacks,
} from './commandStacks'
import { canMerge, sortInReadingOrder, validateMerge } from './commands'
import { applyMove, collectDescendants } from './readingMoves'
import { buildPendingDraftKey, readPendingDraft, writePendingDraft } from './pendingDraft'
import { PreviewScheduler } from './previewScheduler'
import type {
  AnalysisEditActiveChange,
  AnalysisEditCommand,
  AnalysisEditHistoryEntry,
  AnalysisEditRequest,
  AnalysisEditorResponse,
  EditConflictInfo,
  EditorElement,
  TableOperation,
} from './types'
import { parseAnalysisPages } from './types'

const PREVIEW_DEBOUNCE_MS = 400

export const useAnalysisEditorStore = defineStore('analysis-editor', () => {
  const documentId = ref<string | null>(null)
  const baseAnalysisId = ref<string | null>(null)
  const saved = ref<AnalysisEditorResponse | null>(null)
  /** Latest persisted edit command ID reported by the server, or null when unedited. */
  const headEditId = ref<string | null>(null)
  /** Whether the server has reported a `headEditId` token for the loaded snapshot. */
  const headRevisionTracked = ref(false)
  const history = ref<AnalysisEditHistoryEntry[]>([])
  const preview = ref<AnalysisEditorResponse | null>(null)
  /**
   * The reading order a move just asked for, shown until the server has
   * replayed it: a move is seen at once, not after a round trip.
   */
  const optimisticOrder = ref<string[] | null>(null)
  const pendingCommands = ref<AnalysisEditCommand[]>([])
  const redoCommands = ref<AnalysisEditCommand[]>([])
  const recoveredPendingCommands = ref<AnalysisEditCommand[] | null>(null)
  const selectedElementId = ref<string | null>(null)
  const mergeSelection = ref<string[]>([])
  const loading = ref(false)
  const previewing = ref(false)
  const saving = ref(false)
  const error = ref<string | null>(null)
  const conflict = ref<string | null>(null)
  const conflictInfo = ref<EditConflictInfo | null>(null)
  const previewError = ref<string | null>(null)
  /** Why the table refused the last correction, which was taken back. */
  const tableEditError = ref<string | null>(null)
  /** A save the server refused (not a 409): the pending edits stay on screen. */
  const saveError = ref<string | null>(null)
  const historyError = ref<string | null>(null)
  const previewScheduler = new PreviewScheduler(PREVIEW_DEBOUNCE_MS)

  const effective = computed(() => preview.value ?? saved.value)
  const elements = computed(() => effective.value?.model.elements ?? [])
  const elementsById = computed(() => new Map(elements.value.map((item) => [item.id, item])))
  /** The order the draft is read in: the one a move just asked for, else the server's. */
  const readingOrder = computed(
    () =>
      optimisticOrder.value ??
      effective.value?.readingOrder ??
      elements.value.map((element) => element.id),
  )
  const pages = computed(() => parseAnalysisPages(effective.value?.result ?? null))
  const selectedElement = computed<EditorElement | null>(
    () => elements.value.find((element) => element.id === selectedElementId.value) ?? null,
  )
  const hasUnsavedChanges = computed(() => pendingCommands.value.length > 0)
  const recoveredPendingCount = computed(() => recoveredPendingCommands.value?.length ?? 0)
  const conflictDetails = computed(() => JSON.stringify(pendingCommands.value, null, 2))
  const savedUndoTarget = computed(() => findSavedUndoTarget(history.value))
  const savedRedoTarget = computed(() => findSavedRedoTarget(history.value))
  const canChangeSavedHistory = computed(
    () =>
      !saving.value &&
      !loading.value &&
      !pendingCommands.value.length &&
      !redoCommands.value.length &&
      !recoveredPendingCommands.value?.length,
  )
  const canUndo = computed(
    () =>
      !saving.value &&
      (pendingCommands.value.length > 0 ||
        (canChangeSavedHistory.value && !!savedUndoTarget.value)),
  )
  const canRedo = computed(
    () =>
      !saving.value &&
      (redoCommands.value.length > 0 || (canChangeSavedHistory.value && !!savedRedoTarget.value)),
  )
  const mergeAllowed = computed(() => canMerge(elements.value, mergeSelection.value))
  const mergeValidationKey = computed(() => validateMerge(elements.value, mergeSelection.value))

  function syncHeadEditId(value: string | null | undefined): void {
    if (value === undefined) return
    headEditId.value = value
    headRevisionTracked.value = true
  }

  function currentExpectedHeadEditId(): string | null | undefined {
    if (headRevisionTracked.value) return headEditId.value
    if (saved.value && saved.value.headEditId !== undefined) return saved.value.headEditId
    return undefined
  }

  async function load(id: string, analysisId?: string): Promise<void> {
    documentId.value = id
    baseAnalysisId.value = analysisId ?? null
    loading.value = true
    error.value = null
    historyError.value = null
    saveError.value = null
    try {
      saved.value = await api.fetchAnalysisEditor(id, undefined, analysisId)
      headEditId.value = saved.value.headEditId ?? null
      headRevisionTracked.value = saved.value.headEditId !== undefined
      baseAnalysisId.value = saved.value.model.baseAnalysisId
      history.value = await api.fetchAnalysisEditHistory(id, baseAnalysisId.value)
      preview.value = null
      pendingCommands.value = []
      redoCommands.value = []
      mergeSelection.value = []
      recoveredPendingCommands.value = readRecoveredPendingCommands()
      conflict.value = null
      conflictInfo.value = null
      selectedElementId.value =
        saved.value.model.elements.find((element) => element.editable)?.id ?? null
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load analysis editor'
    } finally {
      loading.value = false
    }
  }

  function queue(command: AnalysisEditCommand): void {
    if (saving.value) return
    setCommandStacks(queueCommand(pendingCommands.value, command))
    conflict.value = null
    conflictInfo.value = null
    persistPendingCommands()
    previewError.value = null
    previewScheduler.debounce(() => void previewNow())
  }

  function refreshPreview(): void {
    previewScheduler.abort()
    preview.value = null
    previewError.value = null
    previewScheduler.clearDebounce()
    if (pendingCommands.value.length) void previewNow()
  }

  function setCommandStacks(stacks: CommandStacks): void {
    // Any other change to the draft makes the guessed order stale.
    optimisticOrder.value = null
    pendingCommands.value = stacks.pending
    redoCommands.value = stacks.redo
    saveError.value = null
  }

  async function undo(): Promise<void> {
    if (saving.value) return
    const stacks = undoPending({ pending: pendingCommands.value, redo: redoCommands.value })
    if (!stacks) {
      if (canChangeSavedHistory.value && savedUndoTarget.value)
        await setSavedCommandActive(savedUndoTarget.value.sequence, false)
      return
    }
    setCommandStacks(stacks)
    persistPendingCommands()
    refreshPreview()
  }

  async function redo(): Promise<void> {
    if (saving.value) return
    const stacks = redoPending({ pending: pendingCommands.value, redo: redoCommands.value })
    if (!stacks) {
      if (canChangeSavedHistory.value && savedRedoTarget.value)
        await setSavedCommandActive(savedRedoTarget.value.sequence, true)
      return
    }
    setCommandStacks(stacks)
    persistPendingCommands()
    refreshPreview()
  }

  function queueReplaceText(elementId: string, text: string): void {
    queue({ type: 'replaceText', elementId, text })
  }

  function queueHeadingLevel(elementId: string, level: number): void {
    queue({ type: 'setHeadingLevel', elementId, level })
  }

  function queueDelete(elementId: string): void {
    queue({ type: 'deleteElement', elementId })
  }

  function queueDeleteElements(elementIds: string[]): void {
    if (!elementIds.length) return
    queue({ type: 'deleteElements', elementIds })
    if (selectedElementId.value && elementIds.includes(selectedElementId.value))
      selectedElementId.value = null
    mergeSelection.value = []
  }

  function mergeSelected(separator = ' '): void {
    if (!mergeAllowed.value) return
    const elementIds = sortInReadingOrder(mergeSelection.value, readingOrder.value)
    const targetId = elementIds[0]
    queue({ type: 'mergeText', elementIds, separator })
    selectedElementId.value = targetId
    mergeSelection.value = [targetId]
  }

  /**
   * Correct the grid of a table (#461). One deliberate gesture: previewed at once.
   *
   * A correction the table refuses (a 400 says why) is taken back: left in
   * the queue, it would make every later correction fail with it.
   */
  async function queueTableEdit(elementId: string, operation: TableOperation): Promise<void> {
    const before = { pending: pendingCommands.value, redo: redoCommands.value }
    tableEditError.value = null
    queue({ type: 'editTable', elementId, ...operation })
    previewScheduler.clearDebounce()
    await previewNow()
    const refusal = previewError.value
    if (!refusal?.startsWith('400:')) return
    tableEditError.value = refusal.slice(4).trim()
    setCommandStacks(before)
    persistPendingCommands()
    refreshPreview()
  }

  function moveElement(
    elementId: string,
    targetElementId: string,
    placement: 'before' | 'after' | 'inside',
  ): void {
    const moving = [elementId, ...collectDescendants(elementsById.value, elementId)]
    const order = applyMove(
      readingOrder.value,
      moving,
      targetElementId,
      placement === 'before' ? 'before' : 'after',
    )
    queue({ type: 'moveElement', elementId, targetElementId, placement })
    selectedElementId.value = elementId
    optimisticOrder.value = order
    // A move is one deliberate gesture, not typing: no need to wait for more.
    previewScheduler.clearDebounce()
    void previewNow()
  }

  async function previewNow(): Promise<void> {
    if (!documentId.value || !saved.value || pendingCommands.value.length === 0) return
    const controller = previewScheduler.begin()
    previewing.value = true
    previewError.value = null
    try {
      const result = await api.previewAnalysisEdits(
        documentId.value,
        {
          commands: pendingCommands.value,
          expectedAppliedThroughSequence: saved.value.appliedThroughSequence,
        },
        controller.signal,
        baseAnalysisId.value ?? undefined,
      )
      if (previewScheduler.isCurrent(controller) && !controller.signal.aborted) {
        preview.value = result
        optimisticOrder.value = null
      }
    } catch (e) {
      if (previewScheduler.isCurrent(controller) && (e as Error).name !== 'AbortError') {
        previewError.value = (e as Error).message
        optimisticOrder.value = null
      }
    } finally {
      if (previewScheduler.isCurrent(controller)) previewing.value = false
    }
  }

  async function reloadHistory(id: string): Promise<void> {
    history.value = await api.fetchAnalysisEditHistory(id, baseAnalysisId.value ?? undefined)
  }

  /** A 409 is a conflict with someone else's save; anything else lands in `target`. */
  function recordEditFailure(e: unknown, fallback: string, target: Ref<string | null>): void {
    const structured =
      typeof e === 'object' && e !== null && (e as { status?: unknown }).status === 409
        ? (e as Error & { info?: EditConflictInfo })
        : null
    if (structured) {
      conflict.value = structured.message || fallback
      conflictInfo.value = structured.info ?? { message: conflict.value }
      return
    }
    const message = (e as Error).message || fallback
    if (message.startsWith('409:')) {
      conflict.value = message
      conflictInfo.value = { message: message.slice(4).trim() || message }
    } else {
      target.value = message
    }
  }

  function resetPendingEdits(): void {
    preview.value = null
    pendingCommands.value = []
    redoCommands.value = []
    mergeSelection.value = []
    persistPendingCommands()
  }

  async function save(): Promise<void> {
    if (!documentId.value || !saved.value || pendingCommands.value.length === 0) return
    saving.value = true
    previewScheduler.clearDebounce()
    saveError.value = null
    historyError.value = null
    conflict.value = null
    conflictInfo.value = null
    try {
      const request: AnalysisEditRequest = {
        commands: pendingCommands.value,
        expectedAppliedThroughSequence: saved.value.appliedThroughSequence,
      }
      const expectedHead = currentExpectedHeadEditId()
      if (expectedHead !== undefined) {
        request.expectedHeadEditId = expectedHead
      }
      const response = await api.saveAnalysisEdits(
        documentId.value,
        request,
        baseAnalysisId.value ?? undefined,
      )
      if (response?.editor && response.history) {
        // The save answers with the editor and the history: no second read.
        saved.value = response.editor
        history.value = response.history
        syncHeadEditId(
          response.headEditId !== undefined ? response.headEditId : response.editor.headEditId,
        )
      } else {
        saved.value = await api.fetchAnalysisEditor(
          documentId.value,
          undefined,
          baseAnalysisId.value ?? undefined,
        )
        syncHeadEditId(
          response?.headEditId !== undefined ? response.headEditId : saved.value.headEditId,
        )
        await reloadHistory(documentId.value)
      }
      resetPendingEdits()
    } catch (e) {
      recordEditFailure(e, 'Failed to save analysis edits', saveError)
    } finally {
      saving.value = false
    }
  }

  async function setSavedCommandActive(sequence: number, active: boolean): Promise<void> {
    if (!documentId.value || !saved.value || !canChangeSavedHistory.value) return
    saving.value = true
    historyError.value = null
    conflict.value = null
    conflictInfo.value = null
    previewScheduler.abort()
    preview.value = null
    try {
      const change: AnalysisEditActiveChange = {
        sequence,
        active,
        expectedAppliedThroughSequence: saved.value.appliedThroughSequence,
      }
      const expectedHead = currentExpectedHeadEditId()
      if (expectedHead !== undefined) {
        change.expectedHeadEditId = expectedHead
      }
      const next = await api.setAnalysisEditActive(
        documentId.value,
        change,
        baseAnalysisId.value ?? undefined,
      )
      saved.value = next
      syncHeadEditId(next.headEditId)
      await reloadHistory(documentId.value)
      mergeSelection.value = []
      if (!next.model.elements.some((element) => element.id === selectedElementId.value)) {
        selectedElementId.value =
          next.model.elements.find((element) => element.editable)?.id ?? null
      }
    } catch (e) {
      recordEditFailure(e, 'Failed to change saved edit history', historyError)
    } finally {
      saving.value = false
    }
  }

  /** Stop the debounced and in-flight preview, e.g. when the editor closes. */
  function cancelPreview(): void {
    previewScheduler.cancel()
    previewing.value = false
  }

  function discard(): void {
    cancelPreview()
    previewError.value = null
    saveError.value = null
    pendingCommands.value = []
    redoCommands.value = []
    preview.value = null
    mergeSelection.value = []
    recoveredPendingCommands.value = null
    persistPendingCommands()
  }

  function restoreRecoveredPending(): void {
    if (!recoveredPendingCommands.value) return
    pendingCommands.value = recoveredPendingCommands.value
    recoveredPendingCommands.value = null
    persistPendingCommands()
    refreshPreview()
  }

  function discardRecoveredPending(): void {
    recoveredPendingCommands.value = null
    persistPendingCommands()
  }

  async function reloadAfterConflict(): Promise<void> {
    if (!documentId.value) return
    await load(documentId.value, baseAnalysisId.value ?? undefined)
  }

  function discardConflict(): void {
    conflict.value = null
    conflictInfo.value = null
    discard()
  }

  function reset(): void {
    cancelPreview()
    documentId.value = null
    baseAnalysisId.value = null
    saved.value = null
    headEditId.value = null
    headRevisionTracked.value = false
    history.value = []
    preview.value = null
    optimisticOrder.value = null
    pendingCommands.value = []
    redoCommands.value = []
    recoveredPendingCommands.value = null
    selectedElementId.value = null
    mergeSelection.value = []
    loading.value = false
    saving.value = false
    error.value = null
    conflict.value = null
    conflictInfo.value = null
    previewError.value = null
    tableEditError.value = null
    saveError.value = null
    historyError.value = null
  }

  function persistPendingCommands(): void {
    const key = buildPendingDraftKey(documentId.value, baseAnalysisId.value)
    if (!key) return
    writePendingDraft(key, {
      expectedAppliedThroughSequence: saved.value?.appliedThroughSequence ?? 0,
      commands: pendingCommands.value,
    })
  }

  function readRecoveredPendingCommands(): AnalysisEditCommand[] | null {
    const key = buildPendingDraftKey(documentId.value, baseAnalysisId.value)
    if (!key) return null
    return readPendingDraft(key, saved.value?.appliedThroughSequence)
  }

  return {
    documentId,
    baseAnalysisId,
    saved,
    headEditId,
    history,
    preview,
    pendingCommands,
    effective,
    readingOrder,
    elements,
    pages,
    selectedElement,
    selectedElementId,
    mergeSelection,
    mergeAllowed,
    mergeValidationKey,
    hasUnsavedChanges,
    recoveredPendingCount,
    canUndo,
    canRedo,
    canChangeSavedHistory,
    loading,
    previewing,
    saving,
    error,
    conflict,
    conflictInfo,
    conflictDetails,
    previewError,
    saveError,
    historyError,
    load,
    queueReplaceText,
    queueHeadingLevel,
    queueDelete,
    queueDeleteElements,
    queueTableEdit,
    tableEditError,
    undo,
    redo,
    mergeSelected,
    moveElement,
    previewNow,
    save,
    setSavedCommandActive,
    cancelPreview,
    discard,
    restoreRecoveredPending,
    discardRecoveredPending,
    reloadAfterConflict,
    discardConflict,
    reset,
  }
})

// In development, a change to this file replaces the store in place. Without
// it a tab left open keeps the old store, which lacks whatever the new code
// reads from it, and the editor breaks there until the page is reloaded.
if (import.meta.hot) {
  import.meta.hot.accept(acceptHMRUpdate(useAnalysisEditorStore, import.meta.hot))
}
