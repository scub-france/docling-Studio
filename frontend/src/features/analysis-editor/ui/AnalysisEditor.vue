<template>
  <section class="analysis-editor" data-e2e="parse-tab" data-editor="analysis-editor">
    <div v-if="store.error && !store.loading" class="editor-state" role="alert">
      {{ store.error }}
    </div>
    <template v-else>
      <EditorBanners
        v-if="!store.loading"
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
      <div class="editor-canvas">
        <Transition name="structure">
          <StructureDrawer
            v-if="structureOpen"
            :nodes="structureNodes"
            :selected-ids="selectedIds"
            :loading="store.loading"
            @pick="pickFromStructure"
            @close="structureOpen = false"
          />
        </Transition>
        <AnalysisScene
          ref="scene"
          v-model:view="view"
          v-model:structure-open="structureOpen"
          has-structure
          :document-id="documentId"
          :pages="pages"
          :elements="sceneElements"
          :selected-ids="selectedIds"
          :changed-ids="changedIds"
          :veils="veils"
          :markdown="store.loading ? null : (store.effective?.result.contentMarkdown ?? null)"
          :loading="store.loading"
          @pick="pick"
          @clear="clearSelection"
          @edit-text="editText"
        >
          <template #bar="bar">
            <BlockBar
              :view="bar.view"
              :reading-line="bar.readingLine"
              :rank="bar.rank"
              :moves="moves"
              :panel-open="blockOpen"
              @edit-text="openBlockText"
              @details="toggleBlockPanel"
              @clear="clearSelection"
            />
          </template>
        </AnalysisScene>
        <Transition name="drawer">
          <BlockDrawer
            v-if="blockOpen"
            ref="blockDrawer"
            :element="multiIds.length ? null : store.selectedElement"
            :selected-count="selectedIds.length"
            :rank="selectedRank"
            @replace-text="replaceSelectedText"
            @close="blockOpen = false"
          />
        </Transition>
        <Transition name="drawer">
          <HistoryDrawer
            v-if="historyOpen"
            :history="store.history"
            :can-change="store.canChangeSavedHistory"
            :label-of="labelOf"
            @set-active="(sequence, active) => store.setSavedCommandActive(sequence, active)"
            @close="historyOpen = false"
          />
        </Transition>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * The analysis editor: the analysis scene wired to the editor store. The
 * scene shows the draft (its pages, its elements in reading order, the edit
 * marks); the edit bar of the selection docks above the dock; the structure
 * of the draft opens as a drawer on the left; on the right, one drawer at a
 * time: the block panel (the text and the details of the selected element)
 * or the history. Nothing opens over the page. The header actions (status, undo, save) live in
 * `AnalysisEditorToolbar`.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { parseAnalysisPages } from '../../../shared/analysisPages'
import { sortInReadingOrder } from '../commands'
import { collectChangedIds, collectPendingRemovals } from '../editorView'
import { collectDescendants, findMoveTarget } from '../readingMoves'
import AnalysisScene from '../scene/AnalysisScene.vue'
import { indexBoxes, orderWithBoxes } from '../scene/sceneModel'
import type { SceneElement, SceneVeil, SceneView } from '../scene/types'
import { useAnalysisEditorStore } from '../store'
import BlockBar from './BlockBar.vue'
import BlockDrawer from './BlockDrawer.vue'
import EditorBanners from './EditorBanners.vue'
import HistoryDrawer from './HistoryDrawer.vue'
import StructureDrawer, { type StructureNode } from './StructureDrawer.vue'
import type { EditorTreeNode } from '../types'

const props = defineProps<{
  documentId: string
  analysisId?: string
  previewPages?: Page[]
  /** The `self_ref` of the element to select once the editor has loaded (Edit from the read view). */
  initialRef?: string
}>()
/** The history drawer, shared with the header toolbar's History button. */
const historyOpen = defineModel<boolean>('historyOpen', { default: false })
/** The scene's view and the structure drawer, kept by the page across read and edit. */
const view = defineModel<SceneView>('view', { default: 'page' })
const structureOpen = defineModel<boolean>('structureOpen', { default: false })

