<template>
  <section class="analysis-editor" data-e2e="parse-tab" data-editor="analysis-editor">
    <div v-if="store.error && !store.loading" class="editor-state editor-state--error" role="alert">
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
        <div class="stage-area">
          <div ref="stage" class="editor-stage" data-editor-stage>
            <div v-show="tab === 'page'" class="page-stage">
              <EditorPageView
                v-if="shownPage"
                :document-id="documentId"
                :page="shownPage"
                :zoom="zoom"
                :element-by-ref="store.loading ? emptyRefs : elementByRef"
                :selected-refs="selectedRefs"
                :anchor-ref="anchorRef"
                :changed-ids="changedIds"
                :veils="veils"
                :order-by-ref="orderByRef"
                :next-ref="nextRef"
                :show-boxes="showBoxes"
                :show-order="showOrder"
                :interactive="!store.loading"
                :describe="describe"
                @pick="pick"
              >
                <template #default="{ anchor, width }">
                  <BlockBar
                    v-if="barVisible && anchor && anchorOnPage"
                    :placement="placeBlockBar(anchor, width)"
                    :order-number="selectedOrder"
                    @move="startMove"
                    @clear="clearSelection"
                  />
                </template>
              </EditorPageView>
              <p v-else-if="!store.loading" class="editor-state">
                {{ t('analysisEditor.noPages') }}
              </p>
            </div>
            <div v-if="tab === 'markdown'" class="markdown-stage">
              <pre
                v-if="store.effective && !store.loading"
                class="markdown-preview"
                data-e2e="analysis-editor-markdown"
                >{{ store.effective?.result.contentMarkdown }}</pre
              >
            </div>
          </div>

          <div v-if="barVisible && !anchorOnPage" class="docked-bar">
            <BlockBar
              :placement="null"
              :order-number="selectedOrder"
              @move="startMove"
              @clear="clearSelection"
            />
          </div>

          <button
            v-if="panel !== 'structure' && !store.loading"
            type="button"
            class="structure-chip"
            data-e2e="analysis-editor-structure-toggle"
            aria-expanded="false"
            @click="panel = 'structure'"
          >
            <svg v-bind="icon" aria-hidden="true"><path d="M4 6h16M8 12h12M12 18h8" /></svg>
            <span>{{ t('analysisEditor.structure') }}</span>
            <span class="chip-count">{{ store.elements.length }}</span>
          </button>

          <div class="view-pill" role="toolbar" :aria-label="t('analysisEditor.viewControls')">
            <div class="segmented" role="group" :aria-label="t('analysisEditor.viewMode')">
              <button
                type="button"
                :aria-pressed="tab === 'page'"
                data-e2e="analysis-editor-page-tab"
                @click="tab = 'page'"
              >
                {{ t('analysisEditor.pageTab') }}
              </button>
              <button
                type="button"
                :aria-pressed="tab === 'markdown'"
                data-e2e="analysis-editor-markdown-tab"
                @click="tab = 'markdown'"
              >
                {{ t('analysisEditor.markdown') }}
              </button>
            </div>
            <template v-if="tab === 'page' && pageNumbers.length">
              <span class="pill-sep" aria-hidden="true" />
              <button
                type="button"
                class="pill-icon"
                data-e2e="page-prev"
                :disabled="pageIndex <= 0"
                :aria-label="t('workspace.pagePrev')"
                @click="goToPage(pageIndex - 1)"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
              </button>
              <span class="pill-value" data-e2e="analysis-editor-page-number">{{
                t('analysisEditor.pageCount', { n: currentPage, total: pageNumbers.length })
              }}</span>
              <button
                type="button"
                class="pill-icon"
                data-e2e="page-next"
                :disabled="pageIndex >= pageNumbers.length - 1"
                :aria-label="t('workspace.pageNext')"
                @click="goToPage(pageIndex + 1)"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
              </button>
              <span class="pill-sep" aria-hidden="true" />
              <button
                type="button"
                class="pill-icon"
                :disabled="zoom === stepZoom(zoom, -1)"
                :aria-label="t('analysisEditor.zoomOut')"
                @click="zoom = stepZoom(zoom, -1)"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M5 12h14" /></svg>
              </button>
              <span class="pill-value">{{ zoom }}%</span>
              <button
                type="button"
                class="pill-icon"
                :disabled="zoom === stepZoom(zoom, 1)"
                :aria-label="t('analysisEditor.zoomIn')"
                @click="zoom = stepZoom(zoom, 1)"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
              </button>
              <span class="pill-sep" aria-hidden="true" />
              <button
                type="button"
                class="pill-toggle"
                data-e2e="analysis-editor-boxes-toggle"
                :aria-pressed="showBoxes"
                :title="t('analysisEditor.boxesHint')"
                @click="showBoxes = !showBoxes"
              >
                {{ t('analysisEditor.boxes') }}
              </button>
              <button
                type="button"
                class="pill-toggle"
                data-e2e="analysis-editor-reading-order-toggle"
                :aria-pressed="showOrder"
                :title="t('analysisEditor.orderHint')"
                @click="showOrder = !showOrder"
              >
                {{ t('analysisEditor.order') }}
              </button>
            </template>
          </div>

          <div v-if="store.loading" class="loading-pill" role="status">
            {{ t('analysisEditor.loading') }}
          </div>
        </div>

        <StructureDrawer
          v-if="panel === 'structure'"
          v-model:select-mode="selectMode"
          v-model:collapsed="collapsed"
          :tree="store.tree"
          :element-count="store.elements.length"
          :selected-ids="selectedIds"
          :moving-id="movingId"
          :moving-label="movingLabel"
          :blocked-ids="blockedIds"
          :changed-ids="changedIds"
          :order-by-id="showOrder ? orderById : undefined"
          :next-id="showOrder ? nextId : null"
          :is-movable="isMovable"
          :layers="layers"
          @select="pickFromTree"
          @drop="drop"
          @drag-start="(id) => (movingId = id)"
          @cancel-move="movingId = null"
          @close="closePanel"
        />
        <HistoryDrawer
          v-if="panel === 'history'"
          :history="store.history"
          :can-change="store.canChangeSavedHistory"
          :label-of="labelOf"
          @set-active="(sequence, active) => store.setSavedCommandActive(sequence, active)"
          @close="panel = null"
        />
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * The analysis editor: the PDF page fills the screen, the selected block gets
 * a bar of actions, and the structure tree and the history open as drawers.
 * The header actions (status, undo, save) live in `AnalysisEditorToolbar`.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { parseAnalysisPages } from '../../../shared/analysisPages'
