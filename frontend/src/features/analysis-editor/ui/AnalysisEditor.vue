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
          <div ref="stage" class="editor-stage" data-editor-stage @scroll.passive="onStageScroll">
            <div
              v-show="tab === 'page'"
              class="page-stage"
              :style="{ paddingTop: `${STAGE_PAD_TOP}px`, gap: `${PAGE_GAP}px` }"
            >
              <EditorPageView
                v-for="(page, index) in pages"
                :key="page.page_number"
                :document-id="documentId"
                :pdf-document="pdfDocument"
                :pdf-failed="pdfFailed"
                :page="page"
                :box="slots[index]"
                :live="isLive(index)"
                :element-by-ref="store.loading ? emptyRefs : elementByRef"
                :selected-refs="selectedRefs"
                :anchor-ref="anchor && anchor.index === index ? anchor.ref : null"
                :changed-ids="changedIds"
                :veils="veilsByPage.get(page.page_number) ?? noVeils"
                :order-by-ref="orderByRef"
                :next-ref="nextRef"
                :show-boxes="showBoxes"
                :show-order="showOrder"
                :interactive="!store.loading"
                :describe="describe"
                :type-label="typeLabel"
                @pick="pick"
                @raster-error="onRasterError"
              >
                <template #default="{ anchor: anchorRect, width }">
                  <BlockBar
                    v-if="barVisible && anchorRect"
                    :key="anchor?.ref"
                    :placement="placeBlockBar(anchorRect, width)"
                    :order-number="selectedOrder"
                    @move="startMove"
                    @clear="clearSelection"
                  />
                </template>
              </EditorPageView>
              <p v-if="!pages.length && !store.loading" class="editor-state">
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

          <Transition name="dock">
            <div v-if="barVisible && !anchorOnPage" class="docked-bar">
              <BlockBar
                :placement="null"
                :order-number="selectedOrder"
                @move="startMove"
                @clear="clearSelection"
              />
            </div>
          </Transition>

          <Transition name="chip">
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
          </Transition>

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
                @click="stepPage(-1)"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
              </button>
              <span class="pill-value" data-e2e="analysis-editor-page-number">{{
                t('analysisEditor.pageCount', { n: pageIndex + 1, total: pageNumbers.length })
              }}</span>
              <button
                type="button"
                class="pill-icon"
                data-e2e="page-next"
                :disabled="pageIndex >= pageNumbers.length - 1"
                :aria-label="t('workspace.pageNext')"
                @click="stepPage(1)"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
              </button>
              <span class="pill-sep" aria-hidden="true" />
              <button
                type="button"
                class="pill-icon"
                :disabled="zoom === stepZoom(zoom, -1)"
                :aria-label="t('analysisEditor.zoomOut')"
                @click="setZoom(stepZoom(zoom, -1))"
              >
                <svg v-bind="icon" aria-hidden="true"><path d="M5 12h14" /></svg>
              </button>
              <span class="pill-value">{{ zoom }}%</span>
              <button
                type="button"
                class="pill-icon"
                :disabled="zoom === stepZoom(zoom, 1)"
                :aria-label="t('analysisEditor.zoomIn')"
                @click="setZoom(stepZoom(zoom, 1))"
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

        <Transition name="drawer-left">
          <StructureDrawer
            v-if="panel === 'structure'"
            v-model:select-mode="selectMode"
            v-model:collapsed="collapsed"
            :tree="store.tree"
            :element-count="store.elements.length"
            :selected-ids="selectedIds"
            :reveal-id="store.selectedElementId"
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
        </Transition>
        <Transition name="drawer-right">
          <HistoryDrawer
            v-if="panel === 'history'"
            :history="store.history"
            :can-change="store.canChangeSavedHistory"
            :label-of="labelOf"
            @set-active="(sequence, active) => store.setSavedCommandActive(sequence, active)"
            @close="panel = null"
          />
        </Transition>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * The analysis editor: the PDF pages scroll in one column, the selected block
 * gets a bar of actions, and the structure tree and the history open as
 * drawers. The header actions (status, undo, save) live in
 * `AnalysisEditorToolbar`.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, toRef, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { parseAnalysisPages } from '../../../shared/analysisPages'
