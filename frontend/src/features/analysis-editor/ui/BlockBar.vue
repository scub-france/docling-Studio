<template>
  <div class="block-bar-layer">
    <div
      class="block-bar ui-glass"
      role="toolbar"
      :aria-label="t('analysisEditor.blockActions')"
      data-e2e="analysis-editor-block-bar"
    >
      <template v-if="multiIds.length">
        <span class="bar-title" data-e2e="analysis-editor-selection-count">{{
          t('analysisEditor.selectedCount', { n: multiIds.length })
        }}</span>
        <span class="ui-glass__sep" aria-hidden="true" />
        <button
          v-if="store.mergeAllowed"
          type="button"
          class="ui-glass__btn"
          data-e2e="analysis-editor-merge"
          @click="store.mergeSelected()"
        >
          <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 4v5a6 6 0 0 0 6 6" />
            <path d="M18 4v5a6 6 0 0 1-6 6v5" />
          </svg>
          <span>{{ t('analysisEditor.mergeSelected', { n: multiIds.length }) }}</span>
        </button>
        <span
          v-else-if="store.mergeValidationKey"
          class="bar-hint"
          :title="t(store.mergeValidationKey)"
          >{{ t(store.mergeValidationKey) }}</span
        >
        <button
          type="button"
          class="ui-glass__btn ui-glass__btn--danger"
          data-e2e="analysis-editor-delete-range"
          @click="store.queueDeleteElements([...multiIds])"
        >
          <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
            <path :d="trashPath" />
          </svg>
          <span>{{ t('analysisEditor.deleteSelected', { n: multiIds.length }) }}</span>
        </button>
        <span class="ui-glass__sep" aria-hidden="true" />
      </template>
      <template v-else-if="element">
        <span v-if="canSetLevel" class="bar-title bar-title--select">
          <span class="type-dot" :style="{ background: typeColor }" aria-hidden="true" />
          <select
            data-e2e="analysis-editor-heading-level"
            :aria-label="t('analysisEditor.headingLevel')"
            :value="element.headingLevel ?? 1"
            @change="changeLevel"
          >
            <option value="-1">{{ t('analysisEditor.bodyText') }}</option>
            <option value="0">{{ t('analysisEditor.titleText') }}</option>
            <option v-for="level in 6" :key="level" :value="level">
              {{ t('analysisEditor.headingN', { n: level }) }}
            </option>
          </select>
        </span>
        <span v-else class="bar-title">
          <span class="type-dot" :style="{ background: typeColor }" aria-hidden="true" />
          {{ typeLabel(element) }}
        </span>
        <span
          v-if="!element.editable && !canEditTable"
          class="bar-hint"
          :title="t('analysisEditor.notEditableHint')"
          data-e2e="analysis-editor-not-editable"
          >{{ t('analysisEditor.notEditable') }}</span
        >
        <template v-if="canViewTable">
          <span class="ui-glass__sep" aria-hidden="true" />
          <button
            type="button"
            class="ui-glass__btn"
            data-e2e="analysis-editor-view-table"
            @click="emit('view-table')"
          >
            <svg
              class="ui-icon ui-icon--15 ui-icon--regular"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" />
            </svg>
            <span>{{ t('analysisEditor.viewTable') }}</span>
          </button>
        </template>
        <!-- A table is corrected in its own view: its grid beside its crop (#461). -->
        <template v-if="canEditTable">
          <span class="ui-glass__sep" aria-hidden="true" />
          <button
            type="button"
            class="ui-glass__btn"
            data-e2e="analysis-editor-edit-table"
            @click="emit('edit-table')"
          >
            <svg
              class="ui-icon ui-icon--15 ui-icon--regular"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="M4 5h16v14H4zM4 10h16M4 15h16M10 5v14" />
            </svg>
            <span>{{ t('tableEditor.open') }}</span>
          </button>
        </template>
        <template v-if="canEditText && view !== 'twin'">
          <span class="ui-glass__sep" aria-hidden="true" />
          <button
            type="button"
            class="ui-glass__btn"
            data-e2e="analysis-editor-edit-text"
            :aria-expanded="panelOpen"
            @click="emit('edit-text')"
          >
            <svg
              class="ui-icon ui-icon--15 ui-icon--regular"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="M4 20h4L19 9l-4-4L4 16v4z" />
            </svg>
            <span>{{ t('analysisEditor.editText') }}</span>
          </button>
        </template>
        <template v-if="readingLine && canMove">
          <span class="ui-glass__sep" aria-hidden="true" />
          <button
            type="button"
            class="ui-glass__btn ui-glass__btn--icon bar-move"
            data-e2e="analysis-editor-move-earlier"
            :disabled="!moves.earlier"
            :aria-label="t('analysisEditor.readEarlier')"
            :title="t('analysisEditor.readEarlier')"
            @click="move(moves.earlier)"
          >
            <svg
              class="ui-icon ui-icon--15 ui-icon--regular"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="M12 19V5" />
              <path d="M6 11l6-6 6 6" />
            </svg>
          </button>
          <button
            type="button"
            class="ui-glass__btn ui-glass__btn--icon bar-move"
            data-e2e="analysis-editor-move-later"
            :disabled="!moves.later"
            :aria-label="t('analysisEditor.readLater')"
            :title="t('analysisEditor.readLater')"
            @click="move(moves.later)"
          >
            <svg
              class="ui-icon ui-icon--15 ui-icon--regular"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="M12 5v14" />
              <path d="M6 13l6 6 6-6" />
            </svg>
          </button>
        </template>
        <span class="ui-glass__sep" aria-hidden="true" />
        <button
          v-if="canDelete"
          type="button"
          class="ui-glass__btn ui-glass__btn--icon ui-glass__btn--danger"
          data-e2e="analysis-editor-delete"
          :aria-label="deleteLabel"
          :title="deleteLabel"
          @click="deleteElement"
        >
          <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
            <path :d="trashPath" />
          </svg>
        </button>
        <button
          type="button"
          class="ui-glass__btn ui-glass__btn--icon"
          :class="{ 'bar-on': panelOpen }"
          data-e2e="analysis-editor-details"
          :aria-label="t('analysisEditor.details')"
          :title="t('analysisEditor.details')"
          :aria-expanded="panelOpen"
          @click="emit('details')"
        >
          <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 11v5" />
            <path d="M12 8h.01" />
          </svg>
        </button>
      </template>
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--icon"
        data-e2e="analysis-editor-clear-selection"
        :aria-label="t('analysisEditor.clearSelection')"
        :title="t('analysisEditor.clearSelection')"
        @click="emit('clear')"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 6l12 12" />
          <path d="M18 6L6 18" />
        </svg>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The edit bar of the selected block, dark glass over the page. One element:
 * its type or heading level, Edit text, Read earlier and Read later while the
 * reading line shows, Delete, Details. Several: their count, Merge (or why
 * not), Delete. The scene docks the bar off the page. Edit text and Details
 * open nothing here: they ask for the block panel, a drawer beside the scene
 * (Side by side has the row itself for the text). An element the editor
 * cannot change says so instead of offering nothing.
 */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import type { MoveTarget } from '../readingMoves'
import { collectDescendants } from '../readingMoves'
import { useElementLabels } from '../scene/elementLabels'
import { overviewTint } from '../scene/sceneModel'
import type { SceneBarProps } from '../scene/types'
import { useAnalysisEditorStore } from '../store'

defineProps<{
  view: SceneBarProps['view']
  readingLine: boolean
  /** Reading-order rank of the selected element, when it has a box. */
  rank: number | undefined
  /** Where Read earlier and Read later put the element; null where it cannot go. */
  moves: { earlier: MoveTarget | null; later: MoveTarget | null }
  /** The block panel is open beside the scene. */
  panelOpen: boolean
  /** The selected element is a table with content: it can open at full size. */
  canViewTable: boolean
}>()

const emit = defineEmits<{
  /** Open the block panel, the cursor in the text. */
  'edit-text': []
  /** Open or close the block panel. */
  details: []
  'view-table': []
  /** Open the grid of the selected table, to correct it. */
  'edit-table': []
  clear: []
}>()

const store = useAnalysisEditorStore()
const { t } = useI18n()
const { typeLabel } = useElementLabels()

const trashPath = 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3'

const multiIds = computed(() => (store.mergeSelection.length >= 2 ? store.mergeSelection : []))
const element = computed(() => (multiIds.value.length ? null : store.selectedElement))
const operations = computed(() => element.value?.supportedOperations ?? [])
const canSetLevel = computed(() => operations.value.includes('setHeadingLevel'))
const canEditText = computed(
  () => Boolean(element.value?.editable) && operations.value.includes('replaceText'),
)
const canEditTable = computed(
  () => operations.value.includes('editTable') && Boolean(element.value?.table),
)
const canDelete = computed(() => operations.value.includes('deleteElement'))
/** An element that cannot move at all gets no arrows; one at an end of the line gets one greyed out. */
const canMove = computed(() => operations.value.includes('moveElement'))
const typeColor = computed(() => overviewTint(element.value?.type ?? ''))

const deleteLabel = computed(() => {
  const byId = new Map(store.elements.map((item) => [item.id, item]))
  const count = element.value ? collectDescendants(byId, element.value.id).size : 0
  return count ? t('analysisEditor.deleteSection', { n: count }) : t('analysisEditor.deleteElement')
})

function changeLevel(event: Event): void {
  const current = element.value
  if (!current) return
  store.queueHeadingLevel(current.id, Number((event.target as HTMLSelectElement).value))
}

function move(target: MoveTarget | null): void {
  const current = element.value
  if (!current || !target) return
  store.moveElement(current.id, target.targetElementId, target.placement)
}

function deleteElement(): void {
  const current = element.value
  if (!current) return
  store.queueDelete(current.id)
  store.selectedElementId = null
}
</script>

<style scoped>
.block-bar-layer {
  position: relative;
}
.block-bar {
  display: inline-flex;
  height: 42px;
  box-sizing: border-box;
  align-items: center;
  gap: 2px;
  padding: 0 6px;
  border-radius: var(--radius-lg);
  font-family: var(--font-sans);
  white-space: nowrap;
  animation: bar-in 160ms var(--ease-out);
}
@keyframes bar-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
}
.bar-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 0 8px;
  font-size: 13px;
  font-weight: 600;
}
.bar-title--select {
  padding-right: 0;
}
.bar-title select {
  height: 30px;
  padding: 0 4px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--glass-text);
  color-scheme: dark;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  transition: background-color 120ms ease;
}
.bar-title select:hover {
  background: var(--glass-hover);
}
.bar-title select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.type-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
.bar-hint {
  max-width: 240px;
  overflow: hidden;
  padding: 0 8px;
  color: var(--glass-muted);
  font-size: 12px;
  text-overflow: ellipsis;
}
.bar-move:not(:disabled) {
  color: var(--glass-text);
}
.bar-on {
  background: var(--glass-hover);
  color: var(--glass-text);
}
@media (prefers-reduced-motion: reduce) {
  .block-bar {
    animation: none;
  }
}
</style>