import {
  DEFAULT_ZOOM,
  collectChangedIds,
  collectPendingRemovals,
  countByType,
  placeBlockBar,
  stepZoom,
  toPixelRect,
} from '../editorView'
import { useAnalysisEditorStore } from '../store'
import type { EditorElement } from '../types'
import BlockBar from './BlockBar.vue'
import EditorBanners from './EditorBanners.vue'
import EditorPageView from './EditorPageView.vue'
import HistoryDrawer from './HistoryDrawer.vue'
import StructureDrawer from './StructureDrawer.vue'
import { useElementLabels } from './elementLabels'

const props = defineProps<{ documentId: string; analysisId?: string; previewPages?: Page[] }>()
/** The open drawer, shared with the header toolbar's History button. */
const panel = defineModel<'structure' | 'history' | null>('panel', { default: null })

const store = useAnalysisEditorStore()
const { t } = useI18n()
const { describe, excerpt } = useElementLabels()
const icon = {
  width: 15,
  height: 15,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  'stroke-width': 2,
  'stroke-linecap': 'round',
  'stroke-linejoin': 'round',
} as const

const stage = ref<HTMLElement | null>(null)
const tab = ref<'page' | 'markdown'>('page')
const zoom = ref<number>(DEFAULT_ZOOM)
const currentPage = ref(1)
const showBoxes = ref(false)
const showOrder = ref(false)
const selectMode = ref(false)
const collapsed = ref(new Set<string>())
const movingId = ref<string | null>(null)
const emptyRefs = new Map<string, EditorElement>()

