<template>
  <div ref="root" class="scene ui-canvas" :class="`scene--${view}`" :data-view="view">
    <OverviewGrid
      v-if="view === 'overview'"
      ref="overview"
      :pages="pages"
      :elements="elements"
      :current-page="currentPage"
      :reviews="reviews"
      @open-page="openPage"
      @open-element="pickFromOverview"
      @toggle-review="(pageNumber: number) => emit('toggle-review', pageNumber)"
    />

    <div
      v-else-if="view === 'page'"
      ref="pageScroller"
      class="page-scroller"
      @scroll.passive="onPageScroll"
    >
      <div class="page-column" :style="{ paddingTop: `${STAGE_PAD_TOP}px`, gap: `${PAGE_GAP}px` }">
        <ScenePage
          v-for="(page, index) in pages"
          :key="page.page_number"
          :page="page"
          :box="slots[index]"
          :live="isLive(index)"
          mode="page"
        />
        <p v-if="!pages.length && !loading" class="scene-empty">
          {{ t('analysisEditor.noPages') }}
        </p>
      </div>
    </div>

    <TwinView
      v-else-if="twinPage"
      ref="twin"
      v-model:show-markdown="showMarkdown"
      :page="twinPage"
      :box="twinSize.page"
      :text-width="twinSize.textWidth"
      :row-ids="rowsByPage.get(twinPage.page_number) ?? []"
      :markdown="markdown"
    />
    <p v-else-if="!loading" class="scene-empty">{{ t('analysisEditor.noPages') }}</p>

    <ReadingLegend
      v-if="legendOpen && readingLine"
      class="scene-legend"
      :class="{ 'scene-legend--raised': showBar }"
      @close="legendOpen = false"
    />
    <Transition name="scene-bar">
      <div v-if="showBar" class="scene-bar">
        <slot name="bar" v-bind="barProps()" />
      </div>
    </Transition>

    <SceneDock
      v-model:view="view"
      v-model:reading-line="readingLine"
      v-model:show-blocks="showBlocks"
      v-model:structure-open="structureOpen"
      v-model:legend-open="legendOpen"
      :has-structure="hasStructure"
      :page-index="currentPage"
      :page-count="pages.length"
      :zoom="zoom"
      :review-mark="currentReview?.mark ?? null"
      :review-unsaved="currentReview?.unsaved ?? false"
      :review-busy="currentReview?.busy ?? false"
      @step="stepPage"
      @zoom="setZoom"
      @toggle-review="currentReview && emit('toggle-review', currentReview.pageNumber)"
    />
    <div v-if="loading" class="scene-loading" role="status">
      {{ t('analysisEditor.loading') }}
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The analysis scene: one document seen three ways (Overview, Page, Side by
 * side), with the reading line, the selection and a dock to switch.
 *
 * The scene knows nothing of the editor: it is driven by props and tells what
 * the user asks for through its events. It owns what is about looking: the
 * page in view, the zoom, the scroll, the reading-line and show-blocks
 * switches and the hovered element. The view is its own too, unless whoever
 * mounts it binds `v-model:view` to follow it (the workspace does, to know
 * when Side by side is on). The structure drawer is not the scene's: it only shows
 * the button that opens it (`hasStructure`, `v-model:structure-open`).
 *
 * The bar of the selected block is a slot, filled by whoever mounts the scene
 * (the edit bar in the editor, an info bar in the read view). It never sits
 * on the page, where it would hide what is around the block and stay there:
 * it docks at the bottom of the stage, just above the dock.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, toRef, watch } from 'vue'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { STORAGE_KEYS } from '../../../shared/storage/keys'
import { usePdfDocument } from '../../document'
import {
  DEFAULT_ZOOM,
  PAGE_GAP,
  STAGE_PAD_TOP,
  computeRevealScroll,
  findPageIndexAt,
  findPagesBetween,
  layoutPages,
  toPixelRect,
} from '../editorView'
import { useElementLabels } from './elementLabels'
import OverviewGrid from './OverviewGrid.vue'
import ReadingLegend from './ReadingLegend.vue'
import SceneDock from './SceneDock.vue'
import ScenePage from './ScenePage.vue'
import TwinView from './TwinView.vue'
import { provideSceneContext } from './sceneContext'
import { groupRowsByPage, indexBoxes, orderWithBoxes, type SceneBox } from './sceneModel'
import { sizeTwin } from './twinGeometry'
import {
  reviewMarkOf,
  type SceneBarProps,
  type SceneConfidence,
  type SceneElement,
  type ScenePageReviews,
  type SceneQuote,
  type SceneVeil,
  type SceneView,
} from './types'

