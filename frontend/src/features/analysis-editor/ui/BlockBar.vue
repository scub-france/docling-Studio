<template>
  <div class="block-bar-layer" @keydown.esc="onEscape">
    <div
      class="block-bar"
      role="toolbar"
      :aria-label="t('analysisEditor.blockActions')"
      :style="barStyle"
      data-e2e="analysis-editor-block-bar"
    >
      <template v-if="multiIds.length">
        <span class="bar-title" data-e2e="analysis-editor-selection-count">{{
          t('analysisEditor.selectedCount', { n: multiIds.length })
        }}</span>
        <span class="bar-sep" aria-hidden="true" />
        <button
          v-if="store.mergeAllowed"
          type="button"
          class="bar-button"
          data-e2e="analysis-editor-merge"
          @click="store.mergeSelected()"
        >
          <svg v-bind="icon" aria-hidden="true">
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
          class="bar-button bar-button--danger"
          data-e2e="analysis-editor-delete-range"
          @click="store.queueDeleteElements([...multiIds])"
        >
          <svg v-bind="icon" aria-hidden="true"><path :d="trashPath" /></svg>
          <span>{{ t('analysisEditor.deleteSelected', { n: multiIds.length }) }}</span>
        </button>
        <span class="bar-sep" aria-hidden="true" />
      </template>
      <template v-else-if="element">
        <span v-if="canSetLevel" class="level-select">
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
        <span class="bar-sep" aria-hidden="true" />
        <button
          v-if="canEditText"
          ref="editTextButton"
          type="button"
          class="bar-button"
          :class="{ 'bar-button--on': open === 'text' }"
          data-e2e="analysis-editor-edit-text"
          :aria-expanded="open === 'text'"
          @click="toggle('text')"
        >
          <svg v-bind="icon" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z" /></svg>
          <span>{{ t('analysisEditor.editText') }}</span>
        </button>
        <button
          v-if="canMove"
          type="button"
          class="bar-button"
          data-e2e="analysis-editor-choose-move"
          @click="emit('move')"
        >
          <svg v-bind="icon" aria-hidden="true">
            <path d="M7 4v16" />
            <path d="M4 7l3-3 3 3" />
            <path d="M17 20V4" />
            <path d="M14 17l3 3 3-3" />
          </svg>
          <span>{{ t('analysisEditor.move') }}</span>
        </button>
        <button
          v-if="canDelete"
          type="button"
          class="bar-icon bar-button--danger"
          data-e2e="analysis-editor-delete"
          :aria-label="deleteLabel"
          :title="deleteLabel"
          @click="deleteElement"
        >
          <svg v-bind="icon" aria-hidden="true"><path :d="trashPath" /></svg>
        </button>
        <span class="bar-sep" aria-hidden="true" />
        <button
          type="button"
          class="bar-icon"
          :class="{ 'bar-button--on': open === 'details' }"
          data-e2e="analysis-editor-details"
          :aria-label="t('analysisEditor.details')"
          :title="t('analysisEditor.details')"
          :aria-expanded="open === 'details'"
          @click="toggle('details')"
        >
          <svg v-bind="icon" aria-hidden="true">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 11v5" />
            <path d="M12 8h.01" />
          </svg>
        </button>
      </template>
      <button
        type="button"
        class="bar-icon"
        data-e2e="analysis-editor-clear-selection"
        :aria-label="t('analysisEditor.clearSelection')"
        :title="t('analysisEditor.clearSelection')"
        @click="emit('clear')"
      >
        <svg v-bind="icon" aria-hidden="true">
          <path d="M6 6l12 12" />
          <path d="M18 6L6 18" />
        </svg>
      </button>
    </div>

    <div
      v-if="open === 'text' && element"
      class="popover popover--text"
      role="group"
      :aria-label="t('analysisEditor.editText')"
      :style="popoverStyle"
    >
      <label :for="textId" class="popover-label">{{ t('analysisEditor.text') }}</label>
      <textarea
        :id="textId"
        ref="textArea"
        v-model="draft"
        data-e2e="analysis-editor-text"
        rows="4"
        @input="commitText"
        @focus="editing = true"
        @blur="editing = false"
      />
      <div class="popover-foot">
        <button type="button" class="popover-button" @click="close">
          {{ t('analysisEditor.done') }}
        </button>
      </div>
    </div>

    <div
      v-if="open === 'details' && element"
      class="popover popover--details"
      role="group"
      :aria-label="t('analysisEditor.details')"
      :style="popoverStyle"
      data-e2e="analysis-editor-details-panel"
    >
      <dl>
        <dt>{{ t('analysisEditor.detailsRef') }}</dt>
        <dd>{{ element.selfRef }}</dd>
        <dt>{{ t('analysisEditor.detailsType') }}</dt>
        <dd>{{ element.type }}</dd>
        <dt>{{ t('analysisEditor.detailsPage') }}</dt>
        <dd>
          <span v-if="!element.provenance.length">{{ t('analysisEditor.noPageBox') }}</span>
          <span
            v-for="source in element.provenance"
            :key="`${source.page}-${source.bbox.join(',')}`"
            class="details-line"
            >p{{ source.page }} ·
            {{ source.bbox.map((value) => Math.round(value)).join(', ') }}</span
          >
        </dd>
        <template v-if="orderNumber !== undefined">
          <dt>{{ t('analysisEditor.detailsOrder') }}</dt>
          <dd>#{{ orderNumber }}</dd>
        </template>
      </dl>
      <p v-if="element.nonEditableReason" class="details-note">{{ element.nonEditableReason }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The bar of the selected block: its actions, and the popover that edits its
 * text or shows its details. On the page it sits just above the block (see
 * `placeBlockBar`); with no block to attach to, the parent docks it.
 */
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { getElementColor } from '../../../shared/elementColors'
import type { BarPlacement } from '../editorView'
import { useAnalysisEditorStore } from '../store'
import { useElementLabels } from './elementLabels'

const props = defineProps<{
  /** Where the bar goes on the page; null when the parent docks it. */
  placement: BarPlacement | null
  /** Reading-order number of the selected element, when shown on a page. */
  orderNumber?: number
}>()

const emit = defineEmits<{ move: []; clear: [] }>()

const store = useAnalysisEditorStore()
const { t } = useI18n()
const { typeLabel } = useElementLabels()
const textId = useId()
const open = ref<'text' | 'details' | null>(null)
const draft = ref('')
const editing = ref(false)
const textArea = ref<HTMLTextAreaElement | null>(null)
const editTextButton = ref<HTMLButtonElement | null>(null)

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
const trashPath = 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3'

const multiIds = computed(() => (store.mergeSelection.length >= 2 ? store.mergeSelection : []))
const element = computed(() => (multiIds.value.length ? null : store.selectedElement))
const operations = computed(() => element.value?.supportedOperations ?? [])
const canSetLevel = computed(() => operations.value.includes('setHeadingLevel'))
const canEditText = computed(
  () => Boolean(element.value?.editable) && operations.value.includes('replaceText'),
)
const canMove = computed(() => operations.value.includes('moveElement'))
const canDelete = computed(() => operations.value.includes('deleteElement'))
const typeColor = computed(() => getElementColor(element.value?.type ?? ''))

const descendantCount = computed(() => {
  const byId = new Map(store.elements.map((item) => [item.id, item]))
  let count = 0
  const visit = (id: string): void => {
    byId.get(id)?.children.forEach((child) => {
      count += 1
      visit(child)
    })
  }
  if (element.value) visit(element.value.id)
  return count
})
const deleteLabel = computed(() =>
  descendantCount.value
    ? t('analysisEditor.deleteSection', { n: descendantCount.value })
    : t('analysisEditor.deleteElement'),
)

/** Left or right edge of the bar and its popover, from the placement. */
function horizontal(placement: BarPlacement): Record<string, string> {
  return placement.right !== undefined
    ? { right: `${placement.right}px` }
    : { left: `${placement.left ?? 0}px` }
}
const barStyle = computed((): Record<string, string> => {
  const placement = props.placement
  if (!placement) return {}
  return { position: 'absolute', top: `${placement.top}px`, ...horizontal(placement) }
})
const popoverStyle = computed((): Record<string, string> => {
  const placement = props.placement
  if (!placement) return { top: '46px', left: '0' }
  return { top: `${placement.popoverTop}px`, ...horizontal(placement) }
})

watch(
  () => (multiIds.value.length ? multiIds.value.join('|') : (element.value?.id ?? '')),
  () => {
    open.value = null
  },
)
watch(
  () => element.value?.id,
  () => {
    draft.value = element.value?.text ?? ''
  },
  { immediate: true },
)
// A preview, undo or redo changes the text; the field follows unless it is being typed in.
watch(
  () => element.value?.text,
  (text) => {
    if (!editing.value) draft.value = text ?? ''
  },
)

function toggle(name: 'text' | 'details'): void {
  open.value = open.value === name ? null : name
  if (open.value === 'text') void nextTick(() => textArea.value?.focus())
}

function close(): void {
  const wasText = open.value === 'text'
  open.value = null
  if (wasText) void nextTick(() => editTextButton.value?.focus())
}

function onEscape(event: KeyboardEvent): void {
  if (!open.value) return
  event.stopPropagation()
  close()
}

function commitText(): void {
  const current = element.value
  if (current?.editable && draft.value !== (current.text ?? '')) {
    store.queueReplaceText(current.id, draft.value)
  }
}

function changeLevel(event: Event): void {
  const current = element.value
  if (!current) return
  store.queueHeadingLevel(current.id, Number((event.target as HTMLSelectElement).value))
}

function deleteElement(): void {
  const current = element.value
  if (!current) return
  store.queueDelete(current.id)
  store.selectedElementId = null
}
</script>

<style scoped>
.block-bar {
  z-index: 5;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  height: 40px;
  box-sizing: border-box;
  padding: 0 4px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.14);
  color: var(--text);
  font-family: Inter, sans-serif;
  white-space: nowrap;
  animation: bar-in 140ms ease-out;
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
  gap: 6px;
  padding: 0 8px;
  font-size: 13px;
  font-weight: 600;
}
.bar-hint {
  max-width: 240px;
  overflow: hidden;
  padding: 0 8px;
  color: var(--text-secondary);
  font-size: 12px;
  text-overflow: ellipsis;
}
.bar-sep {
  width: 1px;
  height: 18px;
  margin: 0 4px;
  background: var(--border);
}
.type-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
.level-select {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding-left: 8px;
}
.level-select select {
  height: 30px;
  padding: 0 4px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.level-select select:hover {
  background: var(--bg-elevated);
}
.bar-button,
.bar-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 30px;
  padding: 0 8px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 100ms ease;
}
.bar-icon {
  width: 30px;
  padding: 0;
  color: var(--text-secondary);
}
.bar-button:hover,
.bar-icon:hover,
.bar-button--on {
  background: var(--bg-elevated);
}
.bar-button--danger,
.bar-icon.bar-button--danger {
  color: var(--error);
}
.bar-button:focus-visible,
.bar-icon:focus-visible,
.level-select select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.popover {
  position: absolute;
  z-index: 6;
  box-sizing: border-box;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg-surface);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.14);
  color: var(--text);
  font-family: Inter, sans-serif;
  animation: bar-in 140ms ease-out;
}
@media (prefers-reduced-motion: reduce) {
  .block-bar,
  .popover {
    animation: none;
  }
}
.popover--text {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: min(440px, 90vw);
}
.popover--details {
  width: 300px;
}
.popover-label {
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
}
.popover textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text);
  font: inherit;
  font-size: 13px;
  line-height: 1.5;
  resize: vertical;
}
.popover textarea:focus {
  outline: 2px solid var(--accent);
  outline-offset: 0;
}
.popover-foot {
  display: flex;
  justify-content: flex-end;
}
.popover-button {
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.popover dl {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: 6px 8px;
  align-items: baseline;
  margin: 0;
}
.popover dt {
  color: var(--text-secondary);
  font:
    500 10px 'IBM Plex Mono',
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.popover dd {
  margin: 0;
  overflow-wrap: anywhere;
  font:
    12px 'IBM Plex Mono',
    monospace;
}
.details-line {
  display: block;
}
.details-note {
  margin: 10px 0 0;
  color: var(--text-secondary);
  font-size: 12px;
}
</style>
