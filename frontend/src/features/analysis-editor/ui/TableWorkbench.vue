<template>
  <section
    class="table-bench ui-canvas"
    data-e2e="analysis-table-editor"
    :data-rows="table.rowCount"
    :data-cols="table.colCount"
    :aria-label="t('tableEditor.title')"
  >
    <div class="bench-scroll">
      <div class="bench-columns">
        <figure v-if="crop" class="bench-side bench-crop" data-e2e="analysis-table-crop">
          <figcaption class="bench-head">
            <button
              type="button"
              class="ui-btn ui-btn--sm"
              data-e2e="analysis-table-close"
              @click="close"
            >
              <svg
                class="ui-icon ui-icon--14 ui-icon--regular"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path d="M15 6l-6 6 6 6" />
              </svg>
              {{ t('analysisEditor.pageN', { n: crop.pageNumber }) }}
            </button>
            <span class="bench-label">{{ t('tableEditor.source') }}</span>
          </figcaption>
          <div class="crop-frame" :style="{ width: `${crop.width}px`, height: `${crop.height}px` }">
            <img
              class="crop-page"
              :src="getPreviewUrl(documentId, crop.pageNumber)"
              alt=""
              :style="{
                width: `${crop.pageWidth}px`,
                left: `${-crop.left}px`,
                top: `${-crop.top}px`,
              }"
            />
            <!-- The cell being corrected, lit where it was read. -->
            <span
              v-if="cropMark"
              class="crop-mark"
              data-e2e="analysis-table-crop-mark"
              :style="cropMark"
              aria-hidden="true"
            />
          </div>
        </figure>

        <div class="bench-side bench-grid">
          <div class="bench-head">
            <button
              v-if="!crop"
              type="button"
              class="ui-btn ui-btn--sm"
              data-e2e="analysis-table-close"
              @click="close"
            >
              <svg
                class="ui-icon ui-icon--14 ui-icon--regular"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path d="M15 6l-6 6 6 6" />
              </svg>
              {{ t('tableEditor.back') }}
            </button>
            <span class="bench-label">
              {{ t('tableEditor.understood') }} ·
              {{ t('tableEditor.size', { rows: table.rowCount, cols: table.colCount }) }}
            </span>
          </div>
          <!-- Docling found the table on the page and none of its cells:
               there is no grid to correct yet, only one to start. -->
          <div v-if="empty" class="grid-empty" data-e2e="analysis-table-empty">
            <p class="grid-empty-title">{{ t('tableEditor.emptyTitle') }}</p>
            <p>{{ t('tableEditor.emptyHint') }}</p>
            <button
              type="button"
              class="ui-btn ui-btn--primary"
              data-e2e="analysis-table-start"
              :disabled="busy"
              @click="insertRow"
            >
              {{ t('tableEditor.start') }}
            </button>
          </div>
          <div v-else class="grid-scroll">
            <table class="grid" role="grid" data-e2e="analysis-table-grid">
              <thead>
                <tr>
                  <td class="grid-corner" />
                  <th
                    v-for="col in table.colCount"
                    :key="col"
                    scope="col"
                    class="grid-letter"
                    :class="{ 'grid-mark--on': isColSelected(col - 1) }"
                  >
                    {{ columnName(col - 1) }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, r) in rows" :key="r">
                  <th
                    scope="row"
                    class="grid-number"
                    :class="{ 'grid-mark--on': isRowSelected(r) }"
                    :data-header="isHeaderRow(table, r)"
                  >
                    {{ r + 1 }}
                  </th>
                  <td
                    v-for="slot in row"
                    :key="`${slot.row}:${slot.col}`"
                    :rowspan="slot.rowSpan"
                    :colspan="slot.colSpan"
                    class="grid-cell"
                    :class="{
                      'grid-cell--header': slot.cell?.columnHeader,
                      'grid-cell--selected': contains(selection, slot.row, slot.col),
                      'grid-cell--anchor': isAnchor(slot),
                      'grid-cell--empty': !slot.cell,
                    }"
                    :data-e2e="`analysis-table-cell-${slot.row}-${slot.col}`"
                    :data-header="Boolean(slot.cell?.columnHeader)"
                    :data-row-span="slot.rowSpan"
                    :data-col-span="slot.colSpan"
                    :aria-selected="contains(selection, slot.row, slot.col)"
                    @mousedown="onCellDown"
                    @click="onCellClick($event, slot)"
                  >
                    <textarea
                      v-if="isAnchor(slot)"
                      ref="field"
                      v-model="draft"
                      class="grid-input"
                      rows="1"
                      spellcheck="false"
                      data-e2e="analysis-table-cell-input"
                      :aria-label="t('tableEditor.cellText', { name: slotName(slot) })"
                      @keydown="onFieldKey"
                      @blur="commit"
                    />
                    <span v-else class="grid-text">{{ slot.cell?.text }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="!empty" class="bench-hint">{{ t('tableEditor.hint') }}</p>
          <p v-if="error" class="bench-error" role="alert" data-e2e="analysis-table-error">
            {{ error }}
          </p>
        </div>
      </div>
    </div>

    <!-- Docked, like the bar of a block: never over what is being corrected.
         A press on the bar leaves the focus in the cell being typed: taking it
         would send the text, disable the buttons, and lose the click. -->
    <div
      class="bench-bar ui-glass"
      role="toolbar"
      :aria-label="t('tableEditor.actions')"
      @mousedown.prevent
    >
      <span class="bar-selection" data-e2e="analysis-table-selection">
        <span class="bar-dot" :style="{ background: TABLE_COLOR }" aria-hidden="true" />
        {{ selectionLabel }}
      </span>
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-table-merge"
        :disabled="busy || !canMerge"
        @click="merge"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M8 7l-4 5 4 5M16 7l4 5-4 5M4 12h16" />
        </svg>
        <span>{{ t('tableEditor.merge') }}</span>
      </button>
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-table-split"
        :disabled="busy || !canSplit"
        @click="split"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 4v16M5 8l-3 4 3 4M19 8l3 4-3 4" />
        </svg>
        <span>{{ t('tableEditor.split') }}</span>
      </button>
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-table-insert-row"
        :disabled="busy"
        :title="t('tableEditor.insertRowHint')"
        @click="insertRow"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        <span>{{ t('tableEditor.row') }}</span>
      </button>
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-table-insert-column"
        :disabled="busy"
        :title="t('tableEditor.insertColumnHint')"
        @click="insertColumn"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        <span>{{ t('tableEditor.column') }}</span>
      </button>
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-table-header"
        :aria-pressed="headerRow"
        :disabled="busy || empty"
        :title="t('tableEditor.headerHint')"
        @click="toggleHeader"
      >
        <span>{{ t('tableEditor.header') }}</span>
      </button>
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--danger"
        data-e2e="analysis-table-delete-row"
        :disabled="busy || empty || table.rowCount <= 1"
        @click="deleteRow"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path :d="trash" />
        </svg>
        <span>{{ t('tableEditor.row') }}</span>
      </button>
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--danger"
        data-e2e="analysis-table-delete-column"
        :disabled="busy || empty || table.colCount <= 1"
        @click="deleteColumn"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path :d="trash" />
        </svg>
        <span>{{ t('tableEditor.column') }}</span>
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * The table workbench (#461): one table, the way the rest of the editor
 * shows a page. On the left the table as the PDF prints it; on the right the
 * grid Docling understood, corrected in place. Nothing sits on the PDF: the
 * cell being corrected is lit on the crop, and the actions are docked below.
 *
 * It decides nothing about the table: each gesture names a correction
 * (`edit`), the server applies it and the grid comes back through `element`.
 * Text typed in a cell is sent when the cell is left.
 */
import { computed, nextTick, ref, watch } from 'vue'

import { getPreviewUrl } from '../../document'
import { getElementColor } from '../../../shared/elementColors'
import { useI18n } from '../../../shared/i18n'
import type { Page } from '../../../shared/types'
import {
  cellAt,
  clampSlot,
  columnName,
  contains,
  expandSelection,
  isHeaderRow,
  isSingleCell,
  layoutRows,
  rectOf,
  slotName,
  stepFrom,
  type GridSlot,
  type Slot,
} from '../tableGrid'
import type { EditorElement, EditorTable, TableOperation } from '../types'

/** The dot of the selection wears the colour of tables on the page. */
const TABLE_COLOR = getElementColor('table')

const props = defineProps<{
  documentId: string
  /** The table element of the draft. */
  element: EditorElement
  /** The page the table is on, for the crop; null when unknown. */
  page: Page | null
  /** A correction is being applied: the actions wait for the grid to come back. */
  busy?: boolean
  /** Why the last correction was refused. */
  error?: string | null
}>()
const emit = defineEmits<{ edit: [operation: TableOperation]; close: [] }>()

const { t } = useI18n()

const EMPTY: EditorTable = { rowCount: 0, colCount: 0, cells: [] }
const table = computed(() => props.element.table ?? EMPTY)
const rows = computed(() => layoutRows(table.value))
/** No row or no column: there is no cell to select, type in or merge. */
const empty = computed(() => table.value.rowCount === 0 || table.value.colCount === 0)

// ---------------------------------------------------------------- selection

/** The cell being typed in, and the far end of the selection it started. */
const anchor = ref<Slot>({ row: 0, col: 0 })
const focus = ref<Slot>({ row: 0, col: 0 })
const selection = computed(() => expandSelection(table.value, anchor.value, focus.value))
const anchorRect = computed(() => rectOf(table.value, anchor.value))
const anchorCell = computed(() => cellAt(table.value, anchor.value.row, anchor.value.col))

function isAnchor(slot: GridSlot): boolean {
  return slot.row === anchorRect.value.row && slot.col === anchorRect.value.col
}
function isRowSelected(row: number): boolean {
  return selection.value.row <= row && row < selection.value.row + selection.value.rowSpan
}
function isColSelected(col: number): boolean {
  return selection.value.col <= col && col < selection.value.col + selection.value.colSpan
}

const selectionLabel = computed(() => {
  if (empty.value) return t('tableEditor.emptyTable')
  const rect = selection.value
  if (isSingleCell(table.value, rect)) return t('tableEditor.cell', { name: slotName(rect) })
  const last = { row: rect.row + rect.rowSpan - 1, col: rect.col + rect.colSpan - 1 }
  return t('tableEditor.cells', { from: slotName(rect), to: slotName(last) })
})
const canMerge = computed(() => !empty.value && !isSingleCell(table.value, selection.value))
const canSplit = computed(
  () =>
    !empty.value &&
    isSingleCell(table.value, selection.value) &&
    (anchorRect.value.rowSpan > 1 || anchorRect.value.colSpan > 1),
)
const headerRow = computed(() => isHeaderRow(table.value, anchorRect.value.row))

// A correction can take rows or columns away: the selection follows the table.
watch(table, (next) => {
  if (!next.rowCount || !next.colCount) return
  anchor.value = clampSlot(next, anchor.value)
  focus.value = clampSlot(next, focus.value)
})

// --------------------------------------------------------------- cell text

const field = ref<HTMLTextAreaElement[] | HTMLTextAreaElement | null>(null)
const draft = ref('')
/** The text last sent for the anchor cell, until the table answers with it. */
let sent: string | null = null
/** The text of the anchor cell as the table has it. */
const savedText = computed(() => anchorCell.value?.text ?? '')
// The field shows the cell it is on; it is refilled when the selection moves
// to another cell, or when the table brings another text for this one.
watch(
  [() => `${anchorRect.value.row}:${anchorRect.value.col}`, savedText],
  () => {
    draft.value = savedText.value
    sent = null
  },
  { immediate: true },
)

/**
 * Send the text typed in the cell, if it changed. Leaving a cell can ask
 * twice (the field loses the focus, then the selection moves): once sent, a
 * text is not sent again while the table has not answered.
 */
function commit(): void {
  if (empty.value || draft.value === savedText.value || draft.value === sent) return
  sent = draft.value
  emit('edit', {
    operation: 'setCellText',
    row: anchorRect.value.row,
    col: anchorRect.value.col,
    text: draft.value,
  })
}

async function focusField(): Promise<void> {
  await nextTick()
  const target = Array.isArray(field.value) ? field.value[0] : field.value
  target?.focus()
  target?.select()
}

function moveTo(slot: Slot): void {
  commit()
  anchor.value = slot
  focus.value = slot
  void focusField()
}

/** Shift-click extends the selection: it must not select the text between the two cells. */
function onCellDown(event: MouseEvent): void {
  if (event.shiftKey) event.preventDefault()
}

function onCellClick(event: MouseEvent, slot: GridSlot): void {
  if (event.shiftKey) {
    commit()
    focus.value = { row: slot.row, col: slot.col }
    return
  }
  // A click in the field being typed in places the caret: leave it alone.
  if (isAnchor(slot)) return
  moveTo({ row: slot.row, col: slot.col })
}

/** The next cell in reading order, wrapping to the next or the previous row. */
function nextInReadingOrder(back: boolean): Slot | null {
  const side = stepFrom(table.value, anchor.value, back ? 'left' : 'right')
  if (side) return side
  const row = back ? anchorRect.value.row - 1 : anchorRect.value.row + anchorRect.value.rowSpan
  if (row < 0 || row >= table.value.rowCount) return null
  return { row, col: back ? table.value.colCount - 1 : 0 }
}

/** Key codes of the keys the field answers, for events that carry no `key`. */
const KEY_BY_CODE: Readonly<Record<number, string>> = { 9: 'Tab', 13: 'Enter', 27: 'Escape' }

/**
 * The key of an event. Automation and some input methods send key events
 * with a code but no `key`: the field must move on them as on a real key.
 */
function keyOf(event: KeyboardEvent): string {
  if (event.key && event.key !== 'Unidentified') return event.key
  return KEY_BY_CODE[event.keyCode] ?? ''
}

function onFieldKey(event: KeyboardEvent): void {
  const key = keyOf(event)
  if (key === 'Tab') {
    const next = nextInReadingOrder(event.shiftKey)
    if (!next) return
    event.preventDefault()
    moveTo(next)
  } else if (key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    const below = stepFrom(table.value, anchor.value, 'down')
    if (below) moveTo(below)
    else commit()
  } else if (key === 'Escape') {
    // A first Escape gives the cell its text back; the next one leaves the
    // table. Handled here, so the page does not also close something of its own.
    event.preventDefault()
    event.stopPropagation()
    if (draft.value !== savedText.value) draft.value = savedText.value
    else emit('close')
  }
}

// ------------------------------------------------------------- corrections

function apply(operation: TableOperation): void {
  commit()
  emit('edit', operation)
}
function merge(): void {
  const rect = selection.value
  apply({ operation: 'mergeCells', ...rect })
  anchor.value = { row: rect.row, col: rect.col }
  focus.value = anchor.value
}
function split(): void {
  apply({ operation: 'splitCell', row: anchorRect.value.row, col: anchorRect.value.col })
}
// Under the selection, right of it; in a table without rows or columns
// there is no selection to be under: the first one goes at the start.
function insertRow(): void {
  const row = table.value.rowCount ? selection.value.row + selection.value.rowSpan : 0
  apply({ operation: 'insertRow', row })
}
function insertColumn(): void {
  const col = table.value.colCount ? selection.value.col + selection.value.colSpan : 0
  apply({ operation: 'insertColumn', col })
}
function toggleHeader(): void {
  apply({ operation: 'setHeaderRow', row: anchorRect.value.row, header: !headerRow.value })
}
function deleteRow(): void {
  // The text being typed goes with the row: nothing to send first. The field
  // may lose the focus to the button first, and send it: harmless, the row goes.
  draft.value = savedText.value
  emit('edit', { operation: 'deleteRow', row: anchor.value.row })
}
function deleteColumn(): void {
  draft.value = savedText.value
  emit('edit', { operation: 'deleteColumn', col: anchor.value.col })
}
function close(): void {
  commit()
  emit('close')
}

// -------------------------------------------------------------------- crop

/** Widest the table is drawn, and the most it is enlarged. */
const CROP_MAX_WIDTH = 460
const CROP_MAX_SCALE = 2.4
/** Page points kept around the table, so its rules are not cut. */
const CROP_PAD = 8

const crop = computed(() => {
  const where = props.element.provenance[0]
  const page = props.page
  if (!where || !page || page.width <= 0) return null
  const [left, top, right, bottom] = where.bbox
  const x0 = Math.max(0, left - CROP_PAD)
  const y0 = Math.max(0, top - CROP_PAD)
  const x1 = Math.min(page.width, right + CROP_PAD)
  const y1 = Math.min(page.height, bottom + CROP_PAD)
  if (x1 <= x0 || y1 <= y0) return null
  const scale = Math.min(CROP_MAX_WIDTH / (x1 - x0), CROP_MAX_SCALE)
  return {
    pageNumber: where.page,
    scale,
    x0,
    y0,
    width: Math.round((x1 - x0) * scale),
    height: Math.round((y1 - y0) * scale),
    pageWidth: page.width * scale,
    left: x0 * scale,
    top: y0 * scale,
  }
})

const cropMark = computed(() => {
  const box = anchorCell.value?.bbox
  const frame = crop.value
  if (!box || !frame) return null
  const [left, top, right, bottom] = box
  return {
    left: `${(left - frame.x0) * frame.scale}px`,
    top: `${(top - frame.y0) * frame.scale}px`,
    width: `${(right - left) * frame.scale}px`,
    height: `${(bottom - top) * frame.scale}px`,
  }
})

const trash = 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3'

defineExpose({ commit })
</script>

<style scoped>
.table-bench {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
}

/* The bottom padding keeps the last rows clear of the docked bar. */
.bench-scroll {
  min-height: 0;
  flex: 1;
  overflow: auto;
  padding: 22px 24px 96px;
}

.bench-columns {
  display: flex;
  width: fit-content;
  max-width: 100%;
  align-items: flex-start;
  gap: 40px;
  margin: 0 auto;
}

.bench-side {
  min-width: 0;
  margin: 0;
}

.bench-crop {
  flex: none;
}

.bench-head {
  display: flex;
  height: 32px;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.bench-label {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  white-space: nowrap;
}

/* The table as printed: a window on its page. */
.crop-frame {
  position: relative;
  overflow: hidden;
  border-radius: 3px;
  background: var(--page-bg);
  box-shadow: var(--shadow-page);
}

.crop-page {
  position: absolute;
  display: block;
  max-width: none;
  height: auto;
}

.crop-mark {
  position: absolute;
  box-sizing: border-box;
  border: 1.5px solid var(--warning);
  border-radius: 2px;
  background: color-mix(in srgb, var(--warning) 18%, transparent);
  pointer-events: none;
  transition:
    left 140ms var(--ease-out),
    top 140ms var(--ease-out),
    width 140ms var(--ease-out),
    height 140ms var(--ease-out);
}

/* The grid Docling understood. */
.grid-scroll {
  max-width: min(760px, 100%);
  overflow-x: auto;
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
}

.grid {
  border-collapse: collapse;
  font-size: 13px;
}

.grid-corner,
.grid-letter,
.grid-number {
  background: var(--bg-elevated);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 500;
  user-select: none;
}

.grid-letter {
  height: 22px;
  border-bottom: 1px solid var(--border);
  border-left: 1px solid var(--border);
  text-align: center;
}

.grid-number {
  width: 28px;
  border-top: 1px solid var(--border);
  text-align: center;
}

.grid-corner {
  border-bottom: 1px solid var(--border);
}

/* The row and the column of the selection answer in the margins. */
.grid-mark--on {
  color: var(--warning);
  font-weight: 700;
}

/* A header row is flagged in the margin too: the mark is the row's, not a cell's. */
.grid-number[data-header='true'] {
  box-shadow: inset 3px 0 0 var(--accent);
}

.grid-cell {
  position: relative;
  min-width: 76px;
  max-width: 260px;
  height: 36px;
  padding: 0;
  border-top: 1px solid var(--border);
  border-left: 1px solid var(--border);
  cursor: cell;
  vertical-align: middle;
}

.grid tbody tr:first-child .grid-cell,
.grid tbody tr:first-child .grid-number {
  border-top: 0;
}

.grid-cell--header {
  background: var(--bg-elevated);
  font-weight: 600;
}

/* A slot Docling left without a cell: it becomes one when typed in. */
.grid-cell--empty {
  background: repeating-linear-gradient(
    135deg,
    transparent 0 6px,
    color-mix(in srgb, var(--border) 60%, transparent) 6px 7px
  );
}

.grid-cell--selected {
  background: var(--warning-muted);
}

.grid-cell--anchor {
  background: var(--bg-surface);
  box-shadow: inset 0 0 0 2px var(--warning);
}

.grid-text {
  display: block;
  overflow: hidden;
  padding: 8px 10px;
  text-overflow: ellipsis;
  white-space: pre-line;
}

.grid-input {
  display: block;
  width: 100%;
  min-height: 36px;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 0;
  background: transparent;
  color: var(--text);
  field-sizing: content;
  font: inherit;
  resize: none;
}

/* The selected cell stays highlighted even after focus leaves the editor. */
.grid-input:focus-visible {
  outline: 2px solid var(--accent-text);
  outline-offset: -3px;
}

.grid-empty {
  display: flex;
  max-width: 420px;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 22px 24px;
  border: 1.5px dashed var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.55;
}

.grid-empty p {
  margin: 0;
}

.grid-empty-title {
  color: var(--text);
  font-size: 15px;
  font-weight: 600;
}

.bench-hint,
.bench-error {
  max-width: 560px;
  margin: 10px 0 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.5;
}

.bench-error {
  color: var(--error);
}

/* The actions, docked where the bar of a block docks. */
.bench-bar {
  position: absolute;
  bottom: 22px;
  left: 50%;
  z-index: 5;
  display: flex;
  max-width: calc(100% - 32px);
  align-items: center;
  gap: 2px;
  padding: 5px;
  border-radius: var(--radius-lg);
  transform: translateX(-50%);
  white-space: nowrap;
}

.bar-selection {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px 0 9px;
  color: var(--glass-text);
  font-size: 13px;
  font-weight: 600;
}

.bar-dot {
  width: 8px;
  height: 8px;
  border-radius: 2px;
}

.bench-bar [aria-pressed='true'] {
  background: var(--glass-on);
  color: var(--glass-on-text);
}

@media (max-width: 900px) {
  .bench-columns {
    flex-direction: column;
    gap: 24px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .crop-mark {
    transition: none;
  }
}
</style>
