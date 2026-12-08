<template>
  <div class="docs-new-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <div class="ui-eyebrow">
          <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }">{{ t('docs.title') }}</RouterLink>
          <template v-if="uploads.length">
            <span class="eyebrow-sep" aria-hidden="true">/</span>
            <span>{{ doneCount }}/{{ uploads.length }}</span>
          </template>
        </div>
        <h1 class="ui-title">{{ t('docsNew.title') }}</h1>
      </div>
      <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="ui-btn ui-btn--ghost">
        <svg class="btn-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M19 12H5m0 0 6-6m-6 6 6 6" />
        </svg>
        {{ t('docsNew.backToLibrary') }}
      </RouterLink>
    </header>

    <div class="docs-new-body">
      <div class="docs-new-center">
        <!-- Drop zone -->
        <div
          class="drop-zone"
          :class="{ dragging, disabled: isUploading }"
          data-e2e="drop-zone"
          @dragover.prevent="onDragOver"
          @dragleave.prevent="dragging = false"
          @drop.prevent="onDrop"
          @click="openPicker"
        >
          <input ref="fileInput" type="file" multiple accept=".pdf" hidden @change="onFileSelect" />
          <span class="drop-badge" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="M12 15V4m0 0L8 8m4-4 4 4M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" />
            </svg>
          </span>
          <!-- A real button so the zone is reachable from the keyboard; its click
               bubbles to the zone, which opens the picker. -->
          <button type="button" class="drop-text" :disabled="isUploading">
            {{ t('docsNew.drop') }}
          </button>
          <p class="drop-hint">{{ t('docsNew.dropHint') }}</p>
        </div>

        <!-- Per-file upload list -->
        <ul v-if="uploads.length" class="upload-list ui-card" data-e2e="upload-list">
          <li
            v-for="(item, idx) in uploads"
            :key="idx"
            class="upload-item ui-row"
            :class="`upload-item--${item.status}`"
            data-e2e="upload-item"
          >
            <svg class="upload-item-icon" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
              <path d="M14 3v5h5" />
            </svg>
            <span class="upload-item-name" :title="item.file.name">{{ item.file.name }}</span>
            <span v-if="item.status === 'failed'" class="upload-item-error" :title="item.error">{{
              item.error
            }}</span>
            <RouterLink
              v-if="item.status === 'done' && item.docId"
              :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: item.docId } }"
              class="ui-btn ui-btn--ghost ui-btn--sm"
            >
              {{ t('docsNew.viewDoc') }}
            </RouterLink>
            <span
              class="upload-item-status ui-chip ui-chip--label"
              :class="statusChip(item.status)"
            >
              <span v-if="item.status === 'uploading'" class="upload-spinner" aria-hidden="true" />
              {{ getStatusLabel(item.status) }}
            </span>
          </li>
        </ul>

        <!-- All done state -->
        <div
          v-if="allDone && uploads.length"
          class="done-state ui-card ui-pop"
          data-e2e="done-state"
        >
          <p class="done-msg">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="m5 12.5 4.5 4.5L19 7.5" />
            </svg>
            {{ t('docsNew.allDone') }}
          </p>
          <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="ui-btn ui-btn--primary">
            {{ t('docsNew.viewLibrary') }}
          </RouterLink>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { uploadDocument } from '../features/document/api'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import { appMaxFileSizeMb } from '../shared/appConfig'

type UploadStatus = 'queued' | 'uploading' | 'done' | 'failed'

interface UploadItem {
  file: File
  status: UploadStatus
  docId?: string
  error?: string
}

const { t } = useI18n()

const fileInput = ref<HTMLInputElement | null>(null)
const dragging = ref(false)
const uploads = ref<UploadItem[]>([])

const isUploading = computed(() => uploads.value.some((u) => u.status === 'uploading'))
const allDone = computed(
  () =>
    uploads.value.length > 0 &&
    uploads.value.every((u) => u.status === 'done' || u.status === 'failed'),
)

const doneCount = computed(() => uploads.value.filter((u) => u.status === 'done').length)

// Status chip color: neutral while waiting, blue while sending, then the outcome.
const STATUS_CHIP: Record<UploadStatus, string> = {
  queued: '',
  uploading: 'ui-chip--info',
  done: 'ui-chip--success',
  failed: 'ui-chip--error',
}

