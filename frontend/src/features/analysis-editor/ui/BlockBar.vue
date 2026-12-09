<template>
  <div class="block-bar-layer" @keydown.esc="onEscape">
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
          class="ui-glass__btn ui-glass__btn--danger"
          data-e2e="analysis-editor-delete-range"
          @click="store.queueDeleteElements([...multiIds])"
        >
          <svg v-bind="icon" aria-hidden="true"><path :d="trashPath" /></svg>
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
          v-if="!element.editable"
          class="bar-hint"
          :title="t('analysisEditor.notEditableHint')"
          data-e2e="analysis-editor-not-editable"
          >{{ t('analysisEditor.notEditable') }}</span
        >
        <template v-if="canEditText && view !== 'twin'">
          <span class="ui-glass__sep" aria-hidden="true" />
          <button
            type="button"
            class="ui-glass__btn"
            :class="{ 'bar-on': panel === 'text' }"
            data-e2e="analysis-editor-edit-text"
            :aria-expanded="panel === 'text'"
            @click="toggle('text')"
          >
            <svg v-bind="icon" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z" /></svg>
            <span>{{ t('analysisEditor.editText') }}</span>
          </button>
        </template>
        <template v-if="readingLine">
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
            <svg v-bind="icon" aria-hidden="true">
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
            <svg v-bind="icon" aria-hidden="true">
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
          <svg v-bind="icon" aria-hidden="true"><path :d="trashPath" /></svg>
        </button>
        <button
          type="button"
          class="ui-glass__btn ui-glass__btn--icon"
          :class="{ 'bar-on': panel === 'details' }"
          data-e2e="analysis-editor-details"
          :aria-label="t('analysisEditor.details')"
          :title="t('analysisEditor.details')"
          :aria-expanded="panel === 'details'"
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
        class="ui-glass__btn ui-glass__btn--icon"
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
      v-if="panel === 'text' && element && canEditText && view !== 'twin'"
      class="text-panel ui-pop"
      :class="`details--${popover.align}`"
      role="group"
      :aria-label="t('analysisEditor.textPanel')"
      :style="{ top: `${popover.offset}px` }"
      data-e2e="analysis-editor-text-panel"
    >
      <span class="text-panel-label">{{ t('analysisEditor.textPanel') }}</span>
      <div class="text-panel-field">
        <TwinField
          ref="field"
          :key="element.id"
          :text="element.text"
          :heading="false"
          @edit="(text) => emit('replace-text', text)"
        />
      </div>
      <div class="text-panel-foot">
        <button
          type="button"
          class="ui-btn ui-btn--sm"
          data-e2e="analysis-editor-text-done"
          @click="panel = null"
        >
          {{ t('analysisEditor.textDone') }}
        </button>
      </div>
    </div>

    <div
      v-if="panel === 'details' && element"
      class="details ui-pop"
      :class="`details--${popover.align}`"
      role="group"
      :aria-label="t('analysisEditor.details')"
      :style="{ top: `${popover.offset}px` }"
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
        <template v-if="rank !== undefined">
          <dt>{{ t('analysisEditor.detailsOrder') }}</dt>
          <dd>#{{ rank }}</dd>
        </template>
      </dl>
      <p v-if="!element.editable" class="details-note">
        {{ t('analysisEditor.notEditableHint') }}
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The edit bar of the selected block, dark glass over the page. One element:
 * its type or heading level, Edit text, Read earlier and Read later while the
 * reading line shows, Delete, Details. Several: their count, Merge (or why
 * not), Delete. The scene places the bar; one panel at a time opens under the
 * block, at `popover`: the text of the block, typed in place and applied as
 * it is typed (Side by side has the row itself for that), or its details.
 * An element the editor cannot change says so instead of offering nothing.
 */
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from '../../../shared/i18n'
import type { MoveTarget } from '../readingMoves'
import { collectDescendants } from '../readingMoves'
import { useElementLabels } from '../scene/elementLabels'
import TwinField from '../scene/TwinField.vue'
import { overviewTint } from '../scene/sceneModel'
import type { SceneBarProps } from '../scene/types'
import { useAnalysisEditorStore } from '../store'

