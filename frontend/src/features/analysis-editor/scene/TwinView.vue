<template>
  <div class="twin">
    <div class="twin-inner" :style="{ width: `${box.width + TWIN_GUTTER + textWidth}px` }">
      <div class="twin-head">
        <h2 class="ui-section-title" :style="{ width: `${box.width + TWIN_GUTTER}px` }">
          {{ t('analysisEditor.twinPdf', { n: page.page_number }) }}
        </h2>
        <div class="twin-head-text">
          <h2 class="ui-section-title">{{ t('analysisEditor.twinUnderstood') }}</h2>
          <button
            type="button"
            role="switch"
            class="twin-switch"
            :aria-checked="showMarkdown"
            :aria-label="t('analysisEditor.showMarkdown')"
            data-e2e="analysis-editor-markdown-switch"
            @click="showMarkdown = !showMarkdown"
          >
            <span class="twin-switch-option" :class="{ 'twin-switch-option--on': !showMarkdown }">
              {{ t('analysisEditor.blocks') }}
            </span>
            <span class="twin-switch-option" :class="{ 'twin-switch-option--on': showMarkdown }">
              {{ t('analysisEditor.markdown') }}
            </span>
          </button>
        </div>
      </div>
      <div ref="body" class="twin-body">
        <div
          ref="pageScroller"
          class="twin-page"
          :style="{ width: `${box.width}px` }"
          data-e2e="analysis-twin-page-scroller"
          @scroll.passive="onScroll"
        >
          <ScenePage :page="page" :box="box" :live="true" mode="page" bare-marks />
        </div>
        <svg class="twin-gutter" aria-hidden="true" :width="TWIN_GUTTER" :height="bodyHeight">
          <template v-if="!showMarkdown">
            <path v-if="ribbons.plain" class="ribbon" :d="ribbons.plain" />
            <path v-if="ribbons.crossed" class="ribbon ribbon--crossed" :d="ribbons.crossed" />
            <path v-if="ribbons.bands" class="ribbon-band" :d="ribbons.bands" />
            <path v-if="ribbons.edges" class="ribbon ribbon--selected" :d="ribbons.edges" />
          </template>
        </svg>
        <div
          ref="textScroller"
          class="twin-text"
          :style="{ width: `${textWidth}px` }"
          data-e2e="analysis-twin-text-scroller"
          @scroll.passive="onScroll"
        >
          <template v-if="showMarkdown">
            <pre
              v-if="markdown !== null"
              class="twin-markdown"
              data-e2e="analysis-editor-markdown"
              >{{ markdown }}</pre
            >
          </template>
          <ol
            v-else
            ref="column"
            class="twin-rows"
            :aria-label="t('analysisEditor.twinUnderstood')"
          >
            <li
              v-for="row in rows"
              :key="row.id"
              class="twin-row"
              :class="{
                'twin-row--heading': row.heading,
                'twin-row--selected': selected.has(row.id),
                'twin-row--hot': hoveredId === row.id && !selected.has(row.id),
                'twin-row--highlight': highlighted.has(row.id),
                'twin-row--dragging': draggingId === row.id,
                'twin-row--drop-before': dropAt?.id === row.id && dropAt.placement === 'before',
                'twin-row--drop-after': dropAt?.id === row.id && dropAt.placement === 'after',
              }"
              :style="{ marginLeft: `${Math.min(row.element.depth, 6) * 14}px` }"
              :data-row-id="row.id"
              :data-e2e="`analysis-editor-twin-row-${row.slug}`"
              @dragover="(event) => onDragOver(row.id, event)"
              @drop="onDrop"
            >
              <span
                v-if="row.movable"
                class="twin-grip"
                draggable="true"
                aria-hidden="true"
                :title="t('analysisEditor.dragToMove')"
                data-e2e="analysis-editor-twin-grip"
                @dragstart="(event) => onDragStart(row.id, event)"
                @dragend="onDragEnd"
              >
                <svg width="12" height="16" viewBox="0 0 12 16" fill="currentColor">
                  <circle cx="3" cy="3" r="1.4" />
                  <circle cx="9" cy="3" r="1.4" />
                  <circle cx="3" cy="8" r="1.4" />
                  <circle cx="9" cy="8" r="1.4" />
                  <circle cx="3" cy="13" r="1.4" />
                  <circle cx="9" cy="13" r="1.4" />
                </svg>
              </span>
              <div v-if="row.id === fieldId" class="twin-row-inner">
                <span class="twin-tag" aria-hidden="true">{{ row.tag }}</span>
                <TwinField
                  ref="field"
                  :text="row.element.text"
                  :heading="row.heading"
                  @edit="(text) => editText(row.id, text)"
                />
                <TwinScore v-if="rowScores.get(row.id)" :score="rowScores.get(row.id)!" open />
              </div>
              <button
                v-else
                type="button"
                class="twin-row-inner twin-row-button"
                :aria-pressed="selected.has(row.id)"
                :disabled="!interactive"
                @click="(event) => pickRow(row.id, event)"
                @mouseenter="hover(row.id)"
                @mouseleave="hover(null)"
                @focus="hover(row.id)"
                @blur="hover(null)"
              >
                <span class="twin-tag" aria-hidden="true">{{ row.tag }}</span>
                <span
                  class="twin-row-text"
                  :class="{
                    'twin-row-text--muted': !row.text,
                    'twin-row-text--clamped': row.table,
                  }"
                  >{{ row.text || typeLabel(row.element) }}</span
                >
                <!-- Docling's layout score of the block, as in the margin of Page view. -->
                <TwinScore
                  v-if="rowScores.get(row.id)"
                  :score="rowScores.get(row.id)!"
                  :open="selected.has(row.id)"
                />
              </button>
              <button
                v-if="row.table"
                type="button"
                class="twin-row-table ui-btn ui-btn--sm"
                data-e2e="analysis-twin-table-open"
                @click="viewTable(row.id)"
              >
                <svg
                  width="14"
                  height="14"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" />
                </svg>
                {{ t('analysisEditor.viewTable') }}
              </button>
              <span v-if="changed.has(row.id)" class="edit-dot" aria-hidden="true" />
            </li>
          </ol>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * Side by side: one page on the left, and on the right what Docling read on
 * it, one row per element in reading order. The page and the rows scroll each
 * on their own, so a long list of rows never carries the page out of sight;
 * picking a block or a row brings its other half into view. Ribbons join each
 * block to its row across the gutter, for the rows in view and for the
 * selection; they need the rows' real heights, so the rows are measured once
 * laid out, and again whenever the column changes size. In edit mode the selected
 * row of an editable element becomes its text field. A table row shows the
 * start of its Markdown and offers to open the whole table. A row that can
 * be moved has a grip: dragged onto another row, it asks to be read just
 * before or just after it (the Read earlier and Read later arrows of the bar
 * do the same from the keyboard).
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { computeRevealScroll, isHeadingType, toPixelRect } from '../editorView'
import { useElementLabels } from './elementLabels'
import ScenePage from './ScenePage.vue'
import TwinField from './TwinField.vue'
import TwinScore from './TwinScore.vue'
import { revealIn } from './revealIn'
import { useSceneContext } from './sceneContext'
import { boxRef, rowTag, textSlug } from './sceneModel'
import { buildRibbons, TWIN_GUTTER, type RibbonLink } from './twinGeometry'
import type { SceneBlockScore } from './types'

