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
        <template v-if="canEditText">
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
        <p v-else class="panel-note" data-e2e="analysis-editor-panel-not-editable">
          {{ t('analysisEditor.notEditableHint') }}
        </p>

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

<script setup lang="ts">
/**
 * The block panel: a drawer on the right of the scene, for the one selected
 * element. Its text, typed here and applied as it is typed, and its details.
 * It sits beside the page, never over it, and stays open from block to
 * block: click a block, type, click the next one. With nothing selected, or
 * several blocks, it says what to do. Prop-driven: it knows no store.
 */
import { computed, nextTick, ref, useId } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { useElementLabels } from '../scene/elementLabels'
import { overviewTint } from '../scene/sceneModel'
import TwinField from '../scene/TwinField.vue'
import type { EditorElement } from '../types'

const props = defineProps<{
  /** The single selected element; null with no selection or several. */
  element: EditorElement | null
  /** How many elements are selected. */
  selectedCount: number
  /** Rank of the element on the reading line, when it has a box. */
  rank: number | undefined
}>()

const emit = defineEmits<{
  /** New text typed for the element. */
  'replace-text': [text: string]
  close: []
}>()

const { t } = useI18n()
const { typeLabel } = useElementLabels()
const fieldId = useId()
const field = ref<InstanceType<typeof TwinField> | null>(null)

const canEditText = computed(
  () =>
    Boolean(props.element?.editable) &&
    Boolean(props.element?.supportedOperations.includes('replaceText')),
)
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