const props = defineProps<{
  view: SceneBarProps['view']
  readingLine: boolean
  popover: SceneBarProps['popover']
  /** Reading-order rank of the selected element, when it has a box. */
  rank: number | undefined
  /** Where Read earlier and Read later put the element; null where it cannot go. */
  moves: { earlier: MoveTarget | null; later: MoveTarget | null }
  /** The element whose text panel opens at once (Edit asked from the read view). */
  autoTextId?: string | null
}>()

const emit = defineEmits<{
  /** New text typed for the selected element. */
  'replace-text': [text: string]
  /** The panel asked by `autoTextId` is open: the request is spent. */
  'text-opened': []
  clear: []
}>()

const store = useAnalysisEditorStore()
const { t } = useI18n()
const { typeLabel } = useElementLabels()
/** The panel open under the block, if any. */
const panel = ref<'text' | 'details' | null>(null)
const field = ref<InstanceType<typeof TwinField> | null>(null)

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
const canDelete = computed(() => operations.value.includes('deleteElement'))
const typeColor = computed(() => overviewTint(element.value?.type ?? ''))

const deleteLabel = computed(() => {
  const byId = new Map(store.elements.map((item) => [item.id, item]))
  const count = element.value ? collectDescendants(byId, element.value.id).size : 0
  return count ? t('analysisEditor.deleteSection', { n: count }) : t('analysisEditor.deleteElement')
})

watch(
  () => (multiIds.value.length ? multiIds.value.join('|') : (element.value?.id ?? '')),
  () => {
    panel.value = null
  },
)

async function toggle(next: 'text' | 'details'): Promise<void> {
  panel.value = panel.value === next ? null : next
  if (panel.value !== 'text') return
  await nextTick()
  field.value?.focus()
}

// Edit asked from the read view: the text panel opens on that element, once.
watch(
  () => [props.autoTextId, element.value?.id, canEditText.value, props.view] as const,
  ([wanted, id, editable, view]) => {
    if (!wanted || wanted !== id) return
    emit('text-opened')
    if (editable && view !== 'twin' && panel.value !== 'text') void toggle('text')
  },
  { immediate: true },
)

function onEscape(event: KeyboardEvent): void {
  if (!panel.value) return
  event.stopPropagation()
  panel.value = null
}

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
.details {
  position: absolute;
  z-index: 6;
  width: 300px;
  box-sizing: border-box;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
  color: var(--text);
}
.details--left {
  left: 0;
}
.details--right {
  right: 0;
}
.details dl {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: 6px 8px;
  align-items: baseline;
  margin: 0;
}
.details dt {
  color: var(--text-muted);
  font:
    500 10px var(--font-mono),
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.details dd {
  margin: 0;
  overflow-wrap: anywhere;
  font:
    12px var(--font-mono),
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
/* The text of the block, typed under it: the page stays in sight. */
.text-panel {
  position: absolute;
  z-index: 6;
  display: flex;
  width: min(460px, 84vw);
  box-sizing: border-box;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
  color: var(--text);
  white-space: normal;
}
.text-panel-label {
  color: var(--text-muted);
  font:
    500 10px var(--font-mono),
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.text-panel-field {
  display: flex;
  max-height: 260px;
  overflow: auto;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  transition:
    border-color 120ms ease,
    box-shadow 120ms ease;
}
.text-panel-field:focus-within {
  border-color: var(--accent);
  box-shadow: var(--focus-ring);
}
.text-panel-foot {
  display: flex;
  justify-content: flex-end;
}
@media (prefers-reduced-motion: reduce) {
  .block-bar {
    animation: none;
  }
}
</style>
