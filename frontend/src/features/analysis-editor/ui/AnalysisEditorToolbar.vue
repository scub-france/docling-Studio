<template>
  <div class="editor-toolbar" data-e2e="analysis-editor-toolbar">
    <output class="editor-status" aria-live="polite">
      <template v-if="store.saving">{{ t('analysisEditor.saving') }}</template>
      <span
        v-else-if="store.hasUnsavedChanges"
        class="status-line"
        data-e2e="analysis-editor-unsaved"
      >
        <span class="status-dot" aria-hidden="true" />
        {{
          pendingCount === 1
            ? t('analysisEditor.pendingOne')
            : t('analysisEditor.pendingMany', { n: pendingCount })
        }}
      </span>
      <span v-else-if="justSaved" class="status-line" data-e2e="analysis-editor-saved">
        <svg
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          class="status-check"
          aria-hidden="true"
        >
          <path d="M5 12l5 5 9-10" />
        </svg>
        {{ t('analysisEditor.savedShort') }}
      </span>
      <span v-else class="status-quiet">{{ t('analysisEditor.noPending') }}</span>
    </output>
    <button
      type="button"
      class="icon-button"
      data-e2e="analysis-editor-undo"
      :disabled="!store.canUndo"
      :aria-label="t('analysisEditor.undo')"
      :title="t('analysisEditor.undoHint')"
      @click="store.undo()"
    >
      <svg v-bind="icon" aria-hidden="true">
        <path d="M9 14L4 9l5-5" />
        <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
      </svg>
    </button>
    <button
      type="button"
      class="icon-button"
      data-e2e="analysis-editor-redo"
      :disabled="!store.canRedo"
      :aria-label="t('analysisEditor.redo')"
      :title="t('analysisEditor.redoHint')"
      @click="store.redo()"
    >
      <svg v-bind="icon" aria-hidden="true">
        <path d="M15 14l5-5-5-5" />
        <path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" />
      </svg>
    </button>
    <span class="toolbar-sep" aria-hidden="true" />
    <button
      type="button"
      class="tool-button"
      data-e2e="analysis-editor-history"
      :aria-expanded="historyOpen"
      :class="{ 'tool-button--on': historyOpen }"
      @click="emit('toggle-history')"
    >
      <svg v-bind="icon" width="14" height="14" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </svg>
      <span>{{ t('analysisEditor.historyTitle') }}</span>
      <span v-if="store.history.length" class="tool-count">{{ store.history.length }}</span>
    </button>
    <slot />
    <span class="toolbar-sep" aria-hidden="true" />
    <button
      type="button"
      class="discard-button"
      data-e2e="analysis-editor-discard"
      :disabled="!store.hasUnsavedChanges"
      @click="discard"
    >
      {{ t('analysisEditor.discard') }}
    </button>
    <button
      type="button"
      class="save-button"
      data-e2e="analysis-editor-save"
      :disabled="!store.hasUnsavedChanges || store.saving"
      @click="save"
    >
      {{ store.saving ? t('analysisEditor.saving') : t('analysisEditor.save') }}
    </button>
  </div>
</template>

<script setup lang="ts">
/**
 * The editor's actions in the analysis header: status, undo and redo, history,
 * then discard and save. The default slot holds the page's own view actions
 * (download, inspect), between history and the save group.
 */
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { useAnalysisEditorStore } from '../store'

defineProps<{ historyOpen: boolean }>()
const emit = defineEmits<{ 'toggle-history': []; saved: []; discard: [] }>()

const store = useAnalysisEditorStore()
const { t } = useI18n()
const justSaved = ref(false)
let savedTimer: ReturnType<typeof setTimeout> | null = null
const pendingCount = computed(() => store.pendingCommands.length)
const icon = {
  width: 16,
  height: 16,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  'stroke-width': 2,
  'stroke-linecap': 'round',
  'stroke-linejoin': 'round',
} as const

async function save(): Promise<void> {
  await store.save()
  if (store.saveError || store.conflict) return
  justSaved.value = true
  if (savedTimer) clearTimeout(savedTimer)
  savedTimer = setTimeout(() => (justSaved.value = false), 4000)
  emit('saved')
}

function discard(): void {
  store.discard()
  justSaved.value = false
  emit('discard')
}

onBeforeUnmount(() => {
  if (savedTimer) clearTimeout(savedTimer)
})
</script>

<style scoped>
.editor-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}
.editor-status {
  display: inline-flex;
  align-items: center;
  margin-right: 4px;
  color: var(--text);
  font-size: 13px;
  white-space: nowrap;
}
.status-line {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--chunk-highlight);
}
.status-check {
  color: var(--success);
}
.status-quiet {
  color: var(--text-secondary);
}
.icon-button {
  display: inline-flex;
  width: 28px;
  height: 28px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.icon-button:hover:not(:disabled) {
  background: var(--bg-elevated);
  color: var(--text);
}
.toolbar-sep {
  width: 1px;
  height: 18px;
  margin: 0 4px;
  background: var(--border);
}
.tool-button {
  display: inline-flex;
  height: 28px;
  box-sizing: border-box;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
}
.tool-button:hover {
  border-color: var(--accent);
  color: var(--text);
}
.tool-button--on {
  border-color: var(--accent);
  background: var(--accent-muted);
  color: var(--text);
}
.tool-count {
  color: var(--text-secondary);
  font:
    11px 'IBM Plex Mono',
    monospace;
}
.discard-button {
  height: 28px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
}
.discard-button:hover:not(:disabled) {
  background: var(--bg-elevated);
  color: var(--text);
}
.save-button {
  height: 28px;
  padding: 0 14px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: var(--on-bright);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
}
.save-button:hover:not(:disabled) {
  background: var(--accent-hover);
}
.save-button:disabled {
  border-color: var(--border);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  cursor: default;
}
.icon-button:disabled,
.discard-button:disabled {
  opacity: 0.45;
  cursor: default;
}
.icon-button:focus-visible,
.tool-button:focus-visible,
.discard-button:focus-visible,
.save-button:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
</style>