function statusChip(status: UploadStatus): string {
  return STATUS_CHIP[status]
}

function getStatusLabel(status: UploadStatus): string {
  return t(`docsNew.${status}`)
}

function isPdf(file: File): boolean {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

function openPicker(): void {
  if (isUploading.value) return
  fileInput.value?.click()
}

function onDragOver(): void {
  if (!isUploading.value) dragging.value = true
}

function onFileSelect(e: Event): void {
  dragging.value = false
  const target = e.target as HTMLInputElement
  const files = target.files ? [...target.files] : []
  target.value = ''
  enqueue(files)
}

function onDrop(e: DragEvent): void {
  dragging.value = false
  const files = e.dataTransfer?.files ? [...e.dataTransfer.files] : []
  enqueue(files)
}

function enqueue(files: File[]): void {
  const pdfs = files.filter(isPdf)
  if (!pdfs.length) return

  const newItems: UploadItem[] = pdfs.map((f) => ({ file: f, status: 'queued' }))
  uploads.value = [...uploads.value, ...newItems]

  // Upload sequentially to avoid overloading the backend
  processQueue()
}

async function processQueue(): Promise<void> {
  for (const item of uploads.value) {
    if (item.status !== 'queued') continue
    await uploadOne(item)
  }
}

async function uploadOne(item: UploadItem): Promise<void> {
  const maxMb = appMaxFileSizeMb.value
  if (maxMb > 0 && item.file.size > maxMb * 1024 * 1024) {
    item.status = 'failed'
    item.error = t('upload.tooLarge').replace('{n}', String(maxMb))
    return
  }

  item.status = 'uploading'
  try {
    const doc = await uploadDocument(item.file)
    item.status = 'done'
    item.docId = doc.id
  } catch (e) {
    item.status = 'failed'
    item.error = (e as Error).message || 'Upload failed'
  }
}
</script>

<style scoped>
.docs-new-page {
  display: flex;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
}

.eyebrow-sep {
  color: var(--text-faint);
}

.btn-icon {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.docs-new-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.docs-new-center {
  display: flex;
  max-width: 720px;
  flex-direction: column;
  gap: 20px;
  margin: 0 auto;
  padding: 32px 24px 56px;
}

/* Drop zone: the same calm well as the quick upload, accent only on drag. */
.drop-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 44px 24px;
  border: 1.5px dashed var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--bg-elevated);
  text-align: center;
  cursor: pointer;
  transition:
    background-color 180ms var(--ease-out),
    border-color 180ms var(--ease-out);
}

.drop-zone:hover {
  border-color: var(--text-faint);
}

.drop-zone.dragging {
  border-color: var(--accent);
  background: var(--accent-muted);
}

.drop-zone.disabled {
  opacity: 0.55;
  pointer-events: none;
}

.drop-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  margin-bottom: 8px;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text-secondary);
  transition:
    color 180ms var(--ease-out),
    transform 180ms var(--ease-out);
}

.drop-zone:hover .drop-badge,
.drop-zone.dragging .drop-badge {
  color: var(--accent-text);
}

.drop-zone.dragging .drop-badge {
  transform: translateY(-2px);
}

.drop-badge svg {
  width: 19px;
  height: 19px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.drop-text {
  padding: 0 4px;
  border: 0;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text);
  font: inherit;
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
}

.drop-text:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.drop-hint {
  color: var(--text-muted);
  font-size: 12px;
}

/* Upload list */
.upload-list {
  overflow: hidden;
  list-style: none;
}

.upload-item {
  font-size: 13px;
}

.upload-item-icon {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.upload-item-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--text);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-item-status {
  flex: none;
}

.upload-spinner {
  width: 9px;
  height: 9px;
  border: 1.5px solid currentColor;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

.upload-item-error {
  max-width: 220px;
  flex-shrink: 1;
  overflow: hidden;
  color: var(--error);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Done state */
.done-state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 14px 14px 18px;
}

.done-msg {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--text);
  font-size: 14px;
  font-weight: 500;
}

.done-msg svg {
  width: 18px;
  height: 18px;
  flex: none;
  fill: none;
  stroke: var(--success);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

@media (prefers-reduced-motion: reduce) {
  .drop-zone,
  .drop-badge {
    transition: none;
  }
  .drop-zone.dragging .drop-badge {
    transform: none;
  }
}
</style>
