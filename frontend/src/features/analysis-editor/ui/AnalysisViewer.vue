<template>
  <section class="analysis-viewer" data-e2e="parse-tab">
    <div class="viewer-body">
      <Transition name="structure">
        <StructureDrawer
          v-if="structureOpen && !state"
          :nodes="structure.nodes"
          :selected-ids="selectedIds"
          :loading="structure.loading"
          :failed="structure.failed"
          @pick="pickFromStructure"
          @close="structureOpen = false"
        />
      </Transition>
      <div class="viewer-main">
        <div
          v-if="state"
          class="viewer-state ui-empty"
          role="status"
          data-e2e="analysis-view-state"
        >
          <span class="ui-empty__title">{{ state.title }}</span>
          <span v-if="state.detail">{{ state.detail }}</span>
        </div>
        <AnalysisScene
          v-else
          ref="scene"
          v-model:view="view"
          v-model:structure-open="structureOpen"
          has-structure
          :document-id="analysis.documentId"
          :pages="pages"
          :elements="elements"
          :selected-ids="selectedIds"
          :highlight-ids="highlightIds"
          :markdown="loading ? null : analysis.contentMarkdown"
          :loading="loading"
          readonly
          @pick="pick"
          @clear="selectedId = null"
          @view-table="(id) => (tableId = id)"
        >
          <template #bar="bar">
            <InfoBar
              v-if="selectedElement"
              :element="selectedElement"
              :rank="bar.rank"
              :page-number="bar.pageNumber"
              :size="bar.size"
              :can-edit="canEdit && isEditableRef(selectedElement.selfRef)"
              :can-view-table="selectedElement.type === 'table' && Boolean(selectedElement.text)"
              @edit="editSelected"
              @view-table="tableId = selectedElement.id"
              @clear="selectedId = null"
            />
          </template>
        </AnalysisScene>
        <Transition name="trace">
          <TraceTimeline
            v-if="traceShown"
            class="viewer-trace"
            :trace="reasoning.activeTrace"
            :running="reasoning.running"
            :selected-step-id="reasoning.selectedStepId"
            :doc-loaded="docLoaded"
            @select-step="reasoning.selectStep"
          />
        </Transition>
      </div>
      <Transition name="drawer">
        <AskDrawer
          v-if="askShown"
          :document-id="analysis.documentId"
          :doc-loaded="docLoaded"
          @close="askOpen = false"
        />
      </Transition>
    </div>
    <TableModal
      v-if="table"
      :content="table.text ?? ''"
      :title="t('analysisEditor.type.table')"
      @close="tableId = null"
    />
  </section>
</template>

<script setup lang="ts">
/**
 * The read view of a finished analysis: the analysis scene in read mode,
 * wired to the analysis itself (its pages and their items), with no editor
 * loaded. A selected block carries the info bar; Edit hands its ref to the
 * page, which opens the editor on it. Deep links (`?ref=&page=`) select and
 * reveal an element in Page view. The structure drawer opens on the left, from
 * the dock: the document's outline, loaded the first time it opens; a row
 * selects its element and brings it into view. With the reasoning flag on, the Ask drawer
 * opens beside the scene and the trace of the selected turn shows under it:
 * a selected step points out the elements it read.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import type { Analysis, DocTreeNode } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { parseAnalysisPages } from '../../../shared/analysisPages'
import { TableModal, fetchDocumentTree, useDocumentStore } from '../../document'
import { useFeatureFlagStore } from '../../feature-flags'
import { TraceTimeline, useReasoningStore } from '../../reasoning'
import { buildReadElements } from '../readElements'
import AnalysisScene from '../scene/AnalysisScene.vue'
import type { SceneView } from '../scene/types'
import AskDrawer from './AskDrawer.vue'
import InfoBar from './InfoBar.vue'
import StructureDrawer, { type StructureNode } from './StructureDrawer.vue'

const props = withDefaults(
  defineProps<{
    analysis: Analysis
    /** From a deep link: the element to select, the page to open. */
    focusRef?: string
    page?: number
    /** The analysis is a frame (page sizes only) until its content arrives. */
    loading?: boolean
    /** The editor is available for this analysis: the info bar offers Edit. */
    canEdit?: boolean
  }>(),
  { focusRef: undefined, page: undefined, loading: false, canEdit: false },
)
/** The Ask drawer, shared with the header's Ask button. */
const askOpen = defineModel<boolean>('askOpen', { default: false })
/** The scene's view and the structure drawer, kept by the page across read and edit. */
const view = defineModel<SceneView>('view', { default: 'page' })
const structureOpen = defineModel<boolean>('structureOpen', { default: false })
const emit = defineEmits<{ edit: [ref: string] }>()

