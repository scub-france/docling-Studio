/**
 * The edit mode of the analysis workspace: the scene fed by the editor store.
 * The scene shows the draft (its pages, its elements in reading order, the
 * edit marks); one element is selected, or several for a merge; the structure
 * is the draft's own outline.
 *
 * The draft is loaded each time editing starts. Until it is there, the
 * workspace keeps the read feed on the scene, so nothing moves meanwhile.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch, type ComputedRef, type Ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import type { Analysis } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { parseAnalysisPages } from '../../../shared/analysisPages'
import { sortInReadingOrder } from '../commands'
import { collectChangedIds, collectPendingRemovals } from '../editorView'
import { collectDescendants, findMoveTarget } from '../readingMoves'
import { indexBoxes, orderWithBoxes } from '../scene/sceneModel'
import type { SceneElement, SceneVeil } from '../scene/types'
import { useAnalysisEditorStore } from '../store'
import type { EditorElement, EditorTreeNode } from '../types'
import type { StructureNode } from './StructureDrawer.vue'
import { isInField, type SceneFeed } from './sceneFeed'

type EditProps = Readonly<{ analysis: Analysis; editing: boolean }>

interface EditBindings {
  historyOpen: Ref<boolean>
  structureOpen: Ref<boolean>
  /** The block panel, which the workspace owns: Escape closes it in its turn. */
  panelOpen: Ref<boolean>
  askOpen: Ref<boolean>
  /** The table open at full size: its viewer keeps its own Escape. */
  tableId: Ref<string | null>
  /** The table being corrected (#461): Escape leaves it before anything else. */
  tableEditId: Ref<string | null>
}

type EditorStore = ReturnType<typeof useAnalysisEditorStore>

export function useEditMode(props: EditProps, bindings: EditBindings) {
  const store = useAnalysisEditorStore()
  const { loaded, ready } = useDraftLoad(props, store)
  const draft = useDraftModel(store)
  const selection = useDraftSelection(store, draft.elementsById)
  const moves = useReadingMoves(store, draft, selection.multiIds)

  function editText(id: string, text: string): void {
    const element = draft.elementsById.value.get(id)
    if (!element?.editable) return
    // A text pending may not be on screen yet: typing the old one back undoes it.
    const pending = store.pendingCommands.some(
      (command) => command.type === 'replaceText' && command.elementId === id,
    )
    if (pending || text !== (element.text ?? '')) store.queueReplaceText(id, text)
  }
  /** Text typed in the block panel, for the one selected element. */
  function replaceSelectedText(text: string): void {
    if (store.selectedElementId && !selection.multiIds.value.length) {
      editText(store.selectedElementId, text)
    }
  }
  useEditKeys(props, store, {
    ...bindings,
    selectedIds: selection.selectedIds,
    clear: selection.clear,
  })
  useUnsavedGuards(props, store)

  return {
    feed: useDraftFeed(store, draft, selection),
    loaded,
    ready,
    multiIds: selection.multiIds,
    selectByRef: selection.selectByRef,
    selectedRef: computed(() =>
      selection.multiIds.value.length ? null : (store.selectedElement?.selfRef ?? null),
    ),
    moves: moves.moves,
    selectedRank: moves.selectedRank,
    editText,
    replaceSelectedText,
    labelOf: (id: string) => draft.elementsById.value.get(id)?.text ?? null,
    copyConflictDetails: () => copyConflictDetails(store),
  }
}

/** The draft, as the scene is fed with it. */
function useDraftFeed(
  store: EditorStore,
  draft: ReturnType<typeof useDraftModel>,
  selection: ReturnType<typeof useDraftSelection>,
): ComputedRef<SceneFeed> {
  return computed<SceneFeed>(() => ({
    pages: store.pages,
    elements: draft.sceneElements.value,
    selectedIds: selection.selectedIds.value,
    changedIds: draft.changedIds.value,
    veils: draft.veils.value,
    markdown: store.effective?.result.contentMarkdown ?? null,
    structure: draft.structure.value,
    pick: selection.pick,
    clear: selection.clear,
  }))
}

async function copyConflictDetails(store: EditorStore): Promise<void> {
  try {
    await navigator.clipboard.writeText(store.conflictDetails)
  } catch {
    // Clipboard access is unavailable in some browser contexts.
  }
}

// ------------------------------------------------------------ loading