const props = withDefaults(
  defineProps<{
    documentId: string
    pages: readonly Page[]
    /** The elements in reading order. */
    elements: readonly SceneElement[]
    selectedIds?: readonly string[]
    /** Elements an edit changed: they carry an amber dot. */
    changedIds?: ReadonlySet<string>
    veils?: readonly SceneVeil[]
    /** Elements to point out without selecting them, e.g. those read to answer a question. */
    highlightIds?: ReadonlySet<string>
    /** Words quoted from the document, passed over with a highlighter on the pages. */
    quotes?: readonly SceneQuote[]
    /** The quote last pointed at; the tick moves each time, even for the same one. */
    quoteFocus?: { n: number; tick: number } | null
    /** The document as Markdown, for Side by side; null while unknown. */
    markdown?: string | null
    /** The verified state of the pages (#459); null when there is none to show. */
    reviews?: ScenePageReviews | null
    /** Docling's confidence scores to draw; null when the analysis has none. */
    confidence?: SceneConfidence | null
    /** No text fields, no additive selection. */
    readonly?: boolean
    loading?: boolean
    /** A structure drawer can open beside the scene: the dock shows its button. */
    hasStructure?: boolean
  }>(),
  {
    selectedIds: () => [],
    changedIds: () => new Set<string>(),
    veils: () => [],
    highlightIds: () => new Set<string>(),
    quotes: () => [],
    quoteFocus: null,
    markdown: null,
    reviews: null,
    confidence: null,
    readonly: false,
    loading: false,
    hasStructure: false,
  },
)
/** The view; local to the scene unless bound. */
const view = defineModel<SceneView>('view', { default: 'page' })
const structureOpen = defineModel<boolean>('structureOpen', { default: false })

const emit = defineEmits<{
  /** A block, a station or a row was clicked; `additive` with Shift, Ctrl or Cmd (edit mode). */
  pick: [id: string, additive: boolean]
  clear: []
  /** New text typed for an element in Side by side. */
  'edit-text': [id: string, text: string]
  /** A row was dragged in Side by side: read `id` just before or after `targetId`. */
  move: [id: string, targetId: string, placement: 'before' | 'after']
  /** "View table" on a table row of Side by side (read mode). */
  'view-table': [id: string]
  /** Verify, or unverify, a page: from its thumbnail, or from the dock for the page in view. */
  'toggle-review': [pageNumber: number]
  /** The page in view changed: its number. */
  'page-change': [pageNumber: number]
}>()

defineSlots<{ bar?: (props: SceneBarProps) => unknown }>()

const { t } = useI18n()
const { describe } = useElementLabels()
const { document: pdfDocument, failed: pdfFailed } = usePdfDocument(toRef(props, 'documentId'))

const root = ref<HTMLElement | null>(null)
const pageScroller = ref<HTMLElement | null>(null)
const twin = ref<InstanceType<typeof TwinView> | null>(null)
const overview = ref<InstanceType<typeof OverviewGrid> | null>(null)

const zoom = ref<number>(DEFAULT_ZOOM)
/** Index of the page in view: followed from the scroll in Page, stepped in Side by side. */
const currentPage = ref(0)
// What sits beside the scene may follow the page in view (the confidence panel).
watch(
  () => props.pages[currentPage.value]?.page_number,
  (pageNumber) => {
    if (pageNumber !== undefined) emit('page-change', pageNumber)
  },
  { immediate: true },
)
/** The verified mark of the page in view, for the dock. */
const currentReview = computed(() => {
  const page = props.pages[currentPage.value]
  if (!props.reviews || !page) return null
  const pageNumber = page.page_number
  return {
    pageNumber,
    mark: reviewMarkOf(props.reviews, pageNumber),
    unsaved: props.reviews.unsaved.has(pageNumber),
    busy: props.reviews.busy.has(pageNumber),
  }
})
const showMarkdown = ref(false)
const hoveredId = ref<string | null>(null)
const readingLine = ref(readSwitch(STORAGE_KEYS.readingLine, true))
const showBlocks = ref(readSwitch(STORAGE_KEYS.showBlocks, false))
/** The key to the reading line, opened from the dock. */
const legendOpen = ref(false)
/** Bumped to run the glint along the reading line once more. */
const glintKey = ref(0)

