<template>
  <section
    class="analysis-workspace"
    data-e2e="parse-tab"
    :data-editor="editing ? 'analysis-editor' : undefined"
    :data-draft="draftReady ? 'ready' : undefined"
  >
    <div v-if="loadError" class="workspace-error" role="alert">{{ loadError }}</div>
    <EditorBanners
      v-if="draftReady"
      :preview-error="store.previewError"
      :save-error="store.saveError"
      :history-error="store.historyError"
      :refresh-error="store.refreshError"
      :conflict="store.conflict"
      :recovered-count="store.recoveredPendingCount"
      :chunks-stale="Boolean(store.effective?.chunksStale)"
      @refresh="store.refreshSaved()"
      @reload-conflict="store.reloadAfterConflict()"
      @copy-conflict="copyConflictDetails"
      @discard-conflict="store.discardConflict()"
      @restore-draft="store.restoreRecoveredPending()"
      @discard-draft="store.discardRecoveredPending()"
    />
    <div class="workspace-body">
      <Transition name="structure">
        <StructureDrawer
          v-if="structureOpen && !readState"
          :nodes="active.structure.nodes"
          :selected-ids="active.selectedIds"
          :loading="active.structure.loading"
          :failed="active.structure.failed"
          :block-count="blockCount"
          @pick="pickFromStructure"
          @close="structureOpen = false"
        />
      </Transition>
      <div class="workspace-main">
        <div
          v-if="readState"
          class="workspace-state ui-empty"
          role="status"
          data-e2e="analysis-view-state"
        >
          <span class="ui-empty__title">{{ readState.title }}</span>
          <span v-if="readState.detail">{{ readState.detail }}</span>
        </div>
        <AnalysisScene
          v-else
          v-show="!tableEdit"
          ref="scene"
          v-model:view="view"
          v-model:structure-open="structureOpen"
          has-structure
          :document-id="analysis.documentId"
          :pages="active.pages"
          :elements="active.elements"
          :selected-ids="active.selectedIds"
          :changed-ids="active.changedIds"
          :veils="active.veils"
          :highlight-ids="ask.highlightIds.value"
          :quotes="ask.quotes.value"
          :quote-focus="ask.quoteFocus.value"
          :markdown="sceneLoading ? null : active.markdown"
          :loading="sceneLoading"
          :readonly="!draftReady"
          :reviews="reviews"
          :confidence="sceneConfidence"
          @page-change="(pageNumber) => (pageInView = pageNumber)"
          @toggle-review="(pageNumber) => pageReviews.toggle(pageNumber)"
          @pick="pick"
          @clear="active.clear"
          @edit-text="editText"
          @move="(id, targetId, placement) => store.moveElement(id, targetId, placement)"
          @view-table="(id) => (tableId = id)"
        >
          <template #bar="bar">
            <BlockBar
              v-if="draftReady"
              :view="bar.view"
              :reading-line="bar.readingLine"
              :rank="bar.rank"
              :moves="moves"
              :panel-open="panel.open.value"
              :can-view-table="canViewTable"
              @edit-text="panel.openText"
              @details="panel.toggle"
              @view-table="viewSelectedTable"
              @edit-table="editSelectedTable"
              @clear="bar.clear"
            />
            <InfoBar
              v-else-if="selectedElement"
              :element="selectedElement"
              :rank="bar.rank"
              :page-number="bar.pageNumber"
              :size="bar.size"
              :can-view-table="canViewTable"
              :panel-open="panel.open.value"
              @details="panel.toggle"
              @view-table="viewSelectedTable"
              @clear="bar.clear"
            />
          </template>
        </AnalysisScene>
        <!-- One table, corrected beside its crop (#461): it takes the place of
             the scene, which keeps its view and its scroll for the way back. -->
        <TableWorkbench
          v-if="tableEdit"
          :document-id="analysis.documentId"
          :element="tableEdit.element"
          :page="tableEdit.page"
          :busy="store.previewing"
          :error="store.tableEditError ?? store.previewError"
          @edit="(operation) => store.queueTableEdit(tableEdit!.element.id, operation)"
          @close="tableEditId = null"
        />
      </div>
      <Transition name="ask">
        <AskPanel
          v-if="askShown"
          :level="ask.level.value"
          :remote="ask.remote.value"
          :scope="ask.scope.value"
          :outline="ask.outline.value"
          :page-count="active.pages.length"
          :ready="docLoaded && !readState"
          @cite="ask.revealCitation"
          @section="ask.revealSection"
          @close="askOpen = false"
        />
      </Transition>
      <Transition name="panel">
        <BlockDrawer
          v-if="panel.open.value && !readState"
          :ref="panel.drawer"
          :element="panelElement"
          :selected-count="active.selectedIds.length"
          :rank="panelRank"
          :editable="draftReady && panelEditable"
          :editing="draftReady"
          @replace-text="replaceSelectedText"
          @close="panel.dismiss"
        />
      </Transition>
      <Transition name="panel">
        <ConfidenceDrawer
          v-if="confidenceOpen && confidence && !readState"
          :confidence="confidence"
          :level="view === 'overview' ? 'document' : 'page'"
          :page-number="pageInView"
          :has-blocks="blocksRated"
          :uncertain="uncertainBlocks"
          :block-total="ratedBlockCount"
          :selected-ids="active.selectedIds"
          :verified-pages="verifiedPages"
          @open-page="openPageFromConfidence"
          @pick-block="pickFromConfidence"
          @close="confidenceOpen = false"
        />
      </Transition>
      <Transition name="panel">
        <HistoryDrawer
          v-if="editing && historyOpen"
          :history="store.history"
          :can-change="store.canChangeSavedHistory"
          :label-of="labelOf"
          @set-active="(sequence, active) => store.setSavedCommandActive(sequence, active)"
          @close="historyOpen = false"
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
 * The analysis, read and edited in one place: there is no edit mode to
 * enter. One analysis scene is mounted for the life of the page and fed by
 * the read mode (the analysis as parsed) until the draft is there, then by
 * the edit mode (the draft), so the page in view, the scroll, the zoom and
 * the view never move when the draft arrives. An analysis that cannot be
 * edited (`editing` false) stays on the read feed. Around the scene: the structure on the left in both
 * modes; on the right, one drawer at a time: the block panel in both modes
 * (it opens when a block is picked in Page view), the Ask panel, the
 * confidence panel, the history when editing.
 *
 * While the draft loads (and if it fails to), the scene keeps the read feed,
 * and stays usable: what is selected then is selected in the draft when it
 * arrives. Ask and the deep links speak in refs: the workspace maps them to
 * whatever feeds the scene. What Ask quotes is drawn in the pages themselves;
 * nothing of it floats over the document.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { Analysis } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { useStoredSwitch } from '../../../shared/composables/useStoredSwitch'
import { STORAGE_KEYS } from '../../../shared/storage/keys'
import { TableModal } from '../../document'
import { appLocale } from '@/shared/appConfig'
import { AskPanel, useAskStore } from '@/features/ask'
import {
  ConfidenceDrawer,
  UNCERTAIN_BELOW,
  blockKey,
  blockTone,
  formatScore,
  hasBlockScores,
  matchBlockScores,
  parseConfidence,
  toneOf,
  type UncertainBlock,
} from '@/features/confidence'
import { usePageReviewStore } from '@/features/page-review'
import { collectPendingPages } from '../editorView'
import AnalysisScene from '../scene/AnalysisScene.vue'
import { useElementLabels } from '../scene/elementLabels'
import { boxRef, indexBoxes, orderWithBoxes, overviewTint } from '../scene/sceneModel'
import type { SceneConfidence, ScenePageReviews, SceneView } from '../scene/types'
import { useAnalysisEditorStore } from '../store'
import BlockBar from './BlockBar.vue'
import BlockDrawer, { type PanelElement } from './BlockDrawer.vue'
import EditorBanners from './EditorBanners.vue'
import HistoryDrawer from './HistoryDrawer.vue'
import InfoBar from './InfoBar.vue'
import StructureDrawer from './StructureDrawer.vue'
import TableWorkbench from './TableWorkbench.vue'
import { useAskMode } from './askMode'
import { useBlockPanel } from './blockPanel'
import { useEditMode } from './editMode'
import { useReadMode } from './readMode'
import type { SceneFeed, SceneHandle } from './sceneFeed'

const props = withDefaults(
  defineProps<{
    analysis: Analysis
    editing: boolean
    /** From a deep link: the element to select, the page to open (read mode). */
    focusRef?: string
    page?: number
    /** The analysis is a frame (page sizes only) until its content arrives. */
    loading?: boolean
  }>(),
  { focusRef: undefined, page: undefined, loading: false },
)
/** The Ask panel, shared with the header's Ask button. */
const askOpen = defineModel<boolean>('askOpen', { default: false })
/** The history drawer, shared with the header toolbar's History button. */
const historyOpen = defineModel<boolean>('historyOpen', { default: false })
/** The confidence panel, shared with the header's confidence chip. */
const confidenceOpen = defineModel<boolean>('confidenceOpen', { default: false })
const { t } = useI18n()
const store = useAnalysisEditorStore()
const scene = ref<SceneHandle | null>(null)
const view = ref<SceneView>('page')
/** The structure drawer, as it was left: open or closed, in both modes. */
const structureOpen = useStoredSwitch(STORAGE_KEYS.structureOpen, false)

const panel = useBlockPanel({ askOpen, historyOpen, confidenceOpen })

/** The table open at full size, whichever feed it comes from. */
const tableId = ref<string | null>(null)
/** The table of the draft being corrected in its workbench (#461). */
const tableEditId = ref<string | null>(null)

// Ask reads what the scene shows, which is built further down: it asks for it late.
const ask = useAskMode(props, { askOpen, scene, view, feed: () => active.value })
const askShown = ask.shown

const read = useReadMode(props, {
  askOpen,
  askShown,
  structureOpen,
  panelOpen: panel.open,
  tableId,
  scene,
  reveal: revealRef,
})
const { state, docLoaded, selectedElement } = read
const {
  feed: draftFeed,
  loaded,
  ready: draftReady,
  multiIds,
  selectByRef,
  selectedRef,
  moves,
  selectedRank,
  editText,
  replaceSelectedText,
  labelOf,
  copyConflictDetails,
} = useEditMode(props, {
  historyOpen,
  structureOpen,
  panelOpen: panel.open,
  askOpen,
  tableId,
  tableEditId,
})

// Verified pages (#459): a completed analysis has pages to mark. A saved edit
// can change which pages still hold what was verified, so the marks are read
// again each time the saved result moves.
const pageReviews = usePageReviewStore()
const askThread = useAskStore()
watch(
  () => [props.analysis.id, props.analysis.status] as const,
  ([id, status]) => {
    if (status === 'COMPLETED') void pageReviews.load(id)
    else pageReviews.reset()
  },
  { immediate: true },
)
watch(
  () => store.saved?.appliedThroughSequence,
  (sequence, previous) => {
    if (previous === undefined || sequence === previous) return
    if (pageReviews.analysisId) void pageReviews.load(pageReviews.analysisId)
    // An answer quotes the document as it was: the thread says which ones a saved edit left behind.
    void askThread.refresh()
  },
)
onBeforeUnmount(() => pageReviews.reset())
/** Pages holding unsaved edits: what they show is not what is saved, so they wait. */
const unsavedPages = computed(() =>
  draftReady.value
    ? collectPendingPages(store.pendingCommands, store.elements, store.saved?.model.elements ?? [])
    : new Set<number>(),
)
const reviews = computed<ScenePageReviews | null>(() =>
  pageReviews.available && pageReviews.analysisId === props.analysis.id
    ? { statuses: pageReviews.statuses, unsaved: unsavedPages.value, busy: pageReviews.busy }
    : null,
)

// One drawer on the right at a time: Ask, the history and the confidence
// panel take turns too.
watch(askOpen, (open) => {
  if (!open) return
  historyOpen.value = false
  confidenceOpen.value = false
})
watch(historyOpen, (open) => {
  if (!open) return
  askOpen.value = false
  confidenceOpen.value = false
})
watch(confidenceOpen, (open) => {
  if (!open) return
  askOpen.value = false
  historyOpen.value = false
})

/** The draft's element of each ref: the deep links speak in refs. */
const draftIdByRef = computed(
  () => new Map(draftFeed.value.elements.map((element) => [element.selfRef, element.id])),
)
/** What the scene shows: the draft once it is there, the analysis as parsed until then. */
const active = computed<SceneFeed>(() => (draftReady.value ? draftFeed.value : read.feed.value))
/**
 * The blocks on all the pages, edits included. None counted while only the
 * frame is there: its pages carry no block yet, so it would read 0.
 */
const blockCount = computed(() => {
  const pages = active.value.pages
  if (props.loading || !pages.length) return null
  return pages.reduce((sum, page) => sum + page.elements.length, 0)
})
/** Bring into view the element of a ref, in whatever feeds the scene. */
async function revealRef(selfRef: string): Promise<void> {
  const id = draftReady.value ? draftIdByRef.value.get(selfRef) : selfRef
  if (id) await scene.value?.reveal(id)
}
/** Only the frame of the analysis is inert: the read feed is usable while the draft loads. */
const sceneLoading = computed(() => props.loading)
const loadError = computed(() => (props.editing && !store.loading ? store.error : null))
/** Running, failed or empty: said in place of the scene, in read mode only. */
const readState = computed(() => (props.editing ? null : state.value))

// ------------------------------------------------------------ Docling's confidence

const { typeLabel, excerpt } = useElementLabels()
const confidence = computed(() => parseConfidence(props.analysis.confidenceJson))
/** The engine gave the score of each block (the local one does, Docling Serve does not). */
const blocksRated = computed(() => hasBlockScores(confidence.value))
/** The page in view, as the scene says it. */
const pageInView = ref<number | null>(null)
/** The layout score of each page item of what the scene shows, tied by its box. */
const blockScores = computed(() => matchBlockScores(active.value.pages, confidence.value))
const formatConfidence = (value: number): string => formatScore(value, appLocale.value)
const sceneConfidence = computed<SceneConfidence | null>(() => {
  const scores = confidence.value
  if (!scores) return null
  // Every block score comes with the panel, wherever a page is shown at full
  // size: they are its detail. The low ones show at all times: they are what
  // the reader should not miss.
  const showAll = confidenceOpen.value && view.value !== 'overview'
  const shown = [...blockScores.value].flatMap(([key, value]) => {
    const tone = blockTone(value)
    return showAll || tone === 'low'
      ? [[key, { value, label: formatConfidence(value), tone }] as const]
      : []
  })
  return {
    pages: new Map(
      scores.pages.map((page) => [
        page.pageNumber,
        { label: formatConfidence(page.mean), tone: toneOf(page.grade) },
      ]),
    ),
    blocks: shown.length ? new Map(shown) : null,
  }
})
/** The rated items of the page in view, each with its element. */
const ratedBlocks = computed(() => {
  const page = active.value.pages.find((candidate) => candidate.page_number === pageInView.value)
  if (!page) return []
  const byRef = new Map(active.value.elements.map((element) => [element.selfRef, element]))
  return page.elements.flatMap((item, index) => {
    const value = blockScores.value.get(blockKey(page.page_number, index))
    const element = byRef.get(boxRef(page.page_number, index, item.self_ref))
    return value === undefined || !element ? [] : [{ element, score: value }]
  })
})
/** Counted like the list under it: an element in two boxes is one block. */
const ratedBlockCount = computed(
  () => new Set(ratedBlocks.value.map(({ element }) => element.id)).size,
)
/** The uncertain blocks of the page in view, lowest first; an element in two boxes is listed once. */
const uncertainBlocks = computed<UncertainBlock[]>(() => {
  const lowest = new Map<string, UncertainBlock>()
  for (const { element, score: value } of ratedBlocks.value) {
    if (value >= UNCERTAIN_BELOW || (lowest.get(element.id)?.score ?? 1) <= value) continue
    lowest.set(element.id, {
      id: element.id,
      title: typeLabel(element),
      detail: excerpt(element.text, 60),
      tint: overviewTint(element.type),
      score: value,
      tone: blockTone(value),
    })
  }
  return [...lowest.values()].sort((a, b) => a.score - b.score)
})
const verifiedPages = computed(
  () =>
    new Set(
      [...(reviews.value?.statuses ?? [])]
        .filter(([, status]) => status === 'verified')
        .map(([pageNumber]) => pageNumber),
    ),
)
/** From the panel: a page to look at opens in Page view, where its blocks are rated. */
async function openPageFromConfidence(pageNumber: number): Promise<void> {
  view.value = 'page'
  await nextTick()
  scene.value?.showPage(pageNumber)
}
/** From the panel: an uncertain block is selected and brought into view; the panel stays. */
function pickFromConfidence(id: string): void {
  active.value.pick(id, false)
  void scene.value?.reveal(id)
}
// The panel has nothing to say about an analysis without scores: asked for
// from the start or left open, it closes, and gives the side back.
watch(
  confidence,
  (scores) => {
    if (!scores && confidenceOpen.value) confidenceOpen.value = false
  },
  { immediate: true },
)

// ------------------------------------------------------------ picking, and the block panel

/** A block, a station or a row was clicked. In Page view nothing shows its text: the panel does. */
function pick(id: string, additive: boolean): void {
  active.value.pick(id, additive)
  if (view.value === 'page') panel.followPick()
}
// Side by side shows the text in its rows and the Overview has no selection:
// the panel steps aside there, and comes back to Page with what is selected.
watch(view, (next) => {
  if (next !== 'page') panel.hide()
  else if (active.value.selectedIds.length) panel.followPick()
})

/** The table open at full size, and whether the single selected element is one to open. */
const TABLE_TYPES = ['table', 'document_index']
const table = computed(() =>
  tableId.value
    ? (active.value.elements.find((element) => element.id === tableId.value) ?? null)
    : null,
)
const canViewTable = computed(() => {
  const element = panelElement.value
  return Boolean(element?.text) && TABLE_TYPES.includes(element?.type ?? '')
})
function viewSelectedTable(): void {
  tableId.value = panelElement.value?.id ?? null
}

// The table being corrected (#461), with the page it is on for its crop.
const tableEdit = computed(() => {
  if (!draftReady.value || !tableEditId.value) return null
  const element = store.elements.find((candidate) => candidate.id === tableEditId.value)
  if (!element?.table) return null
  const pageNumber = element.provenance[0]?.page
  const page = store.pages.find((candidate) => candidate.page_number === pageNumber) ?? null
  return { element, page }
})
function editSelectedTable(): void {
  if (!store.selectedElement?.table) return
  store.tableEditError = null
  // The block panel would sit beside a grid it says nothing about.
  panel.hide()
  tableEditId.value = store.selectedElement.id
}
watch(
  () => [tableEditId.value, tableEdit.value] as const,
  async ([id, open], [previousId]) => {
    // The table went away under the workbench (an undo, a discard): close it.
    if (id && !open && draftReady.value) tableEditId.value = null
    // Back on the scene: the table that was corrected is in view.
    if (!id && previousId) {
      await nextTick()
      await scene.value?.reveal(previousId)
    }
  },
)

/** The single selected element, as the panel shows it: the draft's, or the analysis's as parsed. */
const panelElement = computed<PanelElement | null>(() => {
  if (draftReady.value) return multiIds.value.length ? null : store.selectedElement
  const element = selectedElement.value
  if (!element) return null
  const boxes = indexBoxes(active.value.pages).get(element.selfRef) ?? []
  const provenance = boxes.map((box) => ({ page: box.pageNumber, bbox: box.bbox }))
  return { ...element, provenance }
})
const panelEditable = computed(() => {
  const element = multiIds.value.length ? null : store.selectedElement
  return Boolean(element?.editable && element.supportedOperations.includes('replaceText'))
})
/** Rank of the panel's element on the reading line, from 1; undefined off the line. */
const panelRank = computed(() => {
  if (draftReady.value) return selectedRank.value
  const id = panelElement.value?.id
  if (!id) return undefined
  const index = orderWithBoxes(active.value.elements, indexBoxes(active.value.pages)).indexOf(id)
  return index >= 0 ? index + 1 : undefined
})

// ------------------------------------------------------------ the structure

/** A row of the outline: its element is selected and brought into view. */
function pickFromStructure(id: string): void {
  if (!active.value.elements.some((element) => element.id === id)) return
  pick(id, false)
  void nextTick(() => scene.value?.reveal(id))
}

// ------------------------------------------------------------ from one mode to the other

// Editing stops (the editor was switched off): what was selected stays selected as parsed.
watch(
  () => props.editing,
  (editing) => {
    if (!editing && loaded.value) read.select(selectedRef.value)
  },
)
watch(draftReady, (ready) => {
  if (ready) void adoptReadSelection(read.selectedRef.value)
})
// A deep link followed while the draft is on screen selects as parsed: the draft takes it over.
watch(read.selectedRef, (selfRef) => {
  if (draftReady.value && selfRef) void adoptReadSelection(selfRef)
})
/**
 * The draft takes over what was selected as parsed (a block picked while it
 * was loading, a deep link), once: a later reload of the draft, after a
 * conflict, starts with nothing selected.
 */
async function adoptReadSelection(selfRef: string | null): Promise<void> {
  read.select(null)
  const id = selectByRef(selfRef)
  if (!id) return
  await nextTick()
  await scene.value?.reveal(id)
}
</script>

<style scoped>
.analysis-workspace {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
}
/* The drawers sit beside the scene, so they never hide part of a page. */
.workspace-body {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1;
}
.workspace-main {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}
.workspace-state {
  flex: 1;
  justify-content: center;
}
.workspace-error {
  margin: 0;
  padding: 12px 24px;
  color: var(--error);
  font-size: 13px;
  text-align: center;
}
/* A drawer slides in from the right and the scene glides aside with it. */
.ask-enter-active,
.ask-leave-active,
.panel-enter-active,
.panel-leave-active,
.structure-enter-active,
.structure-leave-active {
  transition: margin 240ms var(--ease-out);
}
.ask-enter-from,
.ask-leave-to {
  margin-right: -460px;
}
.panel-enter-from,
.panel-leave-to {
  margin-right: -340px;
}
/* The structure does the same from the left. */
.structure-enter-from,
.structure-leave-to {
  margin-left: -300px;
}
@media (prefers-reduced-motion: reduce) {
  .ask-enter-active,
  .ask-leave-active,
  .panel-enter-active,
  .panel-leave-active,
  .structure-enter-active,
  .structure-leave-active {
    transition: none;
  }
}
</style>
