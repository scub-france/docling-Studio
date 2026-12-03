<template>
  <section class="edit-panel" :class="{ 'edit-panel--closed': !open }" data-e2e="editor-edit-panel">
    <button
      type="button"
      class="drawer-toggle edit-panel-toggle"
      :aria-expanded="open"
      :aria-label="t('parse.propertiesTitle')"
      :title="t('parse.propertiesTitle')"
      data-e2e="editor-properties-toggle"
      @click="emit('toggle')"
    >
      {{ open ? '›' : '‹' }}
    </button>
    <button
      v-if="!open"
      type="button"
      class="collapsed-rail-label"
      tabindex="-1"
      aria-hidden="true"
      @click="emit('toggle')"
    >
      {{ t('parse.propertiesTitle') }}
    </button>
    <div v-show="open" class="edit-panel-body" data-e2e="editor-edit-panel-body">
      <div v-if="!element" class="empty">{{ t('analysisEditor.selectElement') }}</div>
      <template v-else>
        <div class="panel-heading">
          <span class="eyebrow">{{ element.type }}</span>
          <span class="ref">{{ element.selfRef }}</span>
        </div>
        <label v-if="element.editable" class="field">
          <span>{{ t('analysisEditor.text') }}</span>
          <textarea v-model="draft" data-e2e="analysis-editor-text" rows="8" @input="commitText" />
        </label>
        <button
          v-if="element.supportedOperations.includes('deleteElement')"
          type="button"
          class="delete-button"
          data-e2e="analysis-editor-delete"
          @click="emit('deleteElement')"
        >
          {{ t('analysisEditor.deleteElement') }}
        </button>
        <label v-if="element.supportedOperations.includes('setHeadingLevel')" class="field">
          <span>{{ t('analysisEditor.headingLevel') }}</span>
          <select
            data-e2e="analysis-editor-heading-level"
            :value="element.headingLevel ?? 1"
            @change="changeLevel"
          >
            <option value="-1">{{ t('analysisEditor.bodyText') }}</option>
            <option value="0">{{ t('analysisEditor.titleText') }}</option>
            <option v-for="level in 6" :key="level" :value="level">{{ level }}</option>
          </select>
        </label>
        <p v-if="!element.editable" class="muted">{{ element.nonEditableReason }}</p>
        <div v-if="element.provenance.length" class="provenance">
          <span
            v-for="source in element.provenance"
            :key="`${source.page}-${source.bbox.join(',')}`"
          >
            p{{ source.page }}: {{ source.bbox.map((value) => Math.round(value)).join(', ') }}
          </span>
        </div>
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import type { EditorElement } from '../types'
import { useI18n } from '../../../shared/i18n'

const props = withDefaults(defineProps<{ element: EditorElement | null; open?: boolean }>(), {
  open: true,
})
const { t } = useI18n()
const emit = defineEmits<{
  replaceText: [text: string]
  headingLevel: [level: number]
  deleteElement: []
  toggle: []
}>()
const draft = ref('')
watch(
  () => props.element,
  (element) => {
    draft.value = element?.text ?? ''
  },
  { immediate: true },
)
function commitText(event: Event): void {
  const text = (event.target as HTMLTextAreaElement).value
  if (props.element?.editable && text !== (props.element.text ?? '')) emit('replaceText', text)
}
function changeLevel(event: Event): void {
  emit('headingLevel', Number((event.target as HTMLSelectElement).value))
}
</script>

<style scoped>
.edit-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}
.edit-panel--closed {
  align-items: center;
}
.drawer-toggle {
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  margin: 10px 10px 4px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  cursor: pointer;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  font-size: 16px;
}
.drawer-toggle:hover {
  color: var(--accent);
  border-color: var(--accent);
}
.edit-panel--closed .drawer-toggle {
  margin: 10px 0 4px;
}
.collapsed-rail-label {
  writing-mode: vertical-rl;
  text-orientation: mixed;
  align-self: center;
  margin-top: 10px;
  padding: 6px 2px;
  background: none;
  border: none;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.04em;
  cursor: pointer;
  transition: color var(--transition);
}
.collapsed-rail-label:hover {
  color: var(--accent);
}
.edit-panel-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 6px 16px 16px;
}
.empty,
.muted {
  color: var(--text-muted);
  font-size: 12px;
}
.panel-heading {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 18px;
}
.eyebrow {
  color: var(--accent);
  font:
    11px 'IBM Plex Mono',
    monospace;
  text-transform: uppercase;
}
.ref {
  color: var(--text-muted);
  font:
    10px 'IBM Plex Mono',
    monospace;
  overflow-wrap: anywhere;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 14px;
  color: var(--text-secondary);
  font-size: 12px;
}
textarea,
select {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text);
  padding: 8px;
  font: inherit;
}
textarea {
  resize: vertical;
  line-height: 1.45;
}
.provenance {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: var(--text-muted);
  font:
    10px 'IBM Plex Mono',
    monospace;
}
.delete-button {
  margin-top: 4px;
  padding: 7px 10px;
  border: 1px solid var(--error);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--error);
  cursor: pointer;
  font: inherit;
}
</style>