const elementsById = computed(() => new Map(store.elements.map((element) => [element.id, element])))
const elementByRef = computed(
  () => new Map(store.elements.map((element) => [element.selfRef, element])),
)

// Pages: the analysis frame while the editor loads, then the draft's own pages.
const pages = computed<readonly Page[]>(() =>
  store.loading ? (props.previewPages ?? []) : store.pages,
)
const pageNumbers = computed(() => pages.value.map((page) => page.page_number))
const pageIndex = computed(() => pageNumbers.value.indexOf(currentPage.value))
const shownPage = computed(
  () =>
    pages.value.find((page) => page.page_number === currentPage.value) ?? pages.value[0] ?? null,
)

// Selection: one element, or two and more in `mergeSelection`.
const multiIds = computed(() => (store.mergeSelection.length >= 2 ? store.mergeSelection : []))
const selectedIds = computed(
  () =>
    new Set(
      multiIds.value.length
        ? multiIds.value
        : store.selectedElementId
          ? [store.selectedElementId]
          : [],
    ),
)
const selectedRefs = computed(
  () =>
    new Set(
      [...selectedIds.value].flatMap((id) => {
        const ref = elementsById.value.get(id)?.selfRef
        return ref ? [ref] : []
      }),
    ),
)
const barVisible = computed(
  () => !store.loading && (multiIds.value.length > 0 || Boolean(store.selectedElement)),
)
function hasBoxOn(page: Page | null, ref: string | undefined): boolean {
  if (!page || !ref) return false
  return page.elements.some((item) => item.self_ref === ref && toPixelRect(item.bbox, 1))
}
const anchorRef = computed(() => {
  const ids = multiIds.value.length
    ? sortByOrder(multiIds.value)
    : store.selectedElementId
      ? [store.selectedElementId]
      : []
  const refs = ids.flatMap((id) => elementsById.value.get(id)?.selfRef ?? [])
  return refs.find((ref) => hasBoxOn(shownPage.value, ref)) ?? null
})
const anchorOnPage = computed(() => tab.value === 'page' && anchorRef.value !== null)

// Reading order of the elements that have a box on a page.
const orderedVisibleIds = computed(() => {
  const refsOnPages = new Set(
    store.pages.flatMap((page) => page.elements.map((item) => item.self_ref)),
  )
  return (store.effective?.readingOrder ?? []).filter((id) => {
    const ref = elementsById.value.get(id)?.selfRef
    return Boolean(ref && refsOnPages.has(ref))
  })
})
const orderById = computed(
  () => new Map(orderedVisibleIds.value.map((id, index) => [id, index + 1])),
)
const orderByRef = computed(
  () =>
    new Map(
      orderedVisibleIds.value.map((id, index) => [elementsById.value.get(id)!.selfRef, index + 1]),
    ),
)
const nextId = computed(() => {
  if (multiIds.value.length || !store.selectedElementId) return null
  const index = orderedVisibleIds.value.indexOf(store.selectedElementId)
  return index >= 0 ? (orderedVisibleIds.value[index + 1] ?? null) : null
})
const nextRef = computed(() =>
  nextId.value ? (elementsById.value.get(nextId.value)?.selfRef ?? null) : null,
)
const selectedOrder = computed(() =>
  store.selectedElementId ? orderById.value.get(store.selectedElementId) : undefined,
)
function sortByOrder(ids: readonly string[]): string[] {
  const order = store.effective?.readingOrder ?? []
  return [...ids].sort((a, b) => order.indexOf(a) - order.indexOf(b))
}