import { usePdfDocument } from '../../document'
import {
  DEFAULT_ZOOM,
  PAGE_GAP,
  STAGE_PAD_TOP,
  collectChangedIds,
  collectPendingRemovals,
  computeRevealScroll,
  countByType,
  findPageIndexAt,
  findPagesBetween,
  layoutPages,
  placeBlockBar,
  stepZoom,
  toPixelRect,
} from '../editorView'
import { useAnalysisEditorStore } from '../store'
import type { EditorElement, EditorTreeNode } from '../types'
import BlockBar from './BlockBar.vue'
import EditorBanners from './EditorBanners.vue'
import EditorPageView from './EditorPageView.vue'
import HistoryDrawer from './HistoryDrawer.vue'
import StructureDrawer from './StructureDrawer.vue'
import { useElementLabels } from './elementLabels'
import { provideHoverLink } from './hoverLink'

const props = defineProps<{ documentId: string; analysisId?: string; previewPages?: Page[] }>()
/** The open drawer, shared with the header toolbar's History button. */
const panel = defineModel<'structure' | 'history' | null>('panel', { default: null })

const store = useAnalysisEditorStore()
const { t } = useI18n()
const { describe, excerpt, typeLabel } = useElementLabels()
const { document: pdfDocument, failed: pdfFailed } = usePdfDocument(toRef(props, 'documentId'))
provideHoverLink()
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
const showBoxes = ref(false)
const showOrder = ref(false)
const selectMode = ref(false)
const collapsed = ref(new Set<string>())
const movingId = ref<string | null>(null)
const emptyRefs = new Map<string, EditorElement>()
const noVeils: readonly { bbox: [number, number, number, number]; label: string }[] = []

const elementsById = computed(() => new Map(store.elements.map((element) => [element.id, element])))
const elementByRef = computed(
  () => new Map(store.elements.map((element) => [element.selfRef, element])),
)

// Pages: the analysis frame while the editor loads, then the draft's own pages.
const pages = computed<readonly Page[]>(() =>
  store.loading ? (props.previewPages ?? []) : store.pages,
)
const pageNumbers = computed(() => pages.value.map((page) => page.page_number))

// The pages scroll in one column. Where each one sits is computed from its
// size, so the page under the view and the scroll target of a block never
// depend on what is drawn yet.
const slots = computed(() => layoutPages(pages.value, zoom.value))
const scrollTop = ref(0)
const viewHeight = ref(0)
const atEnd = ref(false)
const pageIndex = computed(() => {
  if (!slots.value.length) return -1
  if (atEnd.value) return slots.value.length - 1
  return findPageIndexAt(slots.value, scrollTop.value + viewHeight.value / 2)
})
/** Pages in the view, and one view height around it: only these draw their raster and boxes. */
const liveRange = computed(() => {
  const margin = Math.max(viewHeight.value, 600)
  return (
    findPagesBetween(
      slots.value,
      scrollTop.value - margin,
      scrollTop.value + viewHeight.value + margin,
    ) ?? { first: 0, last: 0 }
  )
})
function isLive(index: number): boolean {
  return index >= liveRange.value.first && index <= liveRange.value.last
}
/** Every box of an element on the pages, by Docling `self_ref`. */
const boxesByRef = computed(() => {
  const boxes = new Map<string, { index: number; bbox: [number, number, number, number] }[]>()
  pages.value.forEach((page, index) => {
    for (const item of page.elements) {
      if (!item.self_ref || !toPixelRect(item.bbox, 1)) continue
      const list = boxes.get(item.self_ref)
      if (list) list.push({ index, bbox: item.bbox })
      else boxes.set(item.self_ref, [{ index, bbox: item.bbox }])
    }
  })
  return boxes
})

/** The PDF cannot render a page: every page falls back to the server-rendered PNG. */
function onRasterError(source: 'pdf' | 'image'): void {
  if (source === 'pdf') pdfFailed.value = true
}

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
/**
 * The selected block the bar attaches to, and its page: a block of the page in
 * view when the selection has one, else the first block in reading order.
 */