/**
 * Editing starts: the draft of this analysis is loaded. `loaded` stays true
 * after editing stops, so the workspace can still carry the selection back.
 */
function useDraftLoad(props: EditProps, store: EditorStore) {
  const loaded = ref(false)
  const ready = computed(() => props.editing && loaded.value && !store.loading && !store.error)

  async function load(documentId: string, analysisId: string): Promise<void> {
    loaded.value = false
    await store.load(documentId, analysisId)
    loaded.value = props.editing && props.analysis.id === analysisId
  }
  watch(
    () => [props.editing, props.analysis.documentId, props.analysis.id] as const,
    ([editing, documentId, analysisId], previous) => {
      if (editing) void load(documentId, analysisId)
      else if (previous?.[0]) store.cancelPreview()
    },
    { immediate: true },
  )
  onBeforeUnmount(() => store.cancelPreview())
  return { loaded: computed(() => loaded.value), ready }
}

// ------------------------------------------------------------ the draft

function useDraftModel(store: EditorStore) {
  const { t } = useI18n()
  const elementsById = computed(() => new Map(store.elements.map((item) => [item.id, item])))
  const sceneElements = computed(() =>
    toSceneElements(elementsById.value, store.elements, store.readingOrder),
  )
  // Edit marks: a dot on changed elements, a veil over the boxes the draft removes.
  const changedIds = computed(() => collectChangedIds(store.pendingCommands, store.history))
  const savedPages = computed(() => parseAnalysisPages(store.saved?.result ?? null))
  const veils = computed<SceneVeil[]>(() => {
    const removals = collectPendingRemovals(
      store.pendingCommands,
      store.saved?.model.elements ?? [],
    )
    if (!removals.size) return []
    const savedById = new Map((store.saved?.model.elements ?? []).map((item) => [item.id, item]))
    const kindByRef = new Map(
      [...removals].flatMap(([id, kind]) => {
        const ref = savedById.get(id)?.selfRef
        return ref ? [[ref, t(`analysisEditor.removed.${kind}`)] as const] : []
      }),
    )
    return buildVeils(savedPages.value, kindByRef)
  })
  const structure = computed<SceneFeed['structure']>(() => ({
    nodes: (store.effective?.tree ?? []).map(toStructureNode),
    loading: store.loading,
    failed: false,
  }))
  return { elementsById, sceneElements, changedIds, veils, structure }
}

/** The draft's elements, in reading order, as the scene shows them. */
function toSceneElements(
  byId: ReadonlyMap<string, EditorElement>,
  elements: readonly EditorElement[],
  readingOrder: readonly string[],
): SceneElement[] {
  const order = sortInReadingOrder(
    elements.map((element) => element.id),
    [...readingOrder],
  )
  const depthOf = (id: string, seen = new Set<string>()): number => {
    const parent = byId.get(id)?.parentId
    if (!parent || !byId.has(parent) || seen.has(parent)) return 0
    seen.add(parent)
    return depthOf(parent, seen) + 1
  }
  return order.flatMap((id) => {
    const element = byId.get(id)
    if (!element) return []
    return [
      {
        id,
        selfRef: element.selfRef,
        type: element.type,
        text: element.text,
        headingLevel: element.headingLevel,
        depth: depthOf(id),
        editable: element.editable && element.supportedOperations.includes('replaceText'),
        movable: element.supportedOperations.includes('moveElement'),
      },
    ]
  })
}

/** The boxes of the saved analysis that the draft removes, each under its label. */
function buildVeils(
  pages: ReturnType<typeof parseAnalysisPages>,
  labelByRef: ReadonlyMap<string, string>,
): SceneVeil[] {
  return pages.flatMap((page) =>
    page.elements.flatMap((item) => {
      const label = item.self_ref ? labelByRef.get(item.self_ref) : undefined
      return label ? [{ pageNumber: page.page_number, bbox: item.bbox, label }] : []
    }),
  )
}

/** The draft's outline, as the structure drawer shows it. */
function toStructureNode(node: EditorTreeNode): StructureNode {
  return {
    id: node.elementId,
    type: node.type,
    label: node.label,
    children: node.children.map(toStructureNode),
  }
}

// ------------------------------------------------------------ selection