/** Docling labels drawn as tables. */
const TABLE_TYPES = ['table', 'document_index']
/** Room above the page and above the rows in their scrollers, so shadows are not cut. */
const PAD_TOP = 8

const props = defineProps<{
  page: Page
  box: { width: number; height: number; scale: number }
  textWidth: number
  /** Ids of the rows of this page, in reading order. */
  rowIds: readonly string[]
  markdown: string | null
}>()
/** The text column shows the raw Markdown instead of the rows. */
const showMarkdown = defineModel<boolean>('showMarkdown', { default: false })

const { t } = useI18n()
const { typeLabel } = useElementLabels()
const {
  elementById,
  elementByRef,
  boxesByRef,
  confidence,
  selected,
  changed,
  highlighted,
  hoveredId,
  interactive,
  readonly,
  pick,
  hover,
  editText,
  viewTable,
  move,
} = useSceneContext()

const body = ref<HTMLElement | null>(null)
const pageScroller = ref<HTMLElement | null>(null)
const textScroller = ref<HTMLElement | null>(null)
const column = ref<HTMLElement | null>(null)

const rows = computed(() =>
  props.rowIds.flatMap((id) => {
    const element = elementById.value.get(id)
    if (!element) return []
    const text = element.text?.trim() ?? ''
    return [
      {
        id,
        element,
        text,
        tag: rowTag(element),
        heading: isHeadingType(element.type),
        slug: textSlug(element.text) || textSlug(element.selfRef),
        /** In edit mode, a row of an element that can move in the reading order has a grip. */
        movable: !readonly.value && Boolean(element.movable),
        /** A table with content: its row shows its first lines and opens it at full size. */
        table: TABLE_TYPES.includes(element.type) && Boolean(text),
      },
    ]
  }),
)

