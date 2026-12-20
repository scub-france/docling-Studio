<template>
  <div ref="scroller" class="overview">
    <div class="overview-grid">
      <div
        v-for="(page, index) in pages"
        :key="page.page_number"
        :ref="(el) => track(el as Element | null, page.page_number)"
        class="thumb"
        role="group"
        :aria-label="t('analysisEditor.pageN', { n: page.page_number })"
        :data-page-number="page.page_number"
        :data-review="reviews ? reviewMarkOf(reviews, page.page_number) : undefined"
        :style="{ width: `${THUMB_WIDTH}px` }"
      >
        <div class="thumb-top">
          <button
            type="button"
            class="thumb-caption"
            :class="{ 'thumb-caption--current': index === currentPage }"
            @click="emit('open-page', index)"
          >
            <span>{{ t('analysisEditor.pageN', { n: page.page_number }) }}</span>
            <span class="thumb-count">{{ blockCount(page.page_number) }}</span>
          </button>
          <PageReviewToggle
            v-if="reviews"
            class="thumb-review"
            :reviews="reviews"
            :page-number="page.page_number"
            :can-edit="canEdit"
            @toggle="emit('toggle-review', page.page_number)"
          />
        </div>
        <ScenePage
          class="thumb-page"
          :page="page"
          :box="thumbBox(page)"
          :live="isLive(page.page_number)"
          mode="map"
          @click="(event: MouseEvent) => openFromThumb(event, index)"
        />
        <span
          v-if="confidence?.pages.get(page.page_number)"
          class="thumb-conf"
          :class="`thumb-conf--${confidence.pages.get(page.page_number)?.tone}`"
          :title="t('confidence.title')"
          data-e2e="confidence-page-score"
        >
          <i aria-hidden="true" />{{ confidence.pages.get(page.page_number)?.label }}
        </span>
        <ul v-if="headings.get(page.page_number)?.length" class="thumb-heads">
          <li v-for="heading in headings.get(page.page_number)" :key="heading.id">
            <button type="button" class="thumb-head" @click="emit('open-element', heading.id)">
              <span class="thumb-head-dot" aria-hidden="true" />
              <span class="thumb-head-text">{{
                excerpt(heading.text, 48) || typeLabel(heading)
              }}</span>
            </button>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * Overview: every page as a thumbnail in a wrapping grid, each block tinted
 * by type, the headings of the page under it. A document can have hundreds
 * of pages, so only the thumbnails near the view draw their raster, blocks
 * and line; the others keep their size and their caption.
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { useElementLabels } from './elementLabels'
import ScenePage from './ScenePage.vue'
import { revealIn } from './revealIn'
import { useSceneContext } from './sceneContext'
import { headingsByPage } from './sceneModel'
import PageReviewToggle from './PageReviewToggle.vue'
import { reviewMarkOf, type SceneElement, type ScenePageReviews } from './types'

const props = withDefaults(
  defineProps<{
    pages: readonly Page[]
    elements: readonly SceneElement[]
    currentPage: number
    /** The verified state of the pages; null when the analysis has none to show. */
    reviews?: ScenePageReviews | null
    /** Per-document edit capability override for page review toggles. */
    canEdit?: boolean
  }>(),
  { reviews: null, canEdit: undefined },
)
const emit = defineEmits<{
  'open-page': [index: number]
  'open-element': [id: string]
  /** Verify, or unverify, a page. */
  'toggle-review': [pageNumber: number]
}>()

/** A click on the thumbnail, outside its blocks (they open their own element): its page. */
function openFromThumb(event: MouseEvent, index: number): void {
  if (event.target instanceof Element && event.target.closest('button')) return
  emit('open-page', index)
}

const THUMB_WIDTH = 300
/** Thumbnails this far outside the view already draw, so a scroll finds them ready. */
const LIVE_MARGIN = '900px 0px'

const { t } = useI18n()
const { typeLabel, excerpt } = useElementLabels()
const { boxesByRef, elementByRef, confidence } = useSceneContext()

const scroller = ref<HTMLElement | null>(null)
const headings = computed(() => headingsByPage(props.elements, boxesByRef.value))

/** Number of elements with a box on each page. */
const counts = computed(() => {
  const byPage = new Map<number, number>()
  for (const [ref, boxes] of boxesByRef.value) {
    if (!elementByRef.value.has(ref)) continue
    for (const pageNumber of new Set(boxes.map((box) => box.pageNumber))) {
      byPage.set(pageNumber, (byPage.get(pageNumber) ?? 0) + 1)
    }
  }
  return byPage
})
function blockCount(pageNumber: number): string {
  const n = counts.value.get(pageNumber) ?? 0
  return n === 1 ? t('analysisEditor.blocksOne') : t('analysisEditor.blocksMany', { n })
}