// Edit marks: a dot on changed elements, a veil over the boxes the draft removes.
const changedIds = computed(() => collectChangedIds(store.pendingCommands, store.history))
const savedPages = computed(() => parseAnalysisPages(store.saved?.result ?? null))
const veils = computed(() => {
  const removals = collectPendingRemovals(store.pendingCommands, store.saved?.model.elements ?? [])
  if (!removals.size || store.loading) return []
  const savedById = new Map((store.saved?.model.elements ?? []).map((item) => [item.id, item]))
  const kindByRef = new Map(
    [...removals].flatMap(([id, kind]) => {
      const ref = savedById.get(id)?.selfRef
      return ref ? [[ref, kind] as const] : []
    }),
  )
  const page = savedPages.value.find((item) => item.page_number === currentPage.value)
  return (page?.elements ?? []).flatMap((item) => {
    const kind = item.self_ref ? kindByRef.get(item.self_ref) : undefined
    return kind ? [{ bbox: item.bbox, label: t(`analysisEditor.removed.${kind}`) }] : []
  })
})

const layers = computed(() => countByType(store.elements))
const blockedIds = computed(() => {
  const blocked = new Set<string>()
  const visit = (id: string): void => {
    blocked.add(id)
    elementsById.value.get(id)?.children.forEach(visit)
  }
  if (movingId.value) visit(movingId.value)
  return blocked
})
const movingLabel = computed(() => {
  const element = movingId.value ? elementsById.value.get(movingId.value) : undefined
  return element ? excerpt(element.text, 40) || element.type : null
})

function isMovable(id: string): boolean {
  return elementsById.value.get(id)?.supportedOperations.includes('moveElement') ?? false
}
function labelOf(id: string): string | null {
  return elementsById.value.get(id)?.text ?? null
}

/** Show the page of an element picked elsewhere than on the current page. */
function focusPage(id: string): void {
  const element = elementsById.value.get(id)
  if (!element?.provenance.length) return
  if (element.provenance.some((source) => source.page === currentPage.value)) return
  currentPage.value = element.provenance[0].page
}

/**
 * Plain click: select one element. Additive click (Shift, Cmd/Ctrl, or the
 * tree's select mode): add it to the selection or take it out.
 */