/**
 * Docling's layout score of the blocks of the page, by element: each row says
 * the score of its block. An element in two boxes keeps its lowest score.
 */
const rowScores = computed(() => {
  const scores = new Map<string, SceneBlockScore>()
  const rank = { low: 0, unsure: 1, sure: 2 } as const
  const blocks = confidence.value?.blocks
  if (!blocks) return scores
  const pageNumber = props.page.page_number
  props.page.elements.forEach((item, index) => {
    const entry = blocks.get(`${pageNumber}:${index}`)
    const element = elementByRef.value.get(boxRef(pageNumber, index, item.self_ref))
    if (!entry || !element) return
    const known = scores.get(element.id)
    if (!known || rank[entry.tone] < rank[known.tone]) scores.set(element.id, entry)
  })
  return scores
})

/** The one selected row that turns into a text field, in edit mode. */
const fieldId = computed(() => {
  if (readonly.value || selected.value.size !== 1) return null
  const [id] = selected.value
  return elementById.value.get(id)?.editable && props.rowIds.includes(id) ? id : null
})

// Where each row sits in the column, from the DOM.
const rowSpans = ref(new Map<string, { top: number; bottom: number }>())
/** Height of the view, and how far each side is scrolled: the ribbons join what shows. */
const bodyHeight = ref(0)
const pageScroll = ref(0)
const textScroll = ref(0)
function onScroll(): void {
  pageScroll.value = pageScroller.value?.scrollTop ?? 0
  textScroll.value = textScroller.value?.scrollTop ?? 0
}
function measure(): void {
  bodyHeight.value = body.value?.clientHeight ?? 0
  onScroll()
  const el = column.value
  if (!el) return
  const spans = new Map<string, { top: number; bottom: number }>()
  el.querySelectorAll<HTMLElement>('[data-row-id]').forEach((row) => {
    spans.set(row.dataset.rowId ?? '', {
      top: row.offsetTop,
      bottom: row.offsetTop + row.offsetHeight,
    })
  })
  rowSpans.value = spans
}

function blockRect(id: string): { y: number; h: number; x: number } | null {
  const ref = elementById.value.get(id)?.selfRef
  const box = ref
    ? boxesByRef.value
        .get(ref)
        ?.find((candidate) => candidate.pageNumber === props.page.page_number)
    : undefined
  return box ? toPixelRect(box.bbox, props.box.scale) : null
}

const ribbons = computed(() => {
  const links: RibbonLink[] = []
  for (const row of rows.value) {
    const span = rowSpans.value.get(row.id)
    const rect = blockRect(row.id)
    if (!span || !rect) continue
    links.push({
      id: row.id,
      blockLeft: rect.x,
      blockTop: rect.y + PAD_TOP - pageScroll.value,
      blockBottom: rect.y + rect.h + PAD_TOP - pageScroll.value,
      rowTop: span.top + PAD_TOP - textScroll.value,
      rowBottom: span.bottom + PAD_TOP - textScroll.value,
    })
  }
  return buildRibbons(links, selected.value, bodyHeight.value)
})

let observer: ResizeObserver | null = null
function observe(): void {
  observer?.disconnect()
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure)
    if (column.value) observer.observe(column.value)
    if (body.value) observer.observe(body.value)
  }
  measure()
}
onMounted(observe)
onBeforeUnmount(() => observer?.disconnect())
// The column is a new element after the Markdown, and its rows change with
// the page, the draft and the selection (a row turns into a field).
watch(column, () => void nextTick(observe))
watch(
  () => [rows.value, fieldId.value],
  () => void nextTick(measure),
)

const field = ref<InstanceType<typeof TwinField>[] | InstanceType<typeof TwinField> | null>(null)
/**
 * A row was clicked. When that turns it into its text field (edit mode, an
 * editable element), the cursor goes in: the click meant "this text".
 */
async function pickRow(id: string, event: MouseEvent): Promise<void> {
  const additive = event.shiftKey || event.metaKey || event.ctrlKey
  pick(id, additive, 'page')
  if (additive) return
  await nextTick()
  if (fieldId.value !== id) return
  const instance = Array.isArray(field.value) ? field.value[0] : field.value
  instance?.focus()
}

// ------------------------------------------------------------ dragging a row

const draggingId = ref<string | null>(null)
/** The row under the pointer while dragging, and the side the dragged row would land on. */
const dropAt = ref<{ id: string; placement: 'before' | 'after' } | null>(null)

