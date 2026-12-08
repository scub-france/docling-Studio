<template>
  <div class="preview-with-overlay" data-e2e="preview-with-overlay">
    <div v-if="totalPages > 1" class="preview-toolbar">
      <div
        class="preview-mode-switch"
        role="group"
        :aria-label="t('workspace.previewMode.label')"
        data-e2e="preview-mode-switch"
      >
        <button
          type="button"
          class="preview-mode-btn"
          :class="{ active: viewMode === 'page' }"
          :aria-pressed="viewMode === 'page'"
          data-e2e="preview-mode-page"
          @click="viewMode = 'page'"
        >
          {{ t('workspace.previewMode.page') }}
        </button>
        <button
          type="button"
          class="preview-mode-btn"
          :class="{ active: viewMode === 'scroll' }"
          :aria-pressed="viewMode === 'scroll'"
          data-e2e="preview-mode-scroll"
          @click="viewMode = 'scroll'"
        >
          {{ t('workspace.previewMode.scroll') }}
        </button>
      </div>
      <div class="page-paginator" data-e2e="page-paginator">
        <button
          type="button"
          class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
          :disabled="currentPage <= 1"
          :title="t('workspace.pagePrev')"
          :aria-label="t('workspace.pagePrev')"
          data-e2e="page-prev"
          @click="onPageChange(currentPage - 1)"
        >
          <svg class="page-nav-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="m15 6-6 6 6 6" />
          </svg>
        </button>
        <label class="page-input-group">
          <input
            v-model="pageInput"
            type="text"
            inputmode="numeric"
            class="page-input"
            :style="{ width: `${pageInputSize}ch` }"
            :aria-label="t('workspace.pageNumber')"
            data-e2e="page-input"
            @focus="pageInputFocused = true"
            @blur="onPageInputBlur"
            @keydown.enter.prevent="commitPageInput"
            @keydown.esc.prevent="resetPageInput"
          />
          <span class="page-input-separator">/</span>
          <span class="page-input-total">{{ totalPages }}</span>
        </label>
        <button
          type="button"
          class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
          :disabled="currentPage >= totalPages"
          :title="t('workspace.pageNext')"
          :aria-label="t('workspace.pageNext')"
          data-e2e="page-next"
          @click="onPageChange(currentPage + 1)"
        >
          <svg class="page-nav-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="m9 6 6 6-6 6" />
          </svg>
        </button>
      </div>
    </div>

    <div class="preview-stage ui-canvas" ref="stageRef">
      <section
        v-for="page in renderedPages"
        :key="page.page_number"
        class="preview-page"
        :style="getCardStyle(page)"
        :data-e2e="`preview-page-${page.page_number}`"
        :ref="(el) => registerPageCard(page.page_number, el as HTMLElement | null)"
      >
        <header class="preview-page-header">
          <span class="preview-page-label">Page {{ page.page_number }}</span>
          <span class="preview-page-meta"
            >{{ Math.round(page.width) }} x {{ Math.round(page.height) }}</span
          >
        </header>
        <div
          class="preview-frame"
          :style="getFrameStyle(page)"
          :ref="(el) => registerFrame(page.page_number, el as HTMLElement | null)"
        >
          <!-- Keyed on the render path so a PDF failure remounts the raster and
               `registerRaster` sees the canvas leave and the image arrive. -->
          <PageRaster
            v-if="shouldRenderPage(page.page_number) && (pdfDocument || pdfFailed)"
            :key="pdfFailed ? 'image' : 'pdf'"
            :document-id="documentId"
            :document="pdfDocument"
            :failed="pdfFailed"
            :page-number="page.page_number"
            :priority="page.page_number === currentPage ? 'high' : 'low'"
            :ref="(el) => registerRaster(page.page_number, el)"
            @ready="(raster, source) => onRasterReady(page.page_number, raster, source)"
            @error="(source) => onRasterError(page.page_number, source)"
          />
          <BboxCanvas
            v-if="loadedImages[page.page_number]"
            :image-el="loadedImages[page.page_number] ?? null"
            :page-number="page.page_number"
            :page-width="page.width"
            :page-height="page.height"
            :elements="page.elements"
            :hidden-types="hiddenTypes"
            :highlighted-refs="highlightedRefs"
            :show-labels="showLabels"
            :reading-order-by-ref="readingOrderByRef"
            :selected-ref="selectedRef"
            :next-ref="nextRef"
            @hover-element="(el) => emit('hoverElement', el)"
            @click-element="onClickElement"
          />
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * Composite of page preview + stacked preview modes with bbox overlays (#264).
 *
 * Supports both a classic single-page view and a stacked scroll view.
 * `currentPage` remains the external selection source for side panels.
 * In scroll mode it is synchronized to the page mostly visible in the viewport.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, toRef, watch } from 'vue'