function thumbBox(page: Page): { width: number; height: number; scale: number } {
  const scale = page.width > 0 ? THUMB_WIDTH / page.width : 1
  return { width: THUMB_WIDTH, height: Math.round(page.height * scale), scale }
}

// Which thumbnails are near the view. Without IntersectionObserver (tests,
// very old browsers) every thumbnail draws.
const live = ref(new Set<number>())
const canObserve = typeof IntersectionObserver !== 'undefined'
let observer: IntersectionObserver | null = null
const pending = new Map<Element, number>()
function isLive(pageNumber: number): boolean {
  return !canObserve || live.value.has(pageNumber)
}
function onIntersect(entries: IntersectionObserverEntry[]): void {
  const next = new Set(live.value)
  for (const entry of entries) {
    const pageNumber = Number((entry.target as HTMLElement).dataset.pageNumber)
    if (entry.isIntersecting) next.add(pageNumber)
    else next.delete(pageNumber)
  }
  live.value = next
}
function track(el: Element | null, pageNumber: number): void {
  if (!el || !canObserve) return
  if (observer) observer.observe(el)
  else pending.set(el, pageNumber)
}
onMounted(() => {
  if (!canObserve) return
  observer = new IntersectionObserver(onIntersect, {
    root: scroller.value,
    rootMargin: LIVE_MARGIN,
  })
  pending.forEach((_, el) => observer?.observe(el))
  pending.clear()
})
onBeforeUnmount(() => observer?.disconnect())

defineExpose({
  /** Bring the thumbnail of a page into view. */
  revealPage(pageNumber: number, smooth: boolean): void {
    const thumb = [...(scroller.value?.querySelectorAll<HTMLElement>('.thumb') ?? [])].find(
      (candidate) => Number(candidate.dataset.pageNumber) === pageNumber,
    )
    if (scroller.value && thumb) revealIn(scroller.value, thumb, smooth)
  },
})
</script>

<style scoped>
.overview {
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  padding: 48px 24px 130px;
  overflow: auto;
  animation: view-in 240ms var(--ease-out);
}
.overview-grid {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: center;
  gap: 36px;
}
.thumb {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
/* The page and its size on the left, its verified mark on the right. */
.thumb-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.thumb-caption {
  display: inline-flex;
  height: 26px;
  box-sizing: border-box;
  align-items: baseline;
  gap: 8px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  color: var(--text);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 24px;
  transition: border-color var(--transition);
}
.thumb-caption:hover,
.thumb-caption--current {
  border-color: var(--border-light);
}
.thumb-caption:focus-visible,
.thumb-head:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.thumb-count {
  color: var(--text-muted);
  font-weight: 400;
}
/* A thumbnail lifts under the pointer. */
.thumb-page {
  cursor: pointer;
  transition: transform 220ms var(--ease-out);
}
.thumb-page:hover {
  transform: translateY(-5px);
}
/* A verified page is framed in green, one that changed since in amber. */
.thumb[data-review='verified'] .thumb-page,
.thumb[data-review='modified'] .thumb-page {
  border-radius: 3px;
  outline: 2px solid var(--success);
  outline-offset: 3px;
}
.thumb[data-review='modified'] .thumb-page {
  outline-color: var(--warning);
}
/* Docling's score of the page: quiet when it reads well, marked when it does not. */
.thumb-conf {
  display: inline-flex;
  align-items: center;
  align-self: flex-end;
  gap: 6px;
  color: var(--text-muted);
  font:
    12px/1 var(--font-mono),
    monospace;
}
.thumb-conf i {
  display: none;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
.thumb-conf--fair,
.thumb-conf--poor {
  color: var(--text);
  font-weight: 600;
}
.thumb-conf--fair i {
  display: block;
  background: repeating-linear-gradient(
    135deg,
    var(--text-secondary) 0 1.5px,
    var(--border) 1.5px 4px
  );
}
.thumb-conf--poor {
  color: var(--error);
}
.thumb-conf--poor i {
  display: block;
  background: var(--error);
}
.thumb-heads {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.thumb-head {
  display: flex;
  width: 100%;
  min-height: 30px;
  box-sizing: border-box;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text);
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  transition: background-color 120ms ease;
}
.thumb-head:hover {
  background: color-mix(in srgb, var(--text-muted) 10%, transparent);
}
.thumb-head-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
  background: var(--accent);
}
.thumb-head-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@keyframes view-in {
  from {
    opacity: 0;
    transform: scale(0.985);
  }
}
@media (prefers-reduced-motion: reduce) {
  .overview {
    animation: none;
  }
  .thumb-page,
  .thumb-head,
  .thumb-caption {
    transition: none;
  }
  .thumb-page:hover {
    transform: none;
  }
}
</style>
