<template>
  <div ref="scroller" class="twin">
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
      <div class="twin-body">
        <ScenePage :page="page" :box="box" :live="true" mode="page" :anchor-ref="anchorRef">
          <template #default="slot"><slot name="bar" v-bind="slot" /></template>
        </ScenePage>
        <svg
          class="twin-gutter"
          aria-hidden="true"
          :width="TWIN_GUTTER"
          :height="Math.max(box.height, columnHeight)"
        >
          <template v-if="!showMarkdown">
            <path v-if="ribbons.plain" class="ribbon" :d="ribbons.plain" />
            <path v-if="ribbons.crossed" class="ribbon ribbon--crossed" :d="ribbons.crossed" />
            <path v-if="ribbons.bands" class="ribbon-band" :d="ribbons.bands" />
            <path v-if="ribbons.edges" class="ribbon ribbon--selected" :d="ribbons.edges" />
          </template>
        </svg>
        <div class="twin-text" :style="{ width: `${textWidth}px` }">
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
              }"
              :style="{ marginLeft: `${Math.min(row.element.depth, 6) * 14}px` }"
              :data-row-id="row.id"
              :data-e2e="`analysis-editor-twin-row-${row.slug}`"
            >
              <div v-if="row.id === fieldId" class="twin-row-inner">
                <span class="twin-tag" aria-hidden="true">{{ row.tag }}</span>
                <TwinField
                  ref="field"
                  :text="row.element.text"
                  :heading="row.heading"
                  @edit="(text) => editText(row.id, text)"
                />
              </div>
              <button
                v-else
                type="button"
                class="twin-row-inner twin-row-button"
                :aria-pressed="selected.has(row.id)"
                :disabled="!interactive"
                @click="
                  (event) => pick(row.id, event.shiftKey || event.metaKey || event.ctrlKey, 'page')
                "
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
 * it, one row per element in reading order. Ribbons join each block to its
 * row; they need the rows' real heights, so the rows are measured once laid
 * out, and again whenever the column changes size. In edit mode the selected
 * row of an editable element becomes its text field. In read mode a table row
 * shows the start of its Markdown and offers to open the whole table.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Page } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { isHeadingType, toPixelRect } from '../editorView'
import { useElementLabels } from './elementLabels'
import ScenePage from './ScenePage.vue'
import TwinField from './TwinField.vue'
import { revealIn } from './revealIn'
import { useSceneContext } from './sceneContext'
import { rowTag, textSlug } from './sceneModel'
import { buildRibbons, TWIN_GUTTER, type RibbonLink } from './twinGeometry'

const props = defineProps<{
  page: Page
  box: { width: number; height: number; scale: number }
  textWidth: number
  /** Ids of the rows of this page, in reading order. */
  rowIds: readonly string[]
  markdown: string | null
  anchorRef: string | null
}>()
/** The text column shows the raw Markdown instead of the rows. */
const showMarkdown = defineModel<boolean>('showMarkdown', { default: false })

const { t } = useI18n()
const { typeLabel } = useElementLabels()
const {
  elementById,
  boxesByRef,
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
} = useSceneContext()

const scroller = ref<HTMLElement | null>(null)
const column = ref<HTMLElement | null>(null)
const field = ref<InstanceType<typeof TwinField>[] | InstanceType<typeof TwinField> | null>(null)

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
        /** A table with content, in read mode: it can open at full size. */
        table: readonly.value && element.type === 'table' && Boolean(text),
      },
    ]
  }),
)

/** The one selected row that turns into a text field, in edit mode. */
const fieldId = computed(() => {
  if (readonly.value || selected.value.size !== 1) return null
  const [id] = selected.value
  return elementById.value.get(id)?.editable && props.rowIds.includes(id) ? id : null
})

// Where each row sits in the column, from the DOM.
const rowSpans = ref(new Map<string, { top: number; bottom: number }>())
const columnHeight = ref(0)
function measure(): void {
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
  columnHeight.value = el.offsetHeight
}

const ribbons = computed(() => {
  const links: RibbonLink[] = []
  for (const row of rows.value) {
    const span = rowSpans.value.get(row.id)
    const box = boxesByRef.value
      .get(row.element.selfRef)
      ?.find((candidate) => candidate.pageNumber === props.page.page_number)
    const rect = box ? toPixelRect(box.bbox, props.box.scale) : null
    if (!span || !rect) continue
    links.push({
      id: row.id,
      blockTop: rect.y,
      blockBottom: rect.y + rect.h,
      rowTop: span.top,
      rowBottom: span.bottom,
    })
  }
  return buildRibbons(links, selected.value)
})

let observer: ResizeObserver | null = null
function observe(): void {
  observer?.disconnect()
  if (column.value && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure)
    observer.observe(column.value)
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

function fieldInstance(): InstanceType<typeof TwinField> | null {
  return Array.isArray(field.value) ? (field.value[0] ?? null) : field.value
}

defineExpose({
  /** Put the cursor in the text field of the selected row, once it is drawn. */
  async focusField(): Promise<void> {
    showMarkdown.value = false
    await nextTick()
    fieldInstance()?.focus()
  },
  /** Bring a row into view. */
  revealRow(id: string, smooth: boolean): void {
    const row = [...(scroller.value?.querySelectorAll<HTMLElement>('[data-row-id]') ?? [])].find(
      (candidate) => candidate.dataset.rowId === id,
    )
    if (scroller.value && row) revealIn(scroller.value, row, smooth)
  },
})
</script>

<style scoped>
.twin {
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  padding: 40px 24px 130px;
  overflow: auto;
  animation: view-in 240ms var(--ease-out);
}
@keyframes view-in {
  from {
    opacity: 0;
    transform: scale(0.985);
  }
}
.twin-inner {
  margin: 0 auto;
}
.twin-head {
  display: flex;
  height: 44px;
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
.twin-body {
  display: flex;
  align-items: flex-start;
}
.twin-gutter {
  flex: none;
  overflow: visible;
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
  min-width: 0;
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
.twin-tag {
  min-width: 28px;
  flex: none;
  color: var(--text-muted);
  font:
    600 10px/21px var(--font-mono),
    monospace;
}
.twin-row--heading .twin-tag {
  color: var(--accent-text);
  line-height: 24px;
}
.twin-row-text {
  min-width: 0;
  flex: 1;
  font-size: 13.5px;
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
    12.5px/1.65 var(--font-mono),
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
