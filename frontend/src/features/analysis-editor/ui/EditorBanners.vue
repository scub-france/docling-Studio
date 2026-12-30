<template>
  <div v-if="hasBanner" class="editor-banners">
    <div v-if="previewError" class="banner banner--error" role="alert">
      {{ previewError }}
    </div>
    <div
      v-if="saveError"
      class="banner banner--error"
      data-e2e="analysis-editor-save-error"
      role="alert"
    >
      <span>{{ t('analysisEditor.saveRejected') }}</span>
      <span class="banner-detail">{{ saveError }}</span>
    </div>
    <div v-if="historyError" class="banner banner--error" role="alert">
      {{ historyError }}
    </div>
    <div
      v-if="refreshError"
      class="banner banner--warning"
      data-e2e="analysis-editor-refresh-error"
      role="alert"
    >
      <span class="banner-text">{{ t('analysisEditor.refreshFailed') }}</span>
      <button type="button" class="ui-btn ui-btn--sm" @click="emit('refresh')">
        {{ t('analysisEditor.conflictReload') }}
      </button>
    </div>
    <div v-if="conflict" class="banner banner--error" role="alert">
      <span class="banner-text">{{ t('analysisEditor.conflict') }}</span>
      <button type="button" class="ui-btn ui-btn--sm" @click="emit('reloadConflict')">
        {{ t('analysisEditor.conflictReload') }}
      </button>
      <button type="button" class="ui-btn ui-btn--sm" @click="emit('copyConflict')">
        {{ t('analysisEditor.conflictCopy') }}
      </button>
      <button type="button" class="ui-btn ui-btn--sm" @click="emit('discardConflict')">
        {{ t('analysisEditor.conflictDiscard') }}
      </button>
    </div>
    <div v-if="recoveredCount" class="banner" data-e2e="analysis-editor-recovered" role="status">
      <span class="banner-text">{{
        t('analysisEditor.recoveredDraft', { n: recoveredCount })
      }}</span>
      <button
        type="button"
        class="ui-btn ui-btn--sm"
        data-e2e="analysis-editor-restore-draft"
        @click="emit('restoreDraft')"
      >
        {{ t('analysisEditor.restoreDraft') }}
      </button>
      <button
        type="button"
        class="ui-btn ui-btn--sm"
        data-e2e="analysis-editor-discard-draft"
        @click="emit('discardDraft')"
      >
        {{ t('analysisEditor.discardDraft') }}
      </button>
    </div>
    <div v-if="chunksStale" class="banner banner--warning" role="status">
      {{ t('analysisEditor.chunksStale') }}
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The editor's notices, above the page, in display order: preview, save and
 * history errors, a saved state not read back, the save conflict, the recovered draft and the stale-chunks
 * warning. Nothing is rendered when there is nothing to say.
 */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'

const props = defineProps<{
  previewError: string | null
  /** A save the server refused for another reason than a conflict (e.g. a 422). */
  saveError: string | null
  historyError: string | null
  /** The edits are saved, but the saved state could not be read back. */
  refreshError: string | null
  /** The 409 message of a save that lost the race, if any. */
  conflict: string | null
  /** Number of unsaved commands found in session storage. */
  recoveredCount: number
  chunksStale: boolean
}>()

const emit = defineEmits<{
  refresh: []
  reloadConflict: []
  copyConflict: []
  discardConflict: []
  restoreDraft: []
  discardDraft: []
}>()

const { t } = useI18n()
const hasBanner = computed(() =>
  Boolean(
    props.previewError ||
    props.saveError ||
    props.historyError ||
    props.refreshError ||
    props.conflict ||
    props.recoveredCount ||
    props.chunksStale,
  ),
)
</script>

<style scoped>
.editor-banners {
  display: flex;
  flex: none;
  flex-direction: column;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}
/* A notice: a tinted strip led by a dot in its status color. */
.banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 20px;
  color: var(--text);
  font-size: 13px;
  animation: ui-pop 180ms var(--ease-out);
}
.banner::before {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--info);
  content: '';
}
.banner + .banner {
  border-top: 1px solid var(--border);
}
.banner--error {
  background: var(--error-muted);
}
.banner--error::before {
  background: var(--error);
}
.banner--warning {
  background: var(--warning-muted);
}
.banner--warning::before {
  background: var(--warning);
}
.banner-text {
  margin-right: 4px;
}
.banner-detail {
  overflow-wrap: anywhere;
  color: var(--text-secondary);
}
@media (prefers-reduced-motion: reduce) {
  .banner {
    animation: none;
  }
}
</style>