const anchor = computed(() => {
  const ids = multiIds.value.length
    ? sortByOrder(multiIds.value)
    : store.selectedElementId
      ? [store.selectedElementId]
      : []
  const refs = ids.flatMap((id) => elementsById.value.get(id)?.selfRef ?? [])
  const inView = refs.find((ref) =>
    boxesByRef.value.get(ref)?.some((box) => box.index === pageIndex.value),
  )
  if (inView) return { ref: inView, index: pageIndex.value }
  for (const ref of refs) {
    const box = boxesByRef.value.get(ref)?.[0]
    if (box) return { ref, index: box.index }
  }
  return null
})
/** The bar sits on its block while that page is drawn; otherwise the editor docks it. */
const anchorOnPage = computed(
  () => tab.value === 'page' && anchor.value !== null && isLive(anchor.value.index),
)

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
const veilsByPage = computed(() => {
  const byPage = new Map<number, { bbox: [number, number, number, number]; label: string }[]>()
  const removals = collectPendingRemovals(store.pendingCommands, store.saved?.model.elements ?? [])
  if (!removals.size || store.loading) return byPage
  const savedById = new Map((store.saved?.model.elements ?? []).map((item) => [item.id, item]))
  const kindByRef = new Map(
    [...removals].flatMap(([id, kind]) => {
      const ref = savedById.get(id)?.selfRef
      return ref ? [[ref, kind] as const] : []
    }),
  )
  for (const page of savedPages.value) {
    const veils = page.elements.flatMap((item) => {
      const kind = item.self_ref ? kindByRef.get(item.self_ref) : undefined
      return kind ? [{ bbox: item.bbox, label: t(`analysisEditor.removed.${kind}`) }] : []
    })
    if (veils.length) byPage.set(page.page_number, veils)
  }
  return byPage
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

function prefersReducedMotion(): boolean {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
}

/** Read the scroll position and the height of the view from the stage. */
function syncViewport(): void {
  const el = stage.value
  if (!el || tab.value !== 'page') return
  scrollTop.value = el.scrollTop
  viewHeight.value = el.clientHeight
  atEnd.value = el.scrollTop > 0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 1
}
let scrollFrame = 0
function onStageScroll(): void {
  if (scrollFrame) return
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    syncViewport()
  })
}

/** Glide to a nearby offset; jump to a far one, so the pages in between are not drawn for nothing. */
function scrollStageTo(top: number): void {
  const el = stage.value
  if (!el) return
  const far = Math.abs(top - el.scrollTop) > 3 * Math.max(el.clientHeight, 1)
  if (typeof el.scrollTo === 'function') {
    el.scrollTo({ top, behavior: far || prefersReducedMotion() ? 'auto' : 'smooth' })
  } else {
    el.scrollTop = top
  }
}

/** Bring the block of an element picked in the tree into view, on whichever page it is. */
function revealElement(id: string): void {
  const el = stage.value
  const ref = elementsById.value.get(id)?.selfRef
  const box = ref ? boxesByRef.value.get(ref)?.[0] : undefined
  const slot = box ? slots.value[box.index] : undefined
  const rect = box && slot ? toPixelRect(box.bbox, slot.scale) : null
  if (!el || !slot || !rect) return
  const top = slot.top + rect.y
  const target = computeRevealScroll({ top, bottom: top + rect.h }, el.scrollTop, el.clientHeight)
  if (target !== null) scrollStageTo(target)
}

/** Zoom around the middle of the view: the same part of the page stays under the eye. */
async function setZoom(next: number): Promise<void> {
  if (next === zoom.value) return
  const el = stage.value
  const centre = (el?.scrollTop ?? 0) + viewHeight.value / 2
  const index = findPageIndexAt(slots.value, centre)
  const before = slots.value[index]
  const ratio = before ? (centre - before.top) / before.height : 0
  zoom.value = next
  await nextTick()
  const after = slots.value[index]
  if (el && after) {
    el.scrollTop = Math.max(0, after.top + ratio * after.height - viewHeight.value / 2)
  }
  syncViewport()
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
  if (tab.value === 'page') revealElement(id)
}
function clearSelection(): void {
  store.mergeSelection = []
  store.selectedElementId = null
}
/**
 * Previous or next page. While a glide is under way the step counts from the
 * page it is heading to, so two quick clicks turn two pages.
 */