// ------------------------------------------------------------------ model

const boxesByRef = computed(() => indexBoxes(props.pages))
const elementById = computed(() => new Map(props.elements.map((element) => [element.id, element])))
const elementByRef = computed(
  () => new Map(props.elements.map((element) => [element.selfRef, element])),
)
const ordered = computed(() => orderWithBoxes(props.elements, boxesByRef.value))
const ranks = computed(() => new Map(ordered.value.map((id, index) => [id, index + 1])))
const rowsByPage = computed(() => groupRowsByPage(props.elements, boxesByRef.value, props.pages))
const selected = computed(() => new Set(props.selectedIds))
const veilsByPage = computed(() => {
  const byPage = new Map<number, SceneVeil[]>()
  for (const veil of props.veils) {
    const list = byPage.get(veil.pageNumber)
    if (list) list.push(veil)
    else byPage.set(veil.pageNumber, [veil])
  }
  return byPage
})

function boxesOf(id: string): readonly SceneBox[] {
  const ref = elementById.value.get(id)?.selfRef
  return (ref && boxesByRef.value.get(ref)) || []
}
/** The page an element is read on: its first box, or the page its row is listed on. */
function pageIndexOf(id: string): number | null {
  const box = boxesOf(id)[0]
  if (box) return box.pageIndex
  const index = props.pages.findIndex((page) =>
    rowsByPage.value.get(page.page_number)?.includes(id),
  )
  return index >= 0 ? index : null
}

/** The element whose place in the order is being read, and its two neighbours on the line. */
const readingFocus = computed(() => {
  if (!readingLine.value || view.value === 'overview') return null
  const id = hoveredId.value ?? (props.selectedIds.length === 1 ? props.selectedIds[0] : null)
  const index = id ? ordered.value.indexOf(id) : -1
  if (!id || index < 0) return null
  return {
    id,
    before: ordered.value[index - 1] ?? null,
    after: ordered.value[index + 1] ?? null,
  }
})

/** The last tick of each quote pointed at: only its strokes are drawn again. */
const quoteTicks = ref(new Map<number, number>())
watch(
  () => props.quoteFocus,
  (focus) => {
    if (focus) quoteTicks.value = new Map(quoteTicks.value).set(focus.n, focus.tick)
  },
)

provideSceneContext({
  documentId: toRef(props, 'documentId'),
  pdfDocument,
  pdfFailed,
  elementById,
  elementByRef,
  boxesByRef,
  ranks,
  rankCount: computed(() => ordered.value.length),
  selected,
  changed: computed(() => props.changedIds),
  highlighted: computed(() => props.highlightIds),
  veilsByPage,
  quotes: computed(() => props.quotes),
  quoteTick: (n) => quoteTicks.value.get(n) ?? 0,
  hoveredId,
  readingLine,
  readingFocus,
  confidence: computed(() => props.confidence),
  showBlocks,
  interactive: computed(() => !props.loading),
  readonly: computed(() => props.readonly),
  glintKey,
  describe,
  pick(id, additive, from) {
    hoveredId.value = null
    if (from === 'overview') {
      emit('pick', id, false)
      void openElement(id)
      return
    }
    emit('pick', id, additive && !props.readonly)
  },
  hover(id) {
    hoveredId.value = id
  },
  editText(id, text) {
    emit('edit-text', id, text)
  },
  move(id, targetId, placement) {
    emit('move', id, targetId, placement)
  },
  viewTable(id) {
    emit('view-table', id)
  },
  rasterError(source) {
    if (source === 'pdf') pdfFailed.value = true
  },
})

// ------------------------------------------------------------ reading line

/** A switch of the dock, as it was left: 'on' or 'off' in the storage, else its default. */
function readSwitch(key: string, fallback: boolean): boolean {
  try {
    const stored = localStorage.getItem(key)
    return stored === null ? fallback : stored === 'on'
  } catch {
    return fallback
  }
}
function keepSwitch(key: string, on: boolean): void {
  try {
    localStorage.setItem(key, on ? 'on' : 'off')
  } catch {
    // Storage can be unavailable (private mode): the switch still works for this visit.
  }
}
watch(readingLine, (on) => {
  keepSwitch(STORAGE_KEYS.readingLine, on)
  if (on) glintKey.value += 1
})
watch(showBlocks, (on) => keepSwitch(STORAGE_KEYS.showBlocks, on))
// The glint runs again when the view, the page of Side by side or the order
// changes; not when a text changes, which rebuilds the elements but keeps the order.
watch(
  [view, () => (view.value === 'twin' ? currentPage.value : -1), () => ordered.value.join('|')],
  () => {
    glintKey.value += 1
  },
)