function onDragStart(id: string, event: DragEvent): void {
  draggingId.value = id
  const row = (event.target as HTMLElement | null)?.closest<HTMLElement>('[data-row-id]')
  if (!event.dataTransfer) return
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', id)
  // The whole row follows the pointer, not the grip alone.
  if (row) event.dataTransfer.setDragImage(row, 16, 16)
}
function onDragOver(id: string, event: DragEvent): void {
  if (!draggingId.value) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  if (id === draggingId.value) {
    dropAt.value = null
    return
  }
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect()
  const placement = event.clientY < box.top + box.height / 2 ? 'before' : 'after'
  if (dropAt.value?.id !== id || dropAt.value.placement !== placement) {
    dropAt.value = { id, placement }
  }
}
function onDrop(event: DragEvent): void {
  event.preventDefault()
  const id = draggingId.value
  const target = dropAt.value
  onDragEnd()
  if (id && target) move(id, target.id, target.placement)
}
function onDragEnd(): void {
  draggingId.value = null
  dropAt.value = null
}

/** Bring the row of an element into view in the text column. */
function revealRow(id: string, smooth: boolean): void {
  const scroller = textScroller.value
  const row = [...(scroller?.querySelectorAll<HTMLElement>('[data-row-id]') ?? [])].find(
    (candidate) => candidate.dataset.rowId === id,
  )
  if (scroller && row) revealIn(scroller, row, smooth)
}
/** Bring the block of an element into view on the page. */
function revealBlock(id: string, smooth: boolean): void {
  const scroller = pageScroller.value
  const rect = blockRect(id)
  if (!scroller || !rect) return
  const top = rect.y + PAD_TOP
  const target = computeRevealScroll(
    { top, bottom: top + rect.h },
    scroller.scrollTop,
    scroller.clientHeight,
  )
  if (target === null) return
  if (typeof scroller.scrollTo === 'function') {
    scroller.scrollTo({ top: target, behavior: smooth ? 'smooth' : 'auto' })
  } else {
    scroller.scrollTop = target
  }
}

// One element picked, on either side: its other half comes into view.
watch(
  () => [...selected.value].join('|'),
  async () => {
    if (selected.value.size !== 1) return
    const [id] = selected.value
    if (!props.rowIds.includes(id)) return
    await nextTick()
    const smooth = !(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)
    revealRow(id, smooth)
    revealBlock(id, smooth)
  },
)
// A new page starts at its top, on both sides.
watch(
  () => props.page.page_number,
  () => {
    if (pageScroller.value) pageScroller.value.scrollTop = 0
    if (textScroller.value) textScroller.value.scrollTop = 0
    onScroll()
  },
)

defineExpose({
  /** Bring an element into view: its row and its block. */
  revealRow(id: string, smooth: boolean): void {
    revealRow(id, smooth)
    revealBlock(id, smooth)
  },
})
</script>