const { t } = useI18n()
const documentStore = useDocumentStore()
const reasoning = useReasoningStore()
const featureFlags = useFeatureFlagStore()

const scene = ref<InstanceType<typeof AnalysisScene> | null>(null)
const selectedId = ref<string | null>(null)
const tableId = ref<string | null>(null)

const pages = computed(() => parseAnalysisPages(props.analysis))
const elements = computed(() => buildReadElements(pages.value))
const elementById = computed(() => new Map(elements.value.map((element) => [element.id, element])))
const selectedIds = computed(() => (selectedId.value ? [selectedId.value] : []))
const selectedElement = computed(() =>
  selectedId.value ? (elementById.value.get(selectedId.value) ?? null) : null,
)
const table = computed(() => (tableId.value ? elementById.value.get(tableId.value) : null))
const docLoaded = computed(() => !props.loading && pages.value.length > 0)

/** Nothing to show yet, or ever: the same messages as the old view, in place of the scene. */
const state = computed<{ title: string; detail?: string } | null>(() => {
  const { status, errorMessage } = props.analysis
  if (status === 'PENDING' || status === 'RUNNING') return { title: t('studio.analysisRunning') }
  if (status === 'FAILED') {
    return { title: t('results.analysisFailed'), detail: errorMessage ?? undefined }
  }
  return pages.value.length ? null : { title: t('parse.noAnalysis') }
})

// ------------------------------------------------------------ Ask and trace

// Same gate as the old Ask tab: the backend runs reasoning and ASK_MODE shows it.
const reasoningAvailable = computed(() => featureFlags.isEnabled('reasoning'))
const askShown = computed(() => askOpen.value && reasoningAvailable.value)
/**
 * The trace strip takes a third of the stage: it only shows once a question
 * has been asked. Before that, the drawer's own empty state says what to do.
 */
const traceShown = computed(
  () => askShown.value && (reasoning.running || reasoning.activeTrace !== null),
)

/** The elements the selected step read: pointed out while the trace shows. */
const NONE: ReadonlySet<string> = new Set()
const highlightIds = computed<ReadonlySet<string>>(() => {
  if (!askShown.value || !reasoning.selectedStepId) return NONE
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
    if (askShown.value && ref && elementById.value.has(ref)) void scene.value?.reveal(ref)
  },
)

watch(reasoningAvailable, (available) => {
  if (!available) askOpen.value = false
})

// The conversation belongs to the document: a new document starts a new one.
watch(
  () => props.analysis.documentId,
  (id) => {
    reasoning.reset(id)
    selectedId.value = null
  },
  { immediate: true },
)

// ------------------------------------------------------------ structure

/** The outline of the document, fetched the first time the drawer opens on this analysis. */
const structure = reactive<{
  nodes: StructureNode[]
  loading: boolean
  failed: boolean
  loadedFor: string | null
}>({ nodes: [], loading: false, failed: false, loadedFor: null })