// --------------------------------------------------------------- page view

// The pages scroll in one column. Where each one sits is computed from its
// size, so the page under the view and the scroll target of a block never
// depend on what is drawn yet.
const slots = computed(() => layoutPages(props.pages, zoom.value))
const scrollTop = ref(0)
const viewHeight = ref(0)
const stageWidth = ref(0)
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

function prefersReducedMotion(): boolean {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
}

/** Read the scroll position of the column, and the page in view from it. */
function syncViewport(): void {
  const el = pageScroller.value
  if (root.value) {
    viewHeight.value = root.value.clientHeight
    stageWidth.value = root.value.clientWidth
  }
  if (!el || view.value !== 'page' || !slots.value.length) return
  scrollTop.value = el.scrollTop
  // A column not laid out yet has no height: where it is scrolled says
  // nothing of the page in view, which stays the one that was asked for.
  if (!el.clientHeight) return
  const atEnd = el.scrollTop > 0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 1
  currentPage.value = atEnd
    ? slots.value.length - 1
    : findPageIndexAt(slots.value, el.scrollTop + viewHeight.value / 2)
}
let scrollFrame = 0
function onPageScroll(): void {
  if (scrollFrame) return
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    syncViewport()
  })
}

/** Glide to a nearby offset; jump to a far one, so the pages in between are not drawn for nothing. */
function scrollColumnTo(top: number, smooth = true): void {
  const el = pageScroller.value
  if (!el) return
  const far = Math.abs(top - el.scrollTop) > 3 * Math.max(el.clientHeight, 1)
  const glide = smooth && !far && !prefersReducedMotion()
  if (typeof el.scrollTo === 'function') {
    el.scrollTo({ top, behavior: glide ? 'smooth' : 'auto' })
  } else {
    el.scrollTop = top
  }
  // A jump has landed already: the pages there are drawn now, not at the next frame.
  if (!glide) syncViewport()
}

/** Bring the block of an element into the column's view, on whichever page it is. */
function revealInColumn(id: string, smooth: boolean): void {
  const el = pageScroller.value
  const box = boxesOf(id)[0]
  const slot = box ? slots.value[box.pageIndex] : undefined
  const rect = box && slot ? toPixelRect(box.bbox, slot.scale) : null
  if (!el || !slot || !rect) return
  const top = slot.top + rect.y
  const target = computeRevealScroll({ top, bottom: top + rect.h }, el.scrollTop, el.clientHeight)
  if (target !== null) scrollColumnTo(target, smooth)
}