<style scoped>
.twin {
  position: absolute;
  inset: 0;
  display: flex;
  box-sizing: border-box;
  flex-direction: column;
  padding: 32px 24px 0;
  overflow-x: auto;
  overflow-y: hidden;
  animation: view-in 240ms var(--ease-out);
}
@keyframes view-in {
  from {
    opacity: 0;
    transform: scale(0.985);
  }
}
.twin-inner {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  margin: 0 auto;
}
.twin-head {
  display: flex;
  height: 44px;
  flex: none;
  align-items: center;
}
.twin-head h2 {
  flex: none;
}
.twin-head-text {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
/* Blocks / Markdown: one switch drawn as two segments, the active one raised. */
.twin-switch {
  display: inline-flex;
  flex: none;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  cursor: pointer;
  font: inherit;
}
.twin-switch:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.twin-switch-option {
  padding: 3px 10px;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  transition:
    background-color var(--transition),
    color var(--transition);
}
.twin-switch-option--on {
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
}
/* The page and the rows each scroll on their own; the gutter stays put and
 * its ribbons follow both. */
.twin-body {
  display: flex;
  min-height: 0;
  flex: 1;
}
/* The scroller is wider than the page on the left and reaches under the
 * gutter on the right, so the page's shadow, the reading line beside it and
 * the selection ring are not cut. Its scrollbar is hidden: it would stand
 * between the page and the ribbons. */
.twin-page {
  z-index: 1;
  flex: none;
  box-sizing: content-box;
  margin: 0 -14px 0 -24px;
  padding: 8px 14px 180px 24px;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: none;
}
.twin-page::-webkit-scrollbar {
  display: none;
}
.twin-gutter {
  flex: none;
  overflow: hidden;
  fill: none;
}
.ribbon {
  stroke: var(--border-light);
  stroke-width: 1.25;
}
.ribbon--crossed {
  stroke: var(--error);
  stroke-width: 2;
  stroke-dasharray: 5 5;
}
.ribbon--selected {
  stroke: var(--chunk-highlight);
  stroke-width: 1.5;
  stroke-linecap: round;
}
.ribbon-band {
  fill: color-mix(in srgb, var(--chunk-highlight) 16%, transparent);
}
.twin-text {
  flex: none;
  box-sizing: border-box;
  min-width: 0;
  /* Room on the left for the grip of a row. */
  padding: 8px 6px 180px 18px;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
}
.twin-rows {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.twin-row {
  position: relative;
  box-sizing: border-box;
  border: 1.5px solid transparent;
  border-radius: 10px;
  transition:
    background-color 120ms ease,
    border-color 120ms ease,
    box-shadow 160ms ease;
}
.twin-row-inner {
  display: flex;
  box-sizing: border-box;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
}
.twin-row-button {
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--text);
  cursor: pointer;
  font: inherit;
  text-align: left;
}
.twin-row-button:disabled {
  cursor: default;
}
.twin-row-button:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.twin-row:not(.twin-row--selected) .twin-row-button:hover:not(:disabled),
.twin-row--hot {
  background: color-mix(in srgb, var(--text-muted) 10%, transparent);
}
.twin-row--highlight {
  border-style: dashed;
  border-color: var(--chunk-highlight);
}
.twin-row--selected {
  border-style: solid;
  border-color: var(--chunk-highlight);
  background: var(--bg-surface);
  box-shadow: 0 10px 26px -12px rgba(245, 158, 11, 0.6);
}
.twin-row--selected:focus-within {
  box-shadow:
    var(--focus-ring),
    0 10px 26px -12px rgba(245, 158, 11, 0.6);
}
/* The grip of a row that can move: it shows when the row is pointed at. */
.twin-grip {
  position: absolute;
  top: 9px;
  left: -16px;
  display: flex;
  width: 14px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: var(--text-faint);
  cursor: grab;
  opacity: 0;
  transition:
    opacity 120ms ease,
    color 120ms ease;
}
.twin-row:hover .twin-grip,
.twin-row--selected .twin-grip {
  opacity: 1;
}
.twin-grip:hover {
  color: var(--text-secondary);
}
.twin-grip:active {
  cursor: grabbing;
}
.twin-row--dragging {
  opacity: 0.45;
}
/* Where the dragged row would land: a line on that side of the row under it. */
.twin-row--drop-before::before,
.twin-row--drop-after::after {
  position: absolute;
  right: 0;
  left: 0;
  height: 3px;
  border-radius: 2px;
  background: var(--chunk-highlight);
  content: '';
  pointer-events: none;
}
.twin-row--drop-before::before {
  top: -5px;
}
.twin-row--drop-after::after {
  bottom: -5px;
}
.twin-tag {
  min-width: 28px;
  flex: none;
  color: var(--text-muted);
  font:
    600 11px/21px var(--font-mono),
    monospace;
}
.twin-row--heading .twin-tag {
  color: var(--accent-text);
  line-height: 24px;
}
.twin-row-text {
  min-width: 0;
  flex: 1;
  font-size: 14px;
  line-height: 21px;
  overflow-wrap: anywhere;
}
.twin-row--heading .twin-row-text {
  font-size: 17px;
  font-weight: 600;
  line-height: 24px;
}
.twin-row-text--muted {
  color: var(--text-muted);
}
/* A table reads as its Markdown source: only its first lines, the whole
 * table is one click away in the table viewer. */
.twin-row-text--clamped {
  display: -webkit-box;
  overflow: hidden;
  color: var(--text-secondary);
  font:
    12px/19px var(--font-mono),
    monospace;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  line-clamp: 4;
}
/* Under the text of its row, aligned with it (row padding + tag + gap). */
.twin-row-table {
  margin: 0 0 8px 50px;
}
.edit-dot {
  position: absolute;
  top: -4px;
  right: -4px;
  width: 10px;
  height: 10px;
  box-sizing: border-box;
  border: 2px solid var(--bg-canvas);
  border-radius: 50%;
  background: var(--chunk-highlight);
}
.twin-markdown {
  box-sizing: border-box;
  margin: 0;
  padding: 18px 20px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font:
    13px/1.65 var(--font-mono),
    monospace;
  animation: ui-pop 180ms var(--ease-out);
}
@media (prefers-reduced-motion: reduce) {
  .twin-row,
  .twin-switch-option {
    transition: none;
  }
  .twin,
  .twin-markdown {
    animation: none;
  }
}
</style>