import type { Page, PageElement } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { bboxToRect, computeScale } from '@/shared/bboxScaling'
import { PREVIEW_DPI } from '../api'
import BboxCanvas from './BboxCanvas.vue'
import PageRaster from './PageRaster.vue'
import { usePdfDocument } from './usePdfDocument'
import {
  clampPageInput,
  isPageInRenderWindow,
  computePageInputWidthCh,
  type PreviewViewState,
} from './PagePreviewWithOverlay.logic'
import {
  computeCenteredScrollPosition,
  isFocusScrollRequest,
  isRectVisible,
  findMostVisiblePage,
  computePageFrameGeometry,
  computePageTopScrollPosition,
} from '../previewScroll'

const { t } = useI18n()

const props = defineProps<{
  documentId: string
  pages: readonly Page[]
  currentPage: number
  hiddenTypes: ReadonlySet<string>
  showLabels: boolean
  highlightedRefs?: ReadonlySet<string>
  readingOrderByRef?: ReadonlyMap<string, number>
  selectedRef?: string | null
  nextRef?: string | null
  /**
   * Bumped by the document store on every `focusElement` call (#303). The
   * highlight watcher below only fires when the *set* changes, so re-selecting
   * the trace step that is already highlighted would not re-scroll without it.
   */
  focusTick?: number
}>()

const emit = defineEmits<{
  'update:currentPage': [page: number]
  hoverElement: [el: PageElement | null]
  clickElement: [el: PageElement, pageNumber: number, event?: MouseEvent]
}>()

const stageRef = ref<HTMLDivElement | null>(null)
const loadedImages = reactive<Record<number, HTMLElement | null>>({})
const { document: pdfDocument, failed: pdfFailed } = usePdfDocument(toRef(props, 'documentId'))
const loadedPageNumbers = reactive(new Set<number>())
const settledPageNumbers = reactive(new Set<number>())
const pendingPageNumbers = reactive(new Set<number>())
const pageCardRefs = reactive<Record<number, HTMLElement | null>>({})
// The frame is the page's *reserved* box (#336): unlike the image it exists
// and measures correctly whether or not the raster has been mounted, so it is
// what the focus scroll uses to place a bbox.
const frameRefs = reactive<Record<number, HTMLElement | null>>({})
const visiblePage = ref<number | null>(null)
const viewMode = ref<'page' | 'scroll'>('scroll')
const pageInput = ref('1')
const pageInputFocused = ref(false)

let pageObserver: IntersectionObserver | null = null
const visibilityRatios = new Map<number, number>()

const totalPages = computed(() => props.pages.length)
const pageInputSize = computed(() => computePageInputWidthCh(totalPages.value))

/**
 * One scroll per user action (#336).
 *
 * A focus (`focusElement`) rewrites `highlightedRefs`, bumps `focusTick` and
 * flips `currentPage` — three props landing in the same flush, each with its
 * own watcher below. They all funnel into `requestScroll`, which coalesces
 * them into a single `scrollTo` on the next tick, once the props have settled.
 * `focus` outranks `page` because the bbox target is strictly more precise
 * than the page top, and a focus changes the page only as a side effect.
 */
type ScrollIntent = 'focus' | 'page'
let pendingIntent: ScrollIntent | null = null
let scrollScheduled = false

const currentPageData = computed<Page | null>(() => {
  return props.pages.find((page) => page.page_number === props.currentPage) ?? null
})
const renderedPages = computed<Page[]>(() => {
  if (viewMode.value === 'scroll') return [...props.pages]
  return currentPageData.value ? [currentPageData.value] : []
})

/** A raster mounting asks for its page; unmounting drops the request and the overlay. */
function registerRaster(pageNumber: number, el: unknown): void {
  if (el) {
    if (!settledPageNumbers.has(pageNumber)) pendingPageNumbers.add(pageNumber)
  } else {
    pendingPageNumbers.delete(pageNumber)
    loadedImages[pageNumber] = null
  }
}

function registerFrame(pageNumber: number, el: HTMLElement | null): void {
  frameRefs[pageNumber] = el
}

