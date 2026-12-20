<template>
  <span v-if="canImport" class="analysis-import">
    <input ref="fileInput" type="file" accept=".json,application/json" hidden @change="onSelect" />
    <button
      class="ui-btn ui-btn--sm analysis-import-button"
      type="button"
      :disabled="importing"
      :class="{ 'ui-btn--icon ui-btn--ghost': iconOnly }"
      :title="t('analysisImport.button')"
      :aria-label="t('analysisImport.button')"
      @click="openPicker"
    >
      <svg v-if="iconOnly" class="ui-icon ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M5 12V5h7M8.5 8.5 12 5l3.5 3.5M12 5v10" />
        <circle cx="16.5" cy="16.5" r="4" />
        <path d="m19.5 19.5 2.5 2.5" />
      </svg>
      <template v-else>{{
        importing ? t('analysisImport.importing') : t('analysisImport.button')
      }}</template>
    </button>
    <span v-if="error" class="analysis-import-error" role="alert">{{ error }}</span>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useFilePicker } from '@/shared/composables/useFilePicker'
import { useAnalysisImport } from '../useAnalysisImport'
import { useI18n } from '@/shared/i18n'

const props = withDefaults(
  defineProps<{ documentId: string; iconOnly?: boolean; canImport?: boolean }>(),
  {
    iconOnly: false,
    canImport: undefined,
  },
)
const emit = defineEmits<{ imported: [analysisId: string] }>()
const { t } = useI18n()
const authStore = useAuthStore()
const canImport = computed(() => props.canImport ?? authStore.can('document:write'))
const { input: fileInput, open: openPicker, takeFiles } = useFilePicker()
const { importing, error, importFile } = useAnalysisImport()

async function onSelect(event: Event): Promise<void> {
  if (!canImport.value) return
  const [file] = takeFiles(event)
  if (!file) return
  const analysis = await importFile(props.documentId, file)
  if (analysis) emit('imported', analysis.id)
}
</script>

<style scoped>
.analysis-import {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

/* Busy while the file uploads: the shared disabled look, with a wait cursor. */
.analysis-import-button:disabled {
  cursor: wait;
}

.analysis-import-button svg {
  width: 15px;
  height: 15px;
}

.analysis-import-error {
  max-width: 220px;
  color: var(--error);
  font-size: 12px;
}
</style>
