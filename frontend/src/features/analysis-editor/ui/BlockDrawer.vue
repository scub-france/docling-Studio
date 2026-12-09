<template>
  <section
    class="editor-drawer editor-drawer--right"
    :aria-label="t('analysisEditor.blockPanel')"
    data-e2e="analysis-editor-text-panel"
  >
    <header class="drawer-head">
      <h2 class="ui-section-title">
        <template v-if="element">
          <span class="type-dot" :style="{ background: tint }" aria-hidden="true" />
          {{ typeLabel(element) }}
        </template>
        <template v-else>{{ t('analysisEditor.blockPanel') }}</template>
      </h2>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        data-e2e="analysis-editor-text-done"
        :aria-label="t('analysisEditor.blockPanelClose')"
        @click="emit('close')"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>
    <div class="drawer-body">
      <p v-if="!element" class="panel-note" data-e2e="analysis-editor-panel-empty">
        {{
          selectedCount > 1
            ? t('analysisEditor.blockPanelMany', { n: selectedCount })
            : t('analysisEditor.blockPanelEmpty')
        }}
      </p>
      <template v-else>
        <template v-if="editable">
          <label class="ui-label" :for="fieldId">{{ t('analysisEditor.textPanel') }}</label>
          <div class="panel-field">
            <TwinField
              :id="fieldId"
              ref="field"
              :key="element.id"
              :text="element.text"
              :heading="false"
              @edit="(text) => emit('replace-text', text)"
            />
          </div>
          <p class="panel-hint">{{ t('analysisEditor.textLive') }}</p>
        </template>
        <template v-else>
          <template v-if="element.text">
            <span class="ui-label">{{ t('analysisEditor.textPanel') }}</span>
            <p
              class="panel-text"
              :class="{ 'panel-text--source': isTable }"
              data-e2e="analysis-panel-text"
            >
              {{ element.text }}
            </p>
          </template>
          <p v-if="editing" class="panel-note" data-e2e="analysis-editor-panel-not-editable">
            {{ t('analysisEditor.notEditableHint') }}
          </p>
          <button
            v-else-if="canEdit"
            type="button"
            class="ui-btn ui-btn--sm panel-edit"
            data-e2e="analysis-panel-edit"
            @click="emit('edit')"
          >
            {{ t('analysisEditor.editText') }}
          </button>
        </template>

        <h3 class="ui-label panel-section">{{ t('analysisEditor.details') }}</h3>
        <dl class="panel-details" data-e2e="analysis-editor-details-panel">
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
              class="panel-line"
              >p{{ source.page }} ·
              {{ source.bbox.map((value) => Math.round(value)).join(', ') }}</span
            >
          </dd>
          <template v-if="rank !== undefined">
            <dt>{{ t('analysisEditor.detailsOrder') }}</dt>
            <dd>#{{ rank }}</dd>
          </template>
        </dl>
      </template>
    </div>
  </section>
</template>

<script lang="ts">
import type { EditorProvenance } from '../types'

/** What the panel shows of an element, whichever mode it comes from. */
export interface PanelElement {
  id: string
  selfRef: string
  type: string
  text: string | null
  headingLevel: number | null
  provenance: readonly EditorProvenance[]
}
</script>

<script setup lang="ts">
/**
 * The block panel: a drawer on the right of the scene, for the one selected
 * element, in read and in edit mode. Its text and its details; where the
 * text can be changed (`editable`), it is typed here and applied as it is
 * typed. In read mode the text is only shown, with Edit text when the editor
 * can take it. It sits beside the page, never over it, and stays open from
 * block to block: click a block, read or type, click the next one. With
 * nothing selected, or several blocks, it says what to do. Prop-driven: it
 * knows no store.
 */
import { computed, nextTick, ref, useId } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { useElementLabels } from '../scene/elementLabels'
import { overviewTint } from '../scene/sceneModel'
import TwinField from '../scene/TwinField.vue'

const props = defineProps<{
  /** The single selected element; null with no selection or several. */
  element: PanelElement | null
  /** Its text can be typed (edit mode, a text element). */
  editable: boolean
  /** Edit mode: an element that cannot be changed says so. */
  editing: boolean
  /** Read mode: the editor can take this element, so the panel offers to edit it. */
  canEdit: boolean
  /** How many elements are selected. */
  selectedCount: number
  /** Rank of the element on the reading line, when it has a box. */
  rank: number | undefined
}>()

const emit = defineEmits<{
  /** New text typed for the element. */
  'replace-text': [text: string]
  /** Edit text asked from the read view. */
  edit: []
  close: []
}>()

const { t } = useI18n()
const { typeLabel } = useElementLabels()
const fieldId = useId()
const field = ref<InstanceType<typeof TwinField> | null>(null)

const isTable = computed(() => ['table', 'document_index'].includes(props.element?.type ?? ''))
const tint = computed(() => overviewTint(props.element?.type ?? ''))

defineExpose({
  /** Put the cursor in the text, once the field of the current element is drawn. */
  async focusText(): Promise<void> {
    await nextTick()
    field.value?.focus()
  },
})
</script>

<style scoped>
.editor-drawer {
  position: relative;
  z-index: 8;
  display: flex;
  flex: none;
  width: 340px;
  max-width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  background: var(--bg-surface);
}
.editor-drawer--right {
  border-left: 1px solid var(--border);
}
/* Narrow screens: the drawer covers the page instead of squeezing it. */
@media (max-width: 960px) {
  .editor-drawer--right {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    box-shadow: var(--shadow-lg);
  }
}
.drawer-head {
  display: flex;
  height: 48px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: space-between;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
}
.drawer-head h2 {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}
.type-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
.drawer-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 16px 18px 18px;
}
.panel-note {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}
.panel-field {
  display: flex;
  margin-top: 6px;
  padding: 9px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  transition:
    border-color 120ms ease,
    box-shadow 120ms ease;
}
.panel-field:focus-within {
  border-color: var(--accent);
  box-shadow: var(--focus-ring);
}
/* The text as read, when it is not typed here. A table reads as its source. */
.panel-text {
  max-height: 320px;
  margin: 6px 0 0;
  overflow: auto;
  padding: 9px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text);
  font-size: 13.5px;
  line-height: 21px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.panel-text--source {
  font:
    12px/19px var(--font-mono),
    monospace;
  white-space: pre;
  overflow-wrap: normal;
}
.panel-text + .panel-note,
.panel-edit {
  margin-top: 10px;
}
.panel-hint {
  margin: 8px 0 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.45;
}
.panel-section {
  margin: 22px 0 8px;
}
.panel-details {
  display: grid;
  grid-template-columns: 84px minmax(0, 1fr);
  gap: 7px 8px;
  align-items: baseline;
  margin: 0;
}
.panel-details dt {
  color: var(--text-muted);
  font-size: 12px;
}
.panel-details dd {
  margin: 0;
  overflow-wrap: anywhere;
  color: var(--text);
  font:
    12px var(--font-mono),
    monospace;
}
.panel-line {
  display: block;
}
@media (prefers-reduced-motion: reduce) {
  .panel-field {
    transition: none;
  }
}
</style>