/** The caption above a sheet spans the sheet's own width, not the stage's. */
function getCardStyle(page: Page): Record<string, string> {
  const geometry = computePageFrameGeometry(page, PREVIEW_DPI)
  return geometry ? { maxWidth: geometry.maxWidth } : {}
}

/** Inline geometry that makes a card hold its height with no image mounted. */
function getFrameStyle(page: Page): Record<string, string> {
  return computePageFrameGeometry(page, PREVIEW_DPI) ?? {}
}

function resetPageInput(): void {
  pageInput.value = String(props.currentPage)
}

function commitPageInput(): void {
  const nextPage = clampPageInput(pageInput.value, totalPages.value)
  if (nextPage === null) {
    resetPageInput()
    return
  }
  pageInput.value = String(nextPage)
  if (nextPage !== props.currentPage) onPageChange(nextPage)
}

function onPageInputBlur(): void {
  pageInputFocused.value = false
  commitPageInput()
}

function registerPageCard(pageNumber: number, el: HTMLElement | null): void {
  pageCardRefs[pageNumber] = el
}

function onRasterReady(pageNumber: number, raster: HTMLElement, source: 'pdf' | 'image'): void {
  pendingPageNumbers.delete(pageNumber)
  loadedPageNumbers.add(pageNumber)
  settledPageNumbers.add(pageNumber)
  loadedImages[pageNumber] = raster
  if (source === 'image') refocusUnreservedPage(pageNumber)
}

/**
 * With the box reserved, decoding shifts no layout and the focus scroll has
 * already run against the final geometry. Only a page we could *not* reserve
 * (degenerate dimensions) still grows on load and needs a second pass.
 */
function refocusUnreservedPage(pageNumber: number): void {
  const page = props.pages.find((p) => p.page_number === pageNumber)
  if (!page || computePageFrameGeometry(page, PREVIEW_DPI)) return
  if (highlightTarget()?.page.page_number === pageNumber) requestScroll('focus')
}

function onRasterError(pageNumber: number, source: 'pdf' | 'image'): void {
  pendingPageNumbers.delete(pageNumber)
  if (source === 'image') {
    // The PNG was the last resort: the page is settled, with no overlay.
    settledPageNumbers.add(pageNumber)
    return
  }
  // The PDF cannot render this page: fall back to the PNGs for every page.
  loadedImages[pageNumber] = null
  pdfFailed.value = true
}

function onClickElement(el: PageElement, pageNumber: number, event: MouseEvent): void {
  // No re-scroll guard needed: a bbox the user just clicked is on screen, and
  // `centerHighlighted` leaves an already-visible target alone.
  emit('clickElement', el, pageNumber, event)
}

function shouldRenderPage(pageNumber: number): boolean {
  const view: PreviewViewState = {
    currentPage: props.currentPage,
    viewMode: viewMode.value,
    focusedPage: focusedPage.value,
    currentPageSettled: settledPageNumbers.has(props.currentPage),
  }
  return isPageInRenderWindow(
    pageNumber,
    view,
    loadedPageNumbers.has(pageNumber) || pendingPageNumbers.has(pageNumber),
  )
}

function onPageChange(page: number): void {
  if (page < 1 || page > totalPages.value) return
  emit('update:currentPage', page)
  requestScroll('page')
}

/**
 * Queue the one scroll this flush is allowed. See the `ScrollIntent` note
 * above: several watchers fire for a single user action, and running each of
 * their `scrollTo` calls in turn made them read stale rects from one another's
 * in-flight smooth scroll.
 */
function requestScroll(intent: ScrollIntent): void {
  // A cleared focus leaves the reader where they are (#338) — dropped here
  // rather than in `runPendingScroll`, so a page change in the same flush
  // still gets its scroll.
  if (intent === 'focus' && !isFocusScrollRequest(props.highlightedRefs)) return
  if (intent === 'focus' || pendingIntent === null) pendingIntent = intent
  if (scrollScheduled) return
  scrollScheduled = true
  void nextTick(runPendingScroll)
}

function runPendingScroll(): void {
  const intent = pendingIntent
  pendingIntent = null
  scrollScheduled = false
  if (!intent) return
  // A focus falls back to the page top when the element's geometry cannot be
  // resolved — an unknown ref, or a page we could not reserve a box for.
  if (intent === 'focus' && centerHighlighted()) return
  // Page-top scrolling belongs to the stacked view only; single-page mode
  // renders just the current page, so there is nothing to scroll *to*.
  if (viewMode.value !== 'scroll') return
  scrollToPage(props.currentPage)
}

