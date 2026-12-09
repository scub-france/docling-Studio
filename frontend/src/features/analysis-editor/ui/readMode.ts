/**
 * The read mode of the analysis workspace: the scene fed by the finished
 * analysis itself (its pages and their items), with no editor loaded. One
 * element at a time is selected; the info bar speaks of it. Deep links
 * (`?ref=&page=`) select and reveal an element in Page view. The structure is
 * the document's outline, fetched the first time the drawer opens. With the
 * reasoning flag on, the Ask drawer opens beside the scene and the trace of
 * the selected turn shows under it: a selected step points out the elements
 * it read.
 */
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
  type ComputedRef,
  type Ref,
} from 'vue'
import type { Analysis, DocTreeNode } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { parseAnalysisPages } from '../../../shared/analysisPages'
import { fetchDocumentTree, useDocumentStore } from '../../document'
import { useFeatureFlagStore } from '../../feature-flags'
import { useReasoningStore } from '../../reasoning'
import { buildReadElements } from '../readElements'
import type { SceneElement } from '../scene/types'
import type { StructureNode } from './StructureDrawer.vue'
import { isInField, type SceneFeed, type SceneHandle } from './sceneFeed'

type ReadProps = Readonly<{
  analysis: Analysis
  editing: boolean
  focusRef?: string
  page?: number
  loading: boolean
  canEdit: boolean
}>

interface ReadBindings {
  askOpen: Ref<boolean>
  structureOpen: Ref<boolean>
  /** The block panel, which the workspace owns: Escape closes it in its turn. */
  panelOpen: Ref<boolean>
  scene: Ref<SceneHandle | null>
}

type ById = ComputedRef<Map<string, SceneElement>>
type ViewState = { title: string; detail?: string } | null

const NONE: ReadonlySet<string> = new Set()

export function useReadMode(props: ReadProps, bindings: ReadBindings) {
  const model = useReadModel(props)
  const selection = useReadSelection(props, model.elementById)
  const ask = useAskAndTrace(props, model.elementById, bindings)
  const structure = useReadStructure(props, model.state, bindings.structureOpen)
  useDeepLink(props, { ...model, selectedId: selection.selectedId, scene: bindings.scene })
  useReadSelectionUpkeep(props, { ...model, ...selection })
  useReadKeys(props, {
    ...selection,
    panelOpen: bindings.panelOpen,
    askShown: ask.shown,
    askOpen: bindings.askOpen,
  })

  return {
    feed: useReadFeed(props, { model, selection, ask, structure }),
    state: model.state,
    docLoaded: model.docLoaded,
    selectedElement: selection.selectedElement,
    /** Read ids are refs: the selection, as the edit mode looks it up. */
    selectedRef: computed(() => selection.selectedId.value),
    canEditSelected: selection.canEditSelected,
    select: selection.select,
    tableId: selection.tableId,
    table: selection.table,
    askShown: ask.shown,
    traceShown: ask.traceShown,
  }
}

interface ReadParts {
  model: ReturnType<typeof useReadModel>
  selection: ReturnType<typeof useReadSelection>
  ask: ReturnType<typeof useAskAndTrace>
  structure: SceneFeed['structure']
}

/** The analysis as parsed, as the scene is fed with it. */
function useReadFeed(props: ReadProps, parts: ReadParts): ComputedRef<SceneFeed> {
  const { model, selection, ask, structure } = parts
  return computed<SceneFeed>(() => ({
    pages: model.pages.value,
    elements: model.elements.value,
    selectedIds: selection.selectedIds.value,
    changedIds: NONE,
    veils: [],
    highlightIds: ask.highlightIds.value,
    markdown: props.analysis.contentMarkdown,
    structure,
    pick: (id) => selection.pick(id),
    clear: () => (selection.selectedId.value = null),
  }))
}

/** The analysis as the scene reads it: its pages, its elements in reading order. */
function useReadModel(props: ReadProps) {
  const { t } = useI18n()
  const pages = computed(() => parseAnalysisPages(props.analysis))
  const elements = computed(() => buildReadElements(pages.value))
  const elementById = computed(() => new Map(elements.value.map((item) => [item.id, item])))
  /** Nothing to show yet, or ever: the same messages as the old view, in place of the scene. */
  const state = computed<ViewState>(() => describeState(props.analysis, pages.value.length, t))
  const docLoaded = computed(() => !props.loading && pages.value.length > 0)
  return { pages, elements, elementById, state, docLoaded }
}

