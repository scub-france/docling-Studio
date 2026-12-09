<template>
  <section
    class="analysis-workspace"
    data-e2e="parse-tab"
    :data-editor="editing ? 'analysis-editor' : undefined"
  >
    <div v-if="loadError" class="workspace-error" role="alert">{{ loadError }}</div>
    <EditorBanners
      v-if="draftReady"
      :preview-error="store.previewError"
      :save-error="store.saveError"
      :history-error="store.historyError"
      :conflict="store.conflict"
      :recovered-count="store.recoveredPendingCount"
      :chunks-stale="Boolean(store.effective?.chunksStale)"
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
          :highlight-ids="active.highlightIds"
          :markdown="sceneLoading ? null : active.markdown"
          :loading="sceneLoading"
          :readonly="!draftReady"
          @pick="pick"
          @clear="active.clear"
          @edit-text="editText"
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
              @edit-text="panel.openText"
              @details="panel.toggle"
              @clear="bar.clear"
            />
            <InfoBar
              v-else-if="selectedElement"
              :element="selectedElement"
              :rank="bar.rank"
              :page-number="bar.pageNumber"
              :size="bar.size"
              :can-edit="canEditSelected"
              :can-view-table="selectedElement.type === 'table' && Boolean(selectedElement.text)"
              :panel-open="panel.open.value"
              @edit="askToEdit"
              @details="panel.toggle"
              @view-table="tableId = selectedElement.id"
              @clear="bar.clear"
            />
          </template>
        </AnalysisScene>
        <Transition name="trace">
          <TraceTimeline
            v-if="traceShown"
            class="workspace-trace"
            :trace="reasoning.activeTrace"
            :running="reasoning.running"
            :selected-step-id="reasoning.selectedStepId"
            :doc-loaded="docLoaded"
            @select-step="reasoning.selectStep"
          />
        </Transition>
      </div>
      <Transition name="ask">
        <AskDrawer
          v-if="askShown"
          :document-id="analysis.documentId"
          :doc-loaded="docLoaded"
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
          :can-edit="!editing && canEditSelected"
          @replace-text="replaceSelectedText"
          @edit="askToEdit"
          @close="panel.dismiss"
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
 * The analysis, read or edited: the edit view is the read view with more to
 * do. One analysis scene is mounted for the life of the page and fed by the
 * read mode (the analysis as parsed) or by the edit mode (the draft), so
 * turning editing on or off never moves the page in view, the scroll, the
 * zoom or the view. Around the scene: the structure on the left in both
 * modes; on the right, one drawer at a time: the block panel in both modes
 * (it opens when a block is picked in Page view), the Ask drawer when
 * reading, the history when editing; the reasoning trace under the scene
 * when reading.
 *
 * While the draft loads (and if it fails to), the scene keeps the read feed;
 * the selection crosses from one mode to the other by its ref. Edit asked
 * from the info bar opens the block panel on that block once the draft is
 * there; Edit from the page header does not.
 */
import { computed, nextTick, ref, watch } from 'vue'
import type { Analysis } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { STORAGE_KEYS } from '../../../shared/storage/keys'
import { TableModal } from '../../document'
import { TraceTimeline, useReasoningStore } from '../../reasoning'
import AnalysisScene from '../scene/AnalysisScene.vue'
import { indexBoxes, orderWithBoxes } from '../scene/sceneModel'
import type { SceneView } from '../scene/types'
import { useAnalysisEditorStore } from '../store'
import AskDrawer from './AskDrawer.vue'
import BlockBar from './BlockBar.vue'
import BlockDrawer, { type PanelElement } from './BlockDrawer.vue'
import EditorBanners from './EditorBanners.vue'
import HistoryDrawer from './HistoryDrawer.vue'
import InfoBar from './InfoBar.vue'
import StructureDrawer from './StructureDrawer.vue'
import { useBlockPanel } from './blockPanel'
import { useEditMode } from './editMode'
import { useReadMode } from './readMode'
import type { SceneHandle } from './sceneFeed'