let pageTarget: number | null = null
let pageTargetTimer: ReturnType<typeof setTimeout> | undefined
function stepPage(delta: 1 | -1): void {
  syncViewport()
  const from = pageTarget ?? pageIndex.value
  const index = Math.min(Math.max(from + delta, 0), slots.value.length - 1)
  const slot = slots.value[index]
  if (!slot) return
  pageTarget = index
  clearTimeout(pageTargetTimer)
  pageTargetTimer = setTimeout(() => (pageTarget = null), 800)
  scrollStageTo(slot.top - STAGE_PAD_TOP)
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

let stageObserver: ResizeObserver | null = null
onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('beforeunload', onBeforeUnload)
  if (stage.value && typeof ResizeObserver !== 'undefined') {
    stageObserver = new ResizeObserver(syncViewport)
    stageObserver.observe(stage.value)
  }
  syncViewport()
  store.load(props.documentId, props.analysisId)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('beforeunload', onBeforeUnload)
  stageObserver?.disconnect()
  if (scrollFrame) cancelAnimationFrame(scrollFrame)
  clearTimeout(pageTargetTimer)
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
    void nextTick(syncViewport)
  },
)

// The page and the Markdown share the stage: each keeps its own scroll position.
let pageScroll = 0
watch(tab, async (next) => {
  if (next === 'markdown') pageScroll = scrollTop.value
  await nextTick()
  if (!stage.value) return
  stage.value.scrollTop = next === 'page' ? pageScroll : 0
  syncViewport()
})

// The tree follows the selection: the sections above the selected row open.
const treeParents = computed(() => {
  const parents = new Map<string, string>()
  const visit = (node: EditorTreeNode): void => {
    for (const child of node.children) {
      parents.set(child.elementId, node.elementId)
      visit(child)
    }
  }
  store.tree.forEach(visit)
  return parents
})
watch(
  () => store.selectedElementId,
  (id) => {
    if (!id) return
    const next = new Set(collapsed.value)
    for (let parent = treeParents.value.get(id); parent; parent = treeParents.value.get(parent)) {
      next.delete(parent)
    }
    if (next.size !== collapsed.value.size) collapsed.value = next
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
/* The pages, one under the other. The top padding (set with the gap from
 * `editorView`) keeps the first page clear of the structure chip. */
.page-stage {
  display: flex;
  min-width: fit-content;
  box-sizing: border-box;
  flex-direction: column;
  align-items: center;
  padding: 0 24px 96px;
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
/* The drawers slide in from their edge and the page glides aside with them. */
.drawer-left-enter-active,
.drawer-left-leave-active,
.drawer-right-enter-active,
.drawer-right-leave-active {
  transition: margin 220ms cubic-bezier(0.2, 0, 0, 1);
}
.drawer-left-enter-from,
.drawer-left-leave-to {
  margin-left: -320px;
}
.drawer-right-enter-from,
.drawer-right-leave-to {
  margin-right: -340px;
}
/* The chip comes back once the drawer has left. */
.chip-enter-active {
  transition: opacity 160ms ease 140ms;
}
.chip-enter-from {
  opacity: 0;
}
.dock-enter-active,
.dock-leave-active {
  transition:
    opacity 140ms ease,
    transform 140ms ease;
}
.dock-enter-from,
.dock-leave-to {
  opacity: 0;
  transform: translate(-50%, -6px);
}
@media (prefers-reduced-motion: reduce) {
  .drawer-left-enter-active,
  .drawer-left-leave-active,
  .drawer-right-enter-active,
  .drawer-right-leave-active,
  .chip-enter-active,
  .dock-enter-active,
  .dock-leave-active {
    transition: none;
  }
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
  transition:
    background-color var(--transition),
    color var(--transition);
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