function scrollToPage(pageNumber: number): void {
  const card = pageCardRefs[pageNumber]
  const stage = stageRef.value
  if (!card || !stage) return

  const cardRect = card.getBoundingClientRect()
  const stageRect = stage.getBoundingClientRect()

  // Avoid jumping if the page is already reasonably visible
  const isVisible = cardRect.top >= stageRect.top && cardRect.bottom <= stageRect.bottom

  if (isVisible) return
  stage.scrollTo({
    top: computePageTopScrollPosition(stage.scrollTop, stageRect.top, cardRect.top),
    behavior: 'smooth',
  })
}

function trackPageVisibility(entries: IntersectionObserverEntry[]): void {
  for (const entry of entries) {
    const page = Number((entry.target as HTMLElement).dataset.pageNumber)
    if (!page) continue
    visibilityRatios.set(page, entry.isIntersecting ? entry.intersectionRatio : 0)
  }
  const bestPage = findMostVisiblePage(visibilityRatios)
  if (!bestPage || bestPage === visiblePage.value) return
  visiblePage.value = bestPage
  emit('update:currentPage', bestPage)
}

function observePageCards(observer: IntersectionObserver): void {
  for (const page of props.pages) {
    if (viewMode.value !== 'scroll' && page.page_number !== props.currentPage) continue
    const card = pageCardRefs[page.page_number]
    if (!card) continue
    card.dataset.pageNumber = String(page.page_number)
    observer.observe(card)
  }
}

function setupObserver(): void {
  if (viewMode.value !== 'scroll') {
    pageObserver?.disconnect()
    pageObserver = null
    return
  }
  pageObserver?.disconnect()
  visibilityRatios.clear()
  const stage = stageRef.value
  if (!stage) return

  pageObserver = new IntersectionObserver(trackPageVisibility, {
    root: stage,
    threshold: [0, 0.25, 0.5, 0.75],
  })

  observePageCards(pageObserver)
}

function highlightTarget(): { page: Page; element: PageElement } | null {
  const refs = props.highlightedRefs
  if (!refs?.size) return null
  const pages = viewMode.value === 'page' ? renderedPages.value : props.pages
  for (const page of pages) {
    const element = page.elements.find((el) => !!el.self_ref && refs.has(el.self_ref))
    if (element) return { page, element }
  }
  return null
}

/** Page the highlight sits on — the one page the render window may not evict. */
const focusedPage = computed<number | null>(() => highlightTarget()?.page.page_number ?? null)

/**
 * The highlighted bbox in viewport coordinates, or `null` when the frame has
 * no size yet or the bbox is empty.
 */
function resolveViewportBbox(
  frame: HTMLElement,
  target: { page: Page; element: PageElement },
): { x: number; y: number; w: number; h: number } | null {
  if (!frame.clientWidth || !frame.clientHeight) return null

  const scale = computeScale(
    frame.clientWidth,
    frame.clientHeight,
    target.page.width,
    target.page.height,
  )
  const rect = bboxToRect(target.element.bbox, scale)
  if (rect.w <= 0 || rect.h <= 0) return null

  // `getBoundingClientRect` measures the border box; `clientLeft`/`clientTop`
  // are the border widths, so adding them lands on the raster's own origin.
  const frameRect = frame.getBoundingClientRect()
  const bboxLeft = frameRect.left + frame.clientLeft + rect.x
  const bboxTop = frameRect.top + frame.clientTop + rect.y
  return { x: bboxLeft, y: bboxTop, w: rect.w, h: rect.h }
}

/**
 * Scroll the preview stage so the first highlighted element sits near the
 * center of the viewport.
 *
 * Measures the page *frame*, not the image (#336): the frame carries the
 * reserved box, so it is positioned and sized correctly even for a page whose
 * raster has not been mounted — which is exactly the case when the focus lands
 * on a page far outside the render window.
 *
 * Returns `false` when the target's geometry cannot be resolved, so the caller
 * can fall back to scrolling to the page top.
 */
