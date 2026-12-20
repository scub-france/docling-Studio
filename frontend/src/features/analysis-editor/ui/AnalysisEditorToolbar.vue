<template>
  <div class="editor-toolbar" data-e2e="analysis-editor-toolbar">
    <output
      class="status-pill"
      :class="{
        'ui-sr-only': idle,
        'status-pill--pending': store.hasUnsavedChanges && !store.saving,
        'status-pill--saved': justSaved && !store.hasUnsavedChanges && !store.saving,
      }"
      aria-live="polite"
    >
      <template v-if="store.saving">
        <span class="status-dot" aria-hidden="true" />
        {{ t('analysisEditor.saving') }}
      </template>
      <span
        v-else-if="store.hasUnsavedChanges"
        class="status-line"
        data-e2e="analysis-editor-unsaved"
      >
        <span class="status-dot ui-pulse" aria-hidden="true" />
        {{
          pendingCount === 1
            ? t('analysisEditor.pendingOne')
            : t('analysisEditor.pendingMany', { n: pendingCount })
        }}
      </span>
      <span v-else-if="justSaved" class="status-line" data-e2e="analysis-editor-saved">
        <svg class="ui-icon ui-icon--13 saved-check" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M5 12l5 5 9-10" />
        </svg>
        {{ t('analysisEditor.savedShort') }}
      </span>
    </output>
    <button
      v-if="canEdit"
      type="button"
      class="ui-btn ui-btn--ghost ui-btn--icon"
      data-e2e="analysis-editor-undo"
      :disabled="!store.canUndo"
      :aria-label="t('analysisEditor.undo')"
      :title="t('analysisEditor.undoHint')"
      @click="undo"
    >
      <svg class="ui-icon ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M9 14L4 9l5-5" />
        <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
      </svg>
    </button>
    <button
      v-if="canEdit"
      type="button"
      class="ui-btn ui-btn--ghost ui-btn--icon"
      data-e2e="analysis-editor-redo"
      :disabled="!store.canRedo"
      :aria-label="t('analysisEditor.redo')"
      :title="t('analysisEditor.redoHint')"
      @click="redo"
    >
      <svg class="ui-icon ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M15 14l5-5-5-5" />
        <path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" />
      </svg>
    </button>
    <button
      type="button"
      class="ui-btn history-button"
      data-e2e="analysis-editor-history"
      :aria-expanded="historyOpen"
      @click="emit('toggle-history')"
    >
      <svg class="ui-icon ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </svg>
      <span>{{ t('analysisEditor.historyTitle') }}</span>
      <span v-if="store.history.length" class="history-count">{{ store.history.length }}</span>
    </button>
    <slot />
    <template v-if="canEdit && (store.hasUnsavedChanges || store.saving)">
      <button
        type="button"
        class="ui-btn"
        data-e2e="analysis-editor-discard"
        :disabled="store.saving"
        @click="discard"
      >
        {{ t('analysisEditor.discard') }}
      </button>
      <button
        type="button"
        class="ui-btn ui-btn--primary"
        data-e2e="analysis-editor-save"
        :disabled="store.saving"
        @click="save"
      >
        {{ store.saving ? t('analysisEditor.saving') : t('analysisEditor.save') }}
      </button>
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * The editing actions in the analysis header: undo and redo, history, and,
 * only while there is something to save, the status pill, Discard and Save,
 * the one orange button. With nothing pending the header reads as that of a
 * viewer: no "nothing to save" pill, no greyed-out Save. The default slot
 * holds the page's own action (download), after history.
 */
import { computed, onBeforeUnmount, ref } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useI18n } from '../../../shared/i18n'
import { useAnalysisEditorStore } from '../store'

const props = withDefaults(
  defineProps<{
    historyOpen: boolean
    canEdit?: boolean
  }>(),
  { canEdit: undefined },
)
const emit = defineEmits<{ 'toggle-history': []; saved: []; discard: [] }>()

const authStore = useAuthStore()
const store = useAnalysisEditorStore()
const { t } = useI18n()
const canEdit = computed(() => props.canEdit ?? authStore.can('document:write'))
const justSaved = ref(false)
let savedTimer: ReturnType<typeof setTimeout> | null = null
const pendingCount = computed(() => store.pendingCommands.length)
/** Nothing pending, nothing being saved, nothing just saved: the pill has nothing to say. */
const idle = computed(() => !store.saving && !store.hasUnsavedChanges && !justSaved.value)
function undo(): void {
  if (!canEdit.value) return
  void store.undo()
}
function redo(): void {
  if (!canEdit.value) return
  void store.redo()
}
async function save(): Promise<void> {
  if (!canEdit.value) return
  await store.save()
  if (store.saveError || store.conflict) return
  justSaved.value = true
  if (savedTimer) clearTimeout(savedTimer)
  savedTimer = setTimeout(() => (justSaved.value = false), 4000)
  emit('saved')
}

function discard(): void {
  if (!canEdit.value) return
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
/* The state of the draft: a pill, amber with a breathing dot while edits wait. */
.status-pill {
  display: inline-flex;
  height: 30px;
  box-sizing: border-box;
  align-items: center;
  gap: 8px;
  margin-right: 4px;
  padding: 0 12px;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  transition:
    background-color var(--transition),
    color var(--transition);
}
.status-pill--pending {
  background: var(--highlight-muted);
  color: var(--highlight-text);
}
.status-pill--saved {
  background: var(--success-muted);
  color: var(--success);
}
.status-line {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.saved-check {
  stroke-width: 2.5;
}
.status-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--text-faint);
}
.status-pill--pending .status-dot {
  background: var(--chunk-highlight);
}
.history-button[aria-expanded='true'] {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}
.history-count {
  color: var(--text-muted);
  font: 12px var(--font-mono);
}
@media (prefers-reduced-motion: reduce) {
  .status-pill {
    transition: none;
  }
}
</style>