const props = withDefaults(
  defineProps<{
    analysis: Analysis
    editing: boolean
    /** From a deep link: the element to select, the page to open (read mode). */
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
/** The history drawer, shared with the header toolbar's History button. */
const historyOpen = defineModel<boolean>('historyOpen', { default: false })
/** Edit was asked from the info bar: the page turns editing on. */
const emit = defineEmits<{ edit: [] }>()

const { t } = useI18n()
const store = useAnalysisEditorStore()
const reasoning = useReasoningStore()
const scene = ref<SceneHandle | null>(null)
const view = ref<SceneView>('page')
const structureOpen = ref(readStructureOpen())

const panel = useBlockPanel({ askOpen, historyOpen })

const read = useReadMode(props, { askOpen, structureOpen, panelOpen: panel.open, scene })
const { state, docLoaded, selectedElement, canEditSelected, tableId, table } = read
const { askShown, traceShown } = read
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
} = useEditMode(props, { historyOpen, structureOpen, panelOpen: panel.open })

/** What the scene shows: the draft once it is there, the analysis as parsed until then. */
const active = computed(() => (draftReady.value ? draftFeed.value : read.feed.value))
const sceneLoading = computed(() => props.loading || (props.editing && store.loading))
const loadError = computed(() => (props.editing && !store.loading ? store.error : null))
/** Running, failed or empty: said in place of the scene, in read mode only. */
const readState = computed(() => (props.editing ? null : state.value))

// ------------------------------------------------------------ picking, and the block panel

/** A block, a station or a row was clicked. In Page view nothing shows its text: the panel does. */
function pick(id: string, additive: boolean): void {
  active.value.pick(id, additive)
  if (view.value === 'page') panel.followPick()
}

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

/** The structure drawer, as it was left: open or closed, in both modes. */
function readStructureOpen(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEYS.structureOpen) === 'on'
  } catch {
    return false
  }
}
watch(structureOpen, (open) => {
  try {
    localStorage.setItem(STORAGE_KEYS.structureOpen, open ? 'on' : 'off')
  } catch {
    // Storage can be unavailable (private mode): the drawer still works for this visit.
  }
})
/** A row of the outline: its element is selected and brought into view. */
function pickFromStructure(id: string): void {
  if (!active.value.elements.some((element) => element.id === id)) return
  pick(id, false)
  void nextTick(() => scene.value?.reveal(id))
}

// ------------------------------------------------------------ from one mode to the other

/** What the draft opens on: the block selected when editing started, its text if asked. */
let handOff: { ref: string | null; openText: boolean } | null = null
let textAsked = false

function askToEdit(): void {
  textAsked = true
  emit('edit')
}
watch(
  () => props.editing,
  (editing) => {
    if (editing) handOff = { ref: read.selectedRef.value, openText: textAsked }
    else if (loaded.value) read.select(selectedRef.value)
    textAsked = false
  },
  { immediate: true },
)
watch(draftReady, (ready) => {
  if (ready) void enterDraft()
})
/**
 * The draft is there: the block selected in read mode is selected in it.
 * A reload of the draft (after a conflict) starts with nothing selected.
 */
async function enterDraft(): Promise<void> {
  const { ref: selfRef, openText } = handOff ?? { ref: null, openText: false }
  handOff = null
  const id = selectByRef(selfRef)
  if (!id) return
  await nextTick()
  await scene.value?.reveal(id)
  // Edit asked on a block of the read view: its text is ready to type. In
  // Side by side the row itself is the field.
  if (openText && view.value !== 'twin' && store.selectedElement?.editable) await panel.openText()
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
/* The trace keeps a fixed strip under the stage; the stage takes the rest. */
.workspace-trace {
  flex: 0 0 280px;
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
  margin-right: -400px;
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
  .ask-enter-active,
  .ask-leave-active,
  .panel-enter-active,
  .panel-leave-active,
  .structure-enter-active,
  .structure-leave-active,
  .trace-enter-active,
  .trace-leave-active {
    transition: none;
  }
}
</style>