/** Zoom around the middle of the view: the same part of the page stays under the eye. */
async function setZoom(next: number): Promise<void> {
  if (next === zoom.value) return
  const el = pageScroller.value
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
 * Previous or next page. In the column, while a glide is under way the step
 * counts from the page it is heading to, so two quick clicks turn two pages.
 */
let pageTarget: number | null = null
let pageTargetTimer: ReturnType<typeof setTimeout> | undefined
function stepPage(delta: 1 | -1): void {
  if (view.value === 'twin') {
    currentPage.value = Math.min(Math.max(currentPage.value + delta, 0), props.pages.length - 1)
    return
  }
  syncViewport()
  const from = pageTarget ?? currentPage.value
  const index = Math.min(Math.max(from + delta, 0), slots.value.length - 1)
  const slot = slots.value[index]
  if (!slot) return
  pageTarget = index
  clearTimeout(pageTargetTimer)
  pageTargetTimer = setTimeout(() => (pageTarget = null), 800)
  scrollColumnTo(slot.top - STAGE_PAD_TOP)
}

// The column is drawn anew each time Page opens: it comes back where it was
// left, else at the top of the current page.
let leftAt: { page: number; scroll: number } | null = null
watch(view, async (next, previous) => {
  hoveredId.value = null
  if (previous === 'page') leftAt = { page: currentPage.value, scroll: scrollTop.value }
  if (next !== 'page') return
  await nextTick()
  const el = pageScroller.value
  if (!el) return
  if (leftAt && leftAt.page === currentPage.value) {
    el.scrollTop = leftAt.scroll
  } else {
    el.scrollTop = Math.max(0, (slots.value[currentPage.value]?.top ?? 0) - STAGE_PAD_TOP)
  }
  syncViewport()
})

// ---------------------------------------------------------- side by side

const twinPage = computed(() => props.pages[currentPage.value] ?? null)
const twinSize = computed(() =>
  sizeTwin(stageWidth.value, twinPage.value ?? { width: 612, height: 792 }),
)

// --------------------------------------------------------------- overview

/** From the Overview, a page: that page in Side by side, beside what was read on it. */
function openPage(index: number): void {
  currentPage.value = index
  view.value = 'twin'
}
/** From the Overview, a block or a heading: its page in Side by side, the element selected. */
async function openElement(id: string): Promise<void> {
  currentPage.value = pageIndexOf(id) ?? currentPage.value
  view.value = 'twin'
  await nextTick()
  twin.value?.revealRow(id, false)
}

/** A heading listed under a thumbnail: selected, and opened like a block. */
function pickFromOverview(id: string): void {
  emit('pick', id, false)
  void openElement(id)
}

// -------------------------------------------------------------- the bar

const showBar = computed(
  () => !props.loading && props.selectedIds.length > 0 && view.value !== 'overview',
)
/**
 * The selected block the bar speaks of, and its page: a block of the page
 * in view when the selection has one, else the first block in reading order.
 */
const barAnchor = computed(() => {
  if (!showBar.value) return null
  const rankOf = (id: string): number => ranks.value.get(id) ?? Infinity
  const ids = [...props.selectedIds].sort((a, b) => rankOf(a) - rankOf(b))
  let first: { ref: string; pageIndex: number; box: SceneBox } | null = null
  for (const id of ids) {
    const element = elementById.value.get(id)
    const boxes = element ? boxesOf(id) : []
    const here = boxes.find((box) => box.pageIndex === currentPage.value)
    if (element && here) return { ref: element.selfRef, pageIndex: here.pageIndex, box: here }
    if (element && boxes[0] && !first) {
      first = { ref: element.selfRef, pageIndex: boxes[0].pageIndex, box: boxes[0] }
    }
  }
  return first
})
function barProps(): SceneBarProps {
  const single = props.selectedIds.length === 1 ? props.selectedIds[0] : null
  const box = barAnchor.value?.box
  return {
    ids: props.selectedIds,
    view: view.value,
    readingLine: readingLine.value,
    rank: single ? ranks.value.get(single) : undefined,
    pageNumber: box?.pageNumber ?? null,
    size: box
      ? {
          width: Math.round(box.bbox[2] - box.bbox[0]),
          height: Math.round(box.bbox[3] - box.bbox[1]),
        }
      : null,
    clear: () => emit('clear'),
  }
}

// ------------------------------------------------------------- lifecycle

let rootObserver: ResizeObserver | null = null
onMounted(() => {
  if (root.value && typeof ResizeObserver !== 'undefined') {
    rootObserver = new ResizeObserver(onResize)
    rootObserver.observe(root.value)
  }
  syncViewport()
})
onBeforeUnmount(() => {
  rootObserver?.disconnect()
  if (scrollFrame) cancelAnimationFrame(scrollFrame)
  clearTimeout(pageTargetTimer)
})
/**
 * A reveal often comes with a drawer opening beside the scene (the block
 * panel follows a pick): the stage resizes while it glides, which stops the
 * glide short. The block asked for is brought back into view, at once, each
 * time the stage changes size shortly after.
 */
const REVEAL_SETTLE_MS = 600
let settling: { id: string; until: number } | null = null
function onResize(): void {
  syncViewport()
  if (!settling || Date.now() > settling.until) return
  if (view.value === 'page') revealInColumn(settling.id, false)
  else if (view.value === 'twin') twin.value?.revealRow(settling.id, false)
}
// New pages (the draft's, once loaded): the page in view must still exist.
watch(
  () => props.pages.length,
  (count) => {
    if (currentPage.value >= count) currentPage.value = Math.max(0, count - 1)
    void nextTick(syncViewport)
  },
)

defineExpose({
  /** Switch to a view; the selection and the page in view stay. */
  setView(next: SceneView): void {
    view.value = next
  },
  /** Bring an element into view in the current view. */
  async reveal(id: string): Promise<void> {
    const index = pageIndexOf(id)
    const smooth = !prefersReducedMotion()
    settling = { id, until: Date.now() + REVEAL_SETTLE_MS }
    if (view.value === 'page') {
      revealInColumn(id, smooth)
    } else if (view.value === 'twin') {
      if (index !== null) currentPage.value = index
      await nextTick()
      twin.value?.revealRow(id, smooth)
    } else if (index !== null) {
      overview.value?.revealPage(props.pages[index].page_number, smooth)
    }
  },
  /**
   * Bring a spot of a page into view: `rect` is in fractions of the page (0
   * to 1). In Side by side the page is shown, and `id`, the element the spot
   * is in, is brought into view with its row.
   */
  async revealSpot(
    pageNumber: number,
    rect: readonly [number, number, number, number],
    id?: string,
  ): Promise<void> {
    const index = props.pages.findIndex((page) => page.page_number === pageNumber)
    if (index < 0) return
    const smooth = !prefersReducedMotion()
    if (view.value === 'overview') {
      overview.value?.revealPage(pageNumber, smooth)
      return
    }
    if (view.value === 'twin') {
      currentPage.value = index
      await nextTick()
      if (id) twin.value?.revealRow(id, smooth)
      return
    }
    const el = pageScroller.value
    const slot = slots.value[index]
    if (!el || !slot) return
    const span = { top: slot.top + rect[1] * slot.height, bottom: slot.top + rect[3] * slot.height }
    const target = computeRevealScroll(span, el.scrollTop, el.clientHeight)
    if (target !== null) scrollColumnTo(target, smooth)
  },
  /** Bring a page into view, by its number: the top of it in Page, the page itself in Side by side. */
  showPage(pageNumber: number): void {
    const index = props.pages.findIndex((page) => page.page_number === pageNumber)
    if (index < 0) return
    if (view.value === 'overview') {
      overview.value?.revealPage(pageNumber, !prefersReducedMotion())
      return
    }
    currentPage.value = index
    const slot = slots.value[index]
    if (view.value === 'page' && slot) scrollColumnTo(slot.top - STAGE_PAD_TOP, false)
  },
})
</script>

<style scoped>
.scene {
  position: relative;
  min-width: 0;
  min-height: 0;
  flex: 1;
  overflow: hidden;
  /* Lets the scene adapt to its own width, whatever opens beside it. */
  container: scene / inline-size;
}
.page-scroller {
  position: absolute;
  inset: 0;
  overflow: auto;
  animation: view-in 240ms var(--ease-out);
}
/* The pages, one under the other. The top padding and the gap come from
 * `editorView`, which places the pages for the scroll. */
.page-column {
  display: flex;
  min-width: fit-content;
  box-sizing: border-box;
  flex-direction: column;
  align-items: center;
  padding: 0 24px 180px;
}
/* The key to the reading line sits above the dock, and above the bar of the
 * selection when there is one. */
.scene-legend {
  position: absolute;
  bottom: 78px;
  left: 50%;
  z-index: 7;
  transform: translateX(-50%);
}
.scene-legend--raised {
  bottom: 132px;
}
/* The bar of the selection: off the page, just above the dock. It keeps to
 * the width of the stage and scrolls sideways if it must. */
.scene-bar {
  position: absolute;
  bottom: 78px;
  left: 50%;
  z-index: 7;
  max-width: calc(100% - 24px);
  overflow-x: auto;
  border-radius: var(--radius-lg);
  transform: translateX(-50%);
  scrollbar-width: none;
}
.scene-bar-enter-active,
.scene-bar-leave-active {
  transition:
    opacity 140ms ease,
    transform 160ms var(--ease-out);
}
.scene-bar-enter-from,
.scene-bar-leave-to {
  opacity: 0;
  transform: translate(-50%, 8px);
}
.scene-empty {
  margin: 0;
  padding: 48px 24px;
  color: var(--text-secondary);
  font-size: 13px;
  text-align: center;
}
.scene-loading {
  position: absolute;
  top: 16px;
  right: 16px;
  z-index: 6;
  padding: 7px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text-secondary);
  font-size: 12px;
}
@keyframes view-in {
  from {
    opacity: 0;
    transform: scale(0.985);
  }
}
@media (prefers-reduced-motion: reduce) {
  .page-scroller {
    animation: none;
  }
  .scene-bar-enter-active,
  .scene-bar-leave-active {
    transition: none;
  }
}
</style>