const store = useAnalysisEditorStore()
const { t } = useI18n()
const scene = ref<InstanceType<typeof AnalysisScene> | null>(null)
/** The block panel, on the right; the history takes its place when it opens, and the reverse. */
const blockOpen = ref(false)
const blockDrawer = ref<InstanceType<typeof BlockDrawer> | null>(null)

const elementsById = computed(() => new Map(store.elements.map((element) => [element.id, element])))

// Pages: the analysis frame while the editor loads, then the draft's own pages.
const pages = computed<readonly Page[]>(() =>
  store.loading ? (props.previewPages ?? []) : store.pages,
)

/** The draft's elements, in reading order, as the scene shows them. */
const sceneElements = computed<SceneElement[]>(() => {
  if (store.loading) return []
  const byId = elementsById.value
  const order = sortInReadingOrder(
    store.elements.map((element) => element.id),
    store.effective?.readingOrder ?? [],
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
      },
    ]
  })
})

// Selection: one element, or two and more in `mergeSelection`.
const multiIds = computed(() => (store.mergeSelection.length >= 2 ? store.mergeSelection : []))
const selectedIds = computed<string[]>(() =>
  multiIds.value.length ? multiIds.value : store.selectedElementId ? [store.selectedElementId] : [],
)

/** The elements on the reading line (those with a box), in reading order. */
const readingLineIds = computed(() => orderWithBoxes(sceneElements.value, indexBoxes(store.pages)))

/** Where Read earlier and Read later put the selected element, on the reading line. */
const moves = computed(() => {
  const element = multiIds.value.length ? null : store.selectedElement
  if (!element?.supportedOperations.includes('moveElement')) return { earlier: null, later: null }
  const ordered = readingLineIds.value
  const descendants = collectDescendants(elementsById.value, element.id)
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

// Edit marks: a dot on changed elements, a veil over the boxes the draft removes.
const changedIds = computed(() => collectChangedIds(store.pendingCommands, store.history))
const savedPages = computed(() => parseAnalysisPages(store.saved?.result ?? null))
const veils = computed<SceneVeil[]>(() => {
  const removals = collectPendingRemovals(store.pendingCommands, store.saved?.model.elements ?? [])
  if (!removals.size || store.loading) return []
  const savedById = new Map((store.saved?.model.elements ?? []).map((item) => [item.id, item]))
  const kindByRef = new Map(
    [...removals].flatMap(([id, kind]) => {
      const ref = savedById.get(id)?.selfRef
      return ref ? [[ref, kind] as const] : []
    }),
  )
  return savedPages.value.flatMap((page) =>
    page.elements.flatMap((item) => {
      const kind = item.self_ref ? kindByRef.get(item.self_ref) : undefined
      return kind
        ? [
            {
              pageNumber: page.page_number,
              bbox: item.bbox,
              label: t(`analysisEditor.removed.${kind}`),
            },
          ]
        : []
    }),
  )
})

/** The draft's outline, as the structure drawer shows it. */
function toStructureNode(node: EditorTreeNode): StructureNode {
  return {
    id: node.elementId,
    type: node.type,
    label: node.label,
    children: node.children.map(toStructureNode),
  }
}
const structureNodes = computed(() => (store.effective?.tree ?? []).map(toStructureNode))
/** A row of the outline: its element is selected and brought into view. */
function pickFromStructure(id: string): void {
  if (!elementsById.value.has(id)) return
  pick(id, false)
  void nextTick(() => scene.value?.reveal(id))
}

function labelOf(id: string): string | null {
  return elementsById.value.get(id)?.text ?? null
}

/** Plain click: select one element. Shift, Cmd or Ctrl click: add it to the selection or take it out. */
function pick(id: string, additive: boolean): void {
  if (!additive) {
    store.mergeSelection = []
    store.selectedElementId = id
    return
  }
  const current = [...selectedIds.value]
  const next = current.includes(id) ? current.filter((item) => item !== id) : [...current, id]
  if (next.length >= 2) {
    store.mergeSelection = next
    store.selectedElementId = id
  } else {
    store.mergeSelection = []
    store.selectedElementId = next[0] ?? null
  }
}
function clearSelection(): void {
  store.mergeSelection = []
  store.selectedElementId = null
}
function editText(id: string, text: string): void {
  const element = elementsById.value.get(id)
  if (element?.editable && text !== (element.text ?? '')) store.queueReplaceText(id, text)
}
/** Open the block panel with the cursor in the text of the selected element. */
async function openBlockText(): Promise<void> {
  historyOpen.value = false
  blockOpen.value = true
  await nextTick()
  await blockDrawer.value?.focusText()
}
function toggleBlockPanel(): void {
  blockOpen.value = !blockOpen.value
  if (blockOpen.value) historyOpen.value = false
}
// One drawer on the right at a time.
watch(historyOpen, (open) => {
  if (open) blockOpen.value = false
})

/** Text typed in the block panel, for the one selected element. */
function replaceSelectedText(text: string): void {
  if (store.selectedElementId && !multiIds.value.length) editText(store.selectedElementId, text)
}
async function copyConflictDetails(): Promise<void> {
  try {
    await navigator.clipboard.writeText(store.conflictDetails)
  } catch {
    // Clipboard access is unavailable in some browser contexts.
  }
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    if (blockOpen.value) blockOpen.value = false
    else if (selectedIds.value.length) clearSelection()
    else if (historyOpen.value) historyOpen.value = false
    else if (structureOpen.value) structureOpen.value = false
    else return
    event.preventDefault()
    return
  }
  if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== 'z') return
  if (
    event.target instanceof HTMLElement &&
    event.target.closest('input, textarea, select, [contenteditable="true"]')
  )
    return
  event.preventDefault()
  if (event.shiftKey) void store.redo()
  else void store.undo()
}

