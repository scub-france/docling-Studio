<template>
  <div
    class="upload-zone"
    data-e2e="upload-zone"
    :class="{ dragging, uploading: store.uploading }"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
    @click="openFilePicker"
  >
    <input ref="fileInput" type="file" accept=".pdf" hidden @change="onFileSelect" />
    <input
      ref="combinedInput"
      type="file"
      accept=".pdf,.json,application/pdf,application/json"
      multiple
      hidden
      @change="onCombinedSelect"
    />
    <div v-if="store.uploading" class="upload-state" aria-live="polite">
      <span class="spinner" aria-hidden="true" />
      <span class="upload-text">{{ t('upload.uploading') }}</span>
    </div>
    <div v-else class="upload-state">
      <span class="upload-badge" aria-hidden="true">
        <svg viewBox="0 0 24 24" class="upload-icon">
          <path d="M12 15V4m0 0L8 8m4-4 4 4M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" />
        </svg>
      </span>
      <!-- A real button so the zone is reachable from the keyboard; its click
           bubbles to the zone, which opens the picker as a mouse click does. -->
      <button type="button" class="upload-text">{{ t('upload.drop') }}</button>
      <span class="upload-hint" data-e2e="upload-hint">{{ uploadHint }}</span>
      <span v-if="store.error" class="upload-error" data-e2e="upload-error">{{ store.error }}</span>
    </div>
    <button
      class="combined-upload ui-btn ui-btn--ghost ui-btn--sm"
      type="button"
      @click.stop="combinedInput?.click()"
    >
      {{ t('analysisImport.uploadTogether') }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useDocumentStore } from '../store'
import { useI18n } from '../../../shared/i18n'
import { appMaxFileSizeMb, appMaxPageCount } from '../../../shared/appConfig'
import { importAnalysis } from '@/features/analysis'

const emit = defineEmits<{ uploaded: [docId: string] }>()

const store = useDocumentStore()
const { t } = useI18n()
const fileInput = ref<HTMLInputElement | null>(null)
const combinedInput = ref<HTMLInputElement | null>(null)
const dragging = ref(false)

const uploadHint = computed(() => {
  const parts: string[] = []
  if (appMaxFileSizeMb.value > 0) {
    parts.push(t('upload.maxSize').replace('{n}', String(appMaxFileSizeMb.value)))
  }
  if (appMaxPageCount.value > 0) {
    parts.push(t('upload.maxPages').replace('{n}', String(appMaxPageCount.value)))
  }
  return parts.join(' · ')
})

function openFilePicker() {
  fileInput.value?.click()
}

function isPdf(file: File): boolean {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

async function handleFile(file: File) {
  store.clearError()
  if (!isPdf(file)) {
    store.error = t('upload.invalidFormat')
    return
  }
  try {
    const doc = await store.upload(file)
    if (doc) emit('uploaded', doc.id)
  } catch {
    // error is already set in store.upload
  }
}

async function onFileSelect(e: Event) {
  const target = e.target as HTMLInputElement
  const file = target.files?.[0]
  if (file) await handleFile(file)
  target.value = ''
}

async function onDrop(e: DragEvent) {
  dragging.value = false
  const file = e.dataTransfer?.files?.[0]
  if (file) await handleFile(file)
}

async function onCombinedSelect(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  const pdf = files.find(isPdf)
  const analysis = files.find((file) => file !== pdf && file.name.toLowerCase().endsWith('.json'))
  if (!pdf || !analysis) {
    store.error = t('analysisImport.combinedFilesRequired')
    return
  }

  try {
    const document = JSON.parse(await analysis.text()) as Record<string, unknown>
    const doc = await store.upload(pdf)
    await importAnalysis(doc.id, document)
    emit('uploaded', doc.id)
  } catch (e) {
    store.error = (e as Error).message || t('analysisImport.failed')
  }
}
</script>

<style scoped>
/* A calm well: dashed hairline on the well surface, accent only while a file
   is dragged over it. */
.upload-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
  padding: 28px 20px 18px;
  border: 1.5px dashed var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--bg-elevated);
  text-align: center;
  cursor: pointer;
  transition:
    background-color 180ms var(--ease-out),
    border-color 180ms var(--ease-out);
}

.upload-zone:hover {
  border-color: var(--text-faint);
}

.upload-zone.dragging {
  border-color: var(--accent);
  background: var(--accent-muted);
}

.upload-zone.uploading {
  pointer-events: none;
}

.upload-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  min-height: 92px;
  justify-content: center;
}

.upload-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  margin-bottom: 6px;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text-secondary);
  transition:
    color 180ms var(--ease-out),
    transform 180ms var(--ease-out);
}

.upload-zone:hover .upload-badge,
.upload-zone.dragging .upload-badge {
  color: var(--accent-text);
}

.upload-zone.dragging .upload-badge {
  transform: translateY(-2px);
}

.upload-icon {
  width: 18px;
  height: 18px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.upload-text {
  padding: 0 4px;
  border: 0;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text);
  font: inherit;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
}

.upload-text:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.upload-hint {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

.upload-error {
  color: var(--error);
  font-size: 13px;
  font-weight: 500;
}

.spinner {
  width: 22px;
  height: 22px;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@media (prefers-reduced-motion: reduce) {
  .upload-zone,
  .upload-badge {
    transition: none;
  }
  .upload-zone.dragging .upload-badge {
    transform: none;
  }
}
</style>