function pick(id: string, additive: boolean): void {
  if (movingId.value) return
  if (!additive) {
    store.mergeSelection = []
    store.selectedElementId = id
    return
  }
  const current = multiIds.value.length
    ? [...multiIds.value]
    : store.selectedElementId
      ? [store.selectedElementId]
      : []
  const next = current.includes(id) ? current.filter((item) => item !== id) : [...current, id]
  if (next.length >= 2) {
    store.mergeSelection = next
    store.selectedElementId = id
  } else {
    store.mergeSelection = []
    store.selectedElementId = next[0] ?? null
  }
}
function pickFromTree(id: string, additive: boolean): void {
  if (movingId.value) return
  pick(id, additive)
  if (tab.value === 'page') focusPage(id)
}
function clearSelection(): void {
  store.mergeSelection = []
  store.selectedElementId = null
}
function goToPage(index: number): void {
  const page = pageNumbers.value[index]
  if (page !== undefined) currentPage.value = page
}
function startMove(): void {
  movingId.value = store.selectedElementId
  panel.value = 'structure'
}
function drop(targetId: string, placement: 'before' | 'after' | 'inside'): void {
  if (movingId.value && movingId.value !== targetId) {
    store.moveElement(movingId.value, targetId, placement)
  }
  movingId.value = null
}
function closePanel(): void {
  panel.value = null
  movingId.value = null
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
    if (movingId.value) movingId.value = null
    else if (selectedIds.value.size) clearSelection()
    else if (panel.value) panel.value = null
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

// Once loaded, the page starts clean, and a long tree starts folded.
watch(
  () => store.loading,
  (loading, wasLoading) => {
    if (loading || !wasLoading) return
    clearSelection()
    if (store.elements.length > 1000) {
      collapsed.value = new Set(
        store.elements.filter((element) => element.children.length).map((element) => element.id),
      )
    }
    if (!pageNumbers.value.includes(currentPage.value) && pageNumbers.value.length) {
      currentPage.value = pageNumbers.value[0]
    }
  },
)
watch(currentPage, () => {
  if (stage.value) stage.value.scrollTop = 0
})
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
  background: var(--bg-elevated);
}
/* The drawers sit beside the page, so they never hide part of it. */
.editor-canvas {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1;
}
.stage-area {
  position: relative;
  min-width: 0;
  flex: 1;
}
.editor-stage {
  position: absolute;
  inset: 0;
  overflow: auto;
}
/* The top padding keeps the page clear of the structure chip. */
.page-stage {
  min-width: fit-content;
  box-sizing: border-box;
  padding: 56px 24px 96px;
}
.markdown-stage {
  box-sizing: border-box;
  padding: 56px 24px 96px;
}
.markdown-preview {
  max-width: 760px;
  box-sizing: border-box;
  margin: 0 auto;
  padding: 20px 24px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  color: var(--text);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font:
    12.5px/1.65 'IBM Plex Mono',
    monospace;
}
.docked-bar {
  position: absolute;
  top: 12px;
  left: 50%;
  z-index: 7;
  transform: translateX(-50%);
}
.structure-chip {
  position: absolute;
  top: 12px;
  left: 12px;
  z-index: 4;
  display: inline-flex;
  height: 32px;
  box-sizing: border-box;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.1);
  color: var(--text);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
}
.structure-chip:hover {
  border-color: var(--accent);
}
.chip-count {
  color: var(--text-secondary);
  font:
    11px 'IBM Plex Mono',
    monospace;
}
.view-pill {
  position: absolute;
  bottom: 16px;
  left: 50%;
  z-index: 4;
  display: flex;
  max-width: calc(100% - 24px);
  box-sizing: border-box;
  align-items: center;
  gap: 4px;
  padding: 4px;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg-surface);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.12);
  transform: translateX(-50%);
  white-space: nowrap;
}
.segmented {
  display: flex;
  gap: 2px;
  padding: 2px;
  border-radius: 7px;
  background: var(--bg-elevated);
}
.segmented button {
  height: 26px;
  padding: 0 10px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
}
.segmented button[aria-pressed='true'] {
  background: var(--bg-surface);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
  color: var(--text);
}
.pill-sep {
  width: 1px;
  height: 18px;
  margin: 0 4px;
  background: var(--border);
}
.pill-icon {
  display: inline-flex;
  width: 28px;
  height: 28px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.pill-icon:hover:not(:disabled) {
  background: var(--bg-elevated);
  color: var(--text);
}
.pill-icon:disabled {
  opacity: 0.4;
  cursor: default;
}
.pill-value {
  min-width: 40px;
  color: var(--text-secondary);
  font:
    11px 'IBM Plex Mono',
    monospace;
  text-align: center;
}
.pill-toggle {
  height: 28px;
  padding: 0 8px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font:
    11px 'IBM Plex Mono',
    monospace;
}
.pill-toggle:hover {
  background: var(--bg-elevated);
}
.pill-toggle[aria-pressed='true'] {
  background: var(--accent-muted);
  color: var(--text);
}
.view-pill button:focus-visible,
.structure-chip:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.loading-pill {
  position: absolute;
  right: 16px;
  bottom: 16px;
  z-index: 4;
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 13px;
}
.editor-state {
  margin: 0;
  padding: 48px 24px;
  color: var(--text-secondary);
  font-size: 13px;
  text-align: center;
}
.editor-state--error {
  color: var(--error);
}
</style>