/** One element selected at a time, and the table open at full size, if any. */
function useReadSelection(props: ReadProps, elementById: ById) {
  const reasoning = useReasoningStore()
  const selectedId = ref<string | null>(null)
  const tableId = ref<string | null>(null)
  const selectedElement = computed(() =>
    selectedId.value ? (elementById.value.get(selectedId.value) ?? null) : null,
  )
  const table = computed(() =>
    tableId.value && !props.editing ? (elementById.value.get(tableId.value) ?? null) : null,
  )
  const canEditSelected = computed(() => {
    const ref = selectedElement.value?.selfRef
    return props.canEdit && !props.editing && Boolean(ref && isEditableRef(ref))
  })
  /** A block, a station or a row: select it, and find the trace step that read it. */
  function pick(id: string): void {
    selectedId.value = id
    reasoning.selectStepByCitation(id)
  }
  /** Select an element by its ref, when this analysis has it; nothing otherwise. */
  function select(ref: string | null): void {
    selectedId.value = ref && elementById.value.has(ref) ? ref : null
  }
  const selectedIds = computed(() => (selectedId.value ? [selectedId.value] : []))
  return { selectedId, selectedIds, selectedElement, tableId, table, canEditSelected, pick, select }
}

function describeState(
  analysis: Analysis,
  pageCount: number,
  t: (key: string) => string,
): ViewState {
  const { status, errorMessage } = analysis
  if (status === 'PENDING' || status === 'RUNNING') return { title: t('studio.analysisRunning') }
  if (status === 'FAILED') {
    return { title: t('results.analysisFailed'), detail: errorMessage ?? undefined }
  }
  return pageCount ? null : { title: t('parse.noAnalysis') }
}

/**
 * The editor changes text items only (headings, paragraphs, list items):
 * Docling keeps them under `#/texts/`. Tables, pictures and groups are not
 * editable yet, so Edit is not offered on them.
 */
function isEditableRef(selfRef: string): boolean {
  return selfRef.startsWith('#/texts/')
}

// ------------------------------------------------------------ Ask and trace

function useAskAndTrace(props: ReadProps, elementById: ById, bindings: ReadBindings) {
  const reasoning = useReasoningStore()
  const documentStore = useDocumentStore()
  const featureFlags = useFeatureFlagStore()
  // Same gate as the old Ask tab: the backend runs reasoning and ASK_MODE shows it.
  const available = computed(() => featureFlags.isEnabled('reasoning'))
  const shown = computed(() => bindings.askOpen.value && available.value && !props.editing)
  /**
   * The trace strip takes a third of the stage: it only shows once a question
   * has been asked. Before that, the drawer's own empty state says what to do.
   */
  const traceShown = computed(
    () => shown.value && (reasoning.running || reasoning.activeTrace !== null),
  )
  /** The elements the selected step read: pointed out while the trace shows. */
  const highlightIds = computed<ReadonlySet<string>>(() => {
    if (!shown.value || !reasoning.selectedStepId) return NONE
    const step = reasoning.activeTrace?.steps.find((item) => item.id === reasoning.selectedStepId)
    const read = (step?.citations ?? []).filter((ref) => elementById.value.has(ref))
    return read.length ? new Set(read) : NONE
  })
  // A selected step focuses its first citation through the document store; the
  // tick bumps on every click, so selecting the same step again reveals it again.
  watch(
    () => documentStore.focusTick,
    () => {
      const ref = documentStore.focusedRef
      if (shown.value && ref && elementById.value.has(ref)) void bindings.scene.value?.reveal(ref)
    },
  )
  watch(available, (on) => {
    if (!on) bindings.askOpen.value = false
  })
  return { shown, traceShown, highlightIds }
}

// ------------------------------------------------------------ structure

function toStructureNode(node: DocTreeNode): StructureNode {
  return {
    id: node.ref,
    type: node.type,
    label: node.label,
    children: node.children.map(toStructureNode),
  }
}