function useDraftSelection(
  store: EditorStore,
  elementsById: ComputedRef<Map<string, EditorElement>>,
) {
  // One element, or two and more in `mergeSelection`.
  const multiIds = computed(() => (store.mergeSelection.length >= 2 ? store.mergeSelection : []))
  const selectedIds = computed<string[]>(() =>
    multiIds.value.length
      ? multiIds.value
      : store.selectedElementId
        ? [store.selectedElementId]
        : [],
  )
  /** Plain click: select one element. Shift, Cmd or Ctrl click: add it to the selection or take it out. */
  function pick(id: string, additive: boolean): void {
    const current = selectedIds.value
    const next = !additive
      ? [id]
      : current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id]
    store.mergeSelection = next.length >= 2 ? next : []
    store.selectedElementId = next.length >= 2 ? id : (next[0] ?? null)
  }
  function clear(): void {
    store.mergeSelection = []
    store.selectedElementId = null
  }
  /** Select the draft element of a ref (read ids are refs); clear when the draft has none. */
  function selectByRef(ref: string | null): string | null {
    const id = ref
      ? ([...elementsById.value.values()].find((item) => item.selfRef === ref)?.id ?? null)
      : null
    store.mergeSelection = []
    store.selectedElementId = id
    return id
  }
  return { multiIds, selectedIds, pick, clear, selectByRef }
}

function useReadingMoves(
  store: EditorStore,
  draft: ReturnType<typeof useDraftModel>,
  multiIds: ComputedRef<string[]>,
) {
  /** The elements on the reading line (those with a box), in reading order. */
  const readingLineIds = computed(() =>
    orderWithBoxes(draft.sceneElements.value, indexBoxes(store.pages)),
  )
  /** Where Read earlier and Read later put the selected element, on the reading line. */
  const moves = computed(() => {
    const element = multiIds.value.length ? null : store.selectedElement
    if (!element?.supportedOperations.includes('moveElement')) return { earlier: null, later: null }
    const ordered = readingLineIds.value
    const descendants = collectDescendants(draft.elementsById.value, element.id)
    return {
      earlier: findMoveTarget(ordered, element.id, 'earlier', descendants),
      later: findMoveTarget(ordered, element.id, 'later', descendants),
    }
  })
  /** Rank of the single selected element on the reading line, from 1; undefined off the line. */
  const selectedRank = computed(() => {
    const id = multiIds.value.length ? null : store.selectedElementId
    const index = id ? readingLineIds.value.indexOf(id) : -1
    return index >= 0 ? index + 1 : undefined
  })
  return { moves, selectedRank }
}

// ------------------------------------------------------------ keyboard and leaving

interface EditKeys extends EditBindings {
  selectedIds: ComputedRef<string[]>
  clear: () => void
}

/**
 * Escape closes one thing at a time: the table being corrected, the
 * selection, the block panel, the
 * history, Ask, the structure. Ctrl or Cmd+Z undoes, with Shift redoes, unless a
 * field has the keys.
 */
function useEditKeys(props: EditProps, store: EditorStore, keys: EditKeys): void {
  function closeOne(): boolean {
    if (keys.tableEditId.value) keys.tableEditId.value = null
    else if (keys.selectedIds.value.length) keys.clear()
    else if (keys.panelOpen.value) keys.panelOpen.value = false
    else if (keys.historyOpen.value) keys.historyOpen.value = false
    else if (keys.askOpen.value) keys.askOpen.value = false
    else if (keys.structureOpen.value) keys.structureOpen.value = false
    else return false
    return true
  }
  function onKeydown(event: KeyboardEvent): void {
    if (!props.editing || keys.tableId.value) return
    if (event.key === 'Escape') {
      if (closeOne()) event.preventDefault()
      return
    }
    if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== 'z') return
    if (isInField(event.target)) return
    event.preventDefault()
    if (event.shiftKey) void store.redo()
    else void store.undo()
  }
  onMounted(() => window.addEventListener('keydown', onKeydown))
  onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
}

/** Unsaved edits ask before the tab closes or the route changes, while editing. */
function useUnsavedGuards(props: EditProps, store: EditorStore): void {
  const { t } = useI18n()
  const unsaved = () => props.editing && store.hasUnsavedChanges
  function onBeforeUnload(event: BeforeUnloadEvent): void {
    if (!unsaved()) return
    event.preventDefault()
    event.returnValue = ''
  }
  onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
  onBeforeUnmount(() => window.removeEventListener('beforeunload', onBeforeUnload))
  onBeforeRouteLeave(() => !unsaved() || window.confirm(t('analysisEditor.leaveConfirm')))
}