function centerHighlighted(): boolean {
  const stage = stageRef.value
  const target = highlightTarget()
  if (!target || !stage) return false

  const frame = frameRefs[target.page.page_number]
  if (!frame) return false
  const bbox = resolveViewportBbox(frame, target)
  if (!bbox) return false

  const stageRect = stage.getBoundingClientRect()
  const bboxViewportRect = {
    top: bbox.y,
    right: bbox.x + bbox.w,
    bottom: bbox.y + bbox.h,
    left: bbox.x,
  }
  if (isRectVisible(bboxViewportRect, stageRect)) return true

  const position = computeCenteredScrollPosition(stage, stageRect, bbox)

  stage.scrollTo({
    left: position.left,
    top: position.top,
    behavior: 'smooth',
  })
  return true
}

watch(
  () => props.currentPage,
  (page) => {
    if (!pageInputFocused.value) resetPageInput()
    // `page === visiblePage` is the observer's own echo coming back through
    // the parent: the page changed *because* we scrolled there, so re-scrolling
    // would fight the animation still in flight.
    if (!page || page === visiblePage.value) return
    requestScroll('page')
  },
  { immediate: true },
)

watch(
  () => props.pages,
  async () => {
    await nextTick()
    setupObserver()
  },
  { deep: true },
)

watch(
  () => props.documentId,
  () => {
    loadedPageNumbers.clear()
    settledPageNumbers.clear()
    pendingPageNumbers.clear()
    for (const page of Object.keys(loadedImages)) loadedImages[Number(page)] = null
  },
  { flush: 'sync' },
)

watch(viewMode, async () => {
  await nextTick()
  setupObserver()
  if (props.currentPage) requestScroll('page')
})

watch(
  () =>
    Array.from(props.highlightedRefs ?? [])
      .sort()
      .join('|'),
  () => requestScroll('focus'),
)

// Re-centre on an explicit focus even when the highlighted set is unchanged —
// clicking the same citation twice must scroll back to it (#303).
watch(
  () => props.focusTick,
  () => requestScroll('focus'),
)

onMounted(() => {
  void nextTick(() => {
    setupObserver()
    if (props.currentPage) requestScroll('page')
  })
})

onBeforeUnmount(() => {
  pageObserver?.disconnect()
})
</script>

<style scoped>
.preview-with-overlay {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* A thin bar over the stage: view mode on the left, pages on the right. */
.preview-toolbar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  min-height: 44px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

/* Segmented control: the active segment is a raised surface on the well. */
.preview-mode-switch {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.preview-mode-btn {
  height: 26px;
  padding: 0 11px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--transition),
    box-shadow var(--transition),
    color var(--transition);
}

.preview-mode-btn:hover {
  color: var(--text);
}

.preview-mode-btn.active {
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.preview-mode-btn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.page-paginator {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.page-nav-icon {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.page-input-group {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 12px;
  transition:
    border-color var(--transition),
    box-shadow var(--transition);
}

.page-input-group:hover {
  border-color: var(--text-faint);
}

.page-input-group:focus-within {
  border-color: var(--accent);
  box-shadow: var(--focus-ring);
}

.page-input {
  min-width: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text);
  font: inherit;
  text-align: right;
}

.page-input:focus {
  outline: none;
}

/* The stage: a dotted canvas, each page a sheet on it. */
.preview-stage {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 24px 24px 48px;
}

.preview-page {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0 auto;
}

.preview-page + .preview-page {
  margin-top: 28px;
}

.preview-page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 2px;
  font-family: var(--font-mono);
  font-size: 11px;
}

.preview-page-label {
  color: var(--text-secondary);
  font-weight: 500;
}

.preview-page-meta {
  color: var(--text-muted);
}

/* Sized from the page's own dimensions via the inline `aspect-ratio` /
 * `max-width` set by `getFrameStyle` (#336) — the box is therefore correct before
 * the raster mounts, and stays put when it is evicted. `max-width` reproduces
 * the raster's natural width, so a page narrower than the column is not
 * upscaled; `width: 100%` is what the old `fit-content` resolved to for every
 * page wider than it. No border: the sheet is set off by its shadow, so the
 * raster's origin is the frame's own (see `resolveViewportBbox`). The fill is
 * the paper itself, white in both themes, so it is not a theme token. */
.preview-frame {
  position: relative;
  display: block;
  width: 100%;
  margin: 0 auto;
  overflow: hidden;
  border-radius: 2px;
  background: #fff;
  box-shadow: var(--shadow-page);
}

@media (prefers-reduced-motion: reduce) {
  .preview-mode-btn,
  .page-input-group {
    transition: none;
  }
}
</style>