/** The outline of the document, fetched the first time the drawer opens on this analysis. */
function useReadStructure(props: ReadProps, state: Ref<ViewState>, open: Ref<boolean>) {
  const structure = reactive<SceneFeed['structure'] & { loadedFor: string | null }>({
    nodes: [],
    loading: false,
    failed: false,
    loadedFor: null,
  })
  async function load(): Promise<void> {
    const { id, documentId } = props.analysis
    if (structure.loadedFor === id || structure.loading) return
    structure.loading = true
    structure.failed = false
    try {
      const tree = await fetchDocumentTree(documentId, id)
      if (props.analysis.id !== id) return
      structure.nodes = tree.map(toStructureNode)
      structure.loadedFor = id
    } catch {
      structure.failed = true
    } finally {
      structure.loading = false
    }
  }
  // The editor brings its own outline: the read one is only fetched to be read.
  watch(
    () => [open.value, props.analysis.id, props.loading, props.editing, Boolean(state.value)],
    ([isOpen, , loading, editing, blocked]) => {
      if (isOpen && !loading && !editing && !blocked) void load()
    },
    { immediate: true },
  )
  return structure
}

// ------------------------------------------------------------ deep links

interface DeepLinkState {
  state: Ref<ViewState>
  elementById: ById
  selectedId: Ref<string | null>
  scene: Ref<SceneHandle | null>
}

/**
 * `?ref=` selects the element and brings it into view in Page view; `?page=`
 * alone (or with a ref that is not in this analysis) brings that page into
 * view. Applied once the content is there, and again when the link changes.
 */
function useDeepLink(props: ReadProps, link: DeepLinkState): void {
  async function open(): Promise<void> {
    if (props.loading || props.editing || link.state.value) return
    if (!props.focusRef && !props.page) return
    await nextTick()
    const scene = link.scene.value
    if (!scene) return
    scene.setView('page')
    await nextTick()
    const ref = props.focusRef && link.elementById.value.has(props.focusRef) ? props.focusRef : null
    if (ref) {
      link.selectedId.value = ref
      await scene.reveal(ref)
    } else if (props.page) {
      scene.showPage(props.page)
    }
  }
  watch(
    () => [props.focusRef, props.page, props.loading, Boolean(link.state.value)] as const,
    () => void open(),
    { immediate: true },
  )
}

// ------------------------------------------------------------ upkeep

function useReadSelectionUpkeep(
  props: ReadProps,
  read: { elementById: ById; selectedId: Ref<string | null>; tableId: Ref<string | null> },
): void {
  const reasoning = useReasoningStore()
  // The conversation belongs to the document: a new document starts a new one.
  watch(
    () => props.analysis.documentId,
    (id) => {
      reasoning.reset(id)
      read.selectedId.value = null
    },
    { immediate: true },
  )
  // A selection that the content no longer has (the frame was replaced) goes.
  watch(read.elementById, (byId) => {
    if (read.selectedId.value && !byId.has(read.selectedId.value)) read.selectedId.value = null
    if (read.tableId.value && !byId.has(read.tableId.value)) read.tableId.value = null
  })
  // The table viewer belongs to the read mode: editing closes it.
  watch(
    () => props.editing,
    (editing) => {
      if (editing) read.tableId.value = null
    },
  )
}

// ------------------------------------------------------------ keyboard

interface ReadKeys {
  selectedId: Ref<string | null>
  panelOpen: Ref<boolean>
  tableId: Ref<string | null>
  askShown: Ref<boolean>
  askOpen: Ref<boolean>
}

/**
 * Escape: drop the selection, then close the block panel, then the Ask drawer. Fields keep their own
 * Escape, and so does the table viewer: listening in the capture phase, this
 * runs before the viewer closes itself, so one Escape does one thing.
 */
function useReadKeys(props: ReadProps, keys: ReadKeys): void {
  function onKeydown(event: KeyboardEvent): void {
    if (props.editing || event.key !== 'Escape' || keys.tableId.value) return
    if (isInField(event.target)) return
    if (keys.selectedId.value) keys.selectedId.value = null
    else if (keys.panelOpen.value) keys.panelOpen.value = false
    else if (keys.askShown.value) keys.askOpen.value = false
    else return
    event.preventDefault()
  }
  onMounted(() => window.addEventListener('keydown', onKeydown, true))
  onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown, true))
}