function confirmLeave(): boolean {
  return !store.hasUnsavedChanges || window.confirm(t('analysisEditor.leaveConfirm'))
}

function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (!store.hasUnsavedChanges) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('beforeunload', onBeforeUnload)
  store.load(props.documentId, props.analysisId)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('beforeunload', onBeforeUnload)
  store.cancelPreview()
})
onBeforeRouteLeave(() => confirmLeave())

// Once loaded, the editor starts with nothing selected, or on the element the
// read view asked for, brought into view once the draft's pages are drawn.
watch(
  () => store.loading,
  async (loading, wasLoading) => {
    if (loading || !wasLoading) return
    clearSelection()
    const id = props.initialRef
      ? store.elements.find((element) => element.selfRef === props.initialRef)?.id
      : undefined
    if (!id) return
    store.selectedElementId = id
    await nextTick()
    await scene.value?.reveal(id)
    // Edit asked on a block of the read view: its text is ready to type. In
    // Side by side the row itself is the field.
    if (view.value !== 'twin' && store.selectedElement?.editable) await openBlockText()
  },
)
watch(
  () => [props.documentId, props.analysisId] as const,
  ([id, analysisId], [oldId, oldAnalysisId]) => {
    if (id !== oldId || analysisId !== oldAnalysisId) store.load(id, analysisId)
  },
)
</script>

<style scoped>
.analysis-editor {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
}
/* The drawer sits beside the scene, so it never hides part of a page. */
.editor-canvas {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1;
}
/* The drawer slides in from the right and the scene glides aside with it. */
.drawer-enter-active,
.drawer-leave-active {
  transition: margin 240ms var(--ease-out);
}
.drawer-enter-from,
.drawer-leave-to {
  margin-right: -340px;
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
@media (prefers-reduced-motion: reduce) {
  .drawer-enter-active,
  .drawer-leave-active,
  .structure-enter-active,
  .structure-leave-active {
    transition: none;
  }
}
.editor-state {
  margin: 0;
  padding: 48px 24px;
  color: var(--error);
  font-size: 13px;
  text-align: center;
}
</style>