function toStructureNode(node: DocTreeNode): StructureNode {
  return {
    id: node.ref,
    type: node.type,
    label: node.label,
    children: node.children.map(toStructureNode),
  }
}
async function loadStructure(): Promise<void> {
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
watch(
  () => [structureOpen.value, props.analysis.id, props.loading, Boolean(state.value)] as const,
  ([open, , loading, blocked]) => {
    if (open && !loading && !blocked) void loadStructure()
  },
  { immediate: true },
)
/** A row of the outline: its element is selected and brought into view. */
function pickFromStructure(id: string): void {
  if (!elementById.value.has(id)) return
  pick(id)
  void scene.value?.reveal(id)
}

// ------------------------------------------------------------ selection

/** A block, a station or a row: select it, and find the trace step that read it. */
function pick(id: string): void {
  selectedId.value = id
  reasoning.selectStepByCitation(id)
}
/**
 * The editor changes text items only (headings, paragraphs, list items):
 * Docling keeps them under `#/texts/`. Tables, pictures and groups are not
 * editable yet, so Edit is not offered on them.
 */
function isEditableRef(selfRef: string): boolean {
  return selfRef.startsWith('#/texts/')
}
function editSelected(): void {
  if (selectedElement.value) emit('edit', selectedElement.value.selfRef)
}

// ------------------------------------------------------------ deep links

/**
 * `?ref=` selects the element and brings it into view in Page view; `?page=`
 * alone (or with a ref that is not in this analysis) brings that page into
 * view. Applied once the content is there, and again when the link changes.
 */
async function openDeepLink(): Promise<void> {
  if (props.loading || state.value || (!props.focusRef && !props.page)) return
  await nextTick()
  const view = scene.value
  if (!view) return
  view.setView('page')
  await nextTick()
  const ref = props.focusRef && elementById.value.has(props.focusRef) ? props.focusRef : null
  if (ref) {
    selectedId.value = ref
    await view.reveal(ref)
  } else if (props.page) {
    view.showPage(props.page)
  }
}
watch(
  () => [props.focusRef, props.page, props.loading, Boolean(state.value)] as const,
  () => void openDeepLink(),
  { immediate: true },
)

// A selection that the content no longer has (the frame was replaced) goes.
watch(elementById, (byId) => {
  if (selectedId.value && !byId.has(selectedId.value)) selectedId.value = null
  if (tableId.value && !byId.has(tableId.value)) tableId.value = null
})

// ------------------------------------------------------------ keyboard

/**
 * Escape: drop the selection, then close the Ask drawer. Fields keep their own
 * Escape, and so does the table viewer: listening in the capture phase, this
 * runs before the viewer closes itself, so one Escape does one thing.
 */
function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape' || tableId.value) return
  if (
    event.target instanceof HTMLElement &&
    event.target.closest('input, textarea, select, [contenteditable="true"]')
  )
    return
  if (selectedId.value) selectedId.value = null
  else if (askShown.value) askOpen.value = false
  else return
  event.preventDefault()
}
onMounted(() => window.addEventListener('keydown', onKeydown, true))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown, true))
</script>

<style scoped>
.analysis-viewer {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
}
/* The drawer sits beside the scene, so it never hides part of a page. */
.viewer-body {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1;
}
.viewer-main {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}
.viewer-state {
  flex: 1;
  justify-content: center;
}
/* The trace keeps a fixed strip under the stage; the stage takes the rest. */
.viewer-trace {
  flex: 0 0 280px;
}
/* The drawer slides in from the right and the scene glides aside with it. */
.drawer-enter-active,
.drawer-leave-active {
  transition: margin 240ms var(--ease-out);
}
.drawer-enter-from,
.drawer-leave-to {
  margin-right: -400px;
}
/* The structure does the same from the left. */
.structure-enter-active,
.structure-leave-active {
  transition: margin 240ms var(--ease-out);
}
.structure-enter-from,
.structure-leave-to {
  margin-left: -300px;
}
/* The trace rises from under the stage. */
.trace-enter-active,
.trace-leave-active {
  transition:
    flex-basis 240ms var(--ease-out),
    opacity 200ms ease;
}
.trace-enter-from,
.trace-leave-to {
  flex-basis: 0;
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .drawer-enter-active,
  .drawer-leave-active,
  .structure-enter-active,
  .structure-leave-active,
  .trace-enter-active,
  .trace-leave-active {
    transition: none;
  }
}
</style>
