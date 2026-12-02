<template>
  <aside class="preview-pane" data-e2e="drive-preview-pane">
    <div v-if="!pdf" class="preview-empty" data-e2e="drive-preview-empty">
      <svg
        class="empty-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.3"
      >
        <path
          d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        <polyline points="14 2 14 8 20 8" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <p class="empty-copy">{{ t('drive.previewSelectPrompt') }}</p>
    </div>

    <template v-else>
      <header class="pane-header">
        <div class="pane-title-group">
          <h2 class="pane-filename" :title="pdf.name">{{ pdf.name }}</h2>
          <div class="pane-meta-row">
            <span v-if="pdf.sizeBytes" class="mono-meta">{{ formatSize(pdf.sizeBytes) }}</span>
            <span v-if="pdf.modifiedTime" class="mono-meta">
              {{ formatRelativeTime(pdf.modifiedTime, appLocale) }}
            </span>
            <span class="range-badge">{{ t('drive.rangeBadge') }}</span>
          </div>
        </div>

        <div class="pane-actions">
          <RouterLink
            v-if="pdf.openedDocumentId"
            :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: pdf.openedDocumentId } }"
            class="secondary-btn"
            data-e2e="drive-preview-view-doc"
          >
            {{ t('drive.viewDocument') }}
          </RouterLink>

          <button
            v-if="pdf.hasDoclingSister"
            type="button"
            class="primary-btn"
            :disabled="opening"
            data-e2e="drive-preview-open-analysis"
            @click="$emit('openAnalysis', pdf)"
          >
            {{
              opening
                ? t('drive.openingAnalysis')
                : pdf.openedAnalysisId
                  ? t('drive.viewAnalysis')
                  : t('drive.openAnalysis')
            }}
          </button>
        </div>
      </header>

      <!-- Sister sidecar bar -->
      <div
        v-if="pdf.hasDoclingSister && pdf.sisterFile"
        class="sister-bar"
        data-e2e="drive-sister-info"
      >
        <span class="sister-dot" />
        <span class="sister-label">{{ t('drive.previewSisterLabel') }}</span>
        <code class="sister-name">{{ pdf.sisterFile.name }}</code>
        <span v-if="pdf.sisterFile.sizeBytes" class="mono-meta">
          {{ formatSize(pdf.sisterFile.sizeBytes) }}
        </span>
        <span v-if="pdf.sisterFile.md5Checksum" class="mono-meta">
          {{ pdf.sisterFile.md5Checksum.slice(0, 8) }}
        </span>
      </div>
      <div v-else class="sister-bar sister-bar--muted" data-e2e="drive-no-sister-hint">
        <span>{{ t('drive.previewNoSisterHint') }}</span>
      </div>

      <!-- Page switcher -->
      <div v-if="numPages > 0" class="page-toolbar" data-e2e="drive-pdf-toolbar">
        <button
          type="button"
          class="page-btn"
          :disabled="currentPage <= 1"
          :title="t('workspace.pagePrev')"
          :aria-label="t('workspace.pagePrev')"
          data-e2e="drive-page-prev"
          @click="currentPage = Math.max(1, currentPage - 1)"
        >
          &lsaquo;
        </button>
        <span class="page-counter" data-e2e="drive-page-counter">
          {{ currentPage }} / {{ numPages }}
        </span>
        <button
          type="button"
          class="page-btn"
          :disabled="currentPage >= numPages"
          :title="t('workspace.pageNext')"
          :aria-label="t('workspace.pageNext')"
          data-e2e="drive-page-next"
          @click="currentPage = Math.min(numPages, currentPage + 1)"
        >
          &rsaquo;
        </button>
      </div>

      <!-- Range-streamed PDF.js canvas stage -->
      <div class="canvas-stage" data-e2e="drive-pdf-stage">
        <div v-if="failed" class="stage-state stage-state--error" role="alert">
          {{ t('drive.previewError') }}
        </div>
        <div v-else-if="!pdfDocument" class="stage-state" aria-busy="true">
          <span class="spinner" />
          <span>{{ t('drive.previewLoading') }}</span>
        </div>
        <div v-else class="canvas-frame">
          <PdfPageCanvas :document="pdfDocument" :page-number="currentPage" :fill-frame="false" />
        </div>
      </div>
    </template>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { PdfPageCanvas, usePdfUrlDocument } from '@/features/document'
import { appLocale } from '@/shared/appConfig'
import { formatRelativeTime, formatSize } from '@/shared/format'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { getDrivePdfContentUrl } from '../api'
import type { DrivePdfItem } from '../types'

const props = defineProps<{
  pdf: DrivePdfItem | null
  opening: boolean
}>()

defineEmits<{
  openAnalysis: [pdf: DrivePdfItem]
}>()

const { t } = useI18n()
const currentPage = ref(1)

const pdfUrl = computed(() => (props.pdf ? getDrivePdfContentUrl(props.pdf.id) : undefined))
const { document: pdfDocument, failed } = usePdfUrlDocument(pdfUrl)
const numPages = computed(() => pdfDocument.value?.numPages ?? 0)

watch(
  () => props.pdf?.id,
  () => {
    currentPage.value = 1
  },
)
</script>

<style scoped>
.preview-pane {
  display: flex;
  flex-direction: column;
  min-height: 460px;
  height: 100%;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  overflow: hidden;
}

.preview-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 36px 24px;
  text-align: center;
  color: var(--text-muted);
}

.empty-icon {
  width: 40px;
  height: 40px;
}

.empty-copy {
  font-size: 13px;
  color: var(--text-secondary);
  max-width: 34ch;
  line-height: 1.5;
}

.pane-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-elevated);
}

.pane-title-group {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.pane-filename {
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pane-meta-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.mono-meta {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}

.range-badge {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-weight: 500;
  color: var(--info);
  background: color-mix(in srgb, var(--info) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--info) 35%, var(--border));
  border-radius: 4px;
  padding: 1px 6px;
}

.pane-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.primary-btn {
  height: 32px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 600;
  color: #09090b;
  background: var(--accent);
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  cursor: pointer;
  white-space: nowrap;
  transition: background var(--transition);
}

.primary-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.primary-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.secondary-btn {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  text-decoration: none;
  white-space: nowrap;
  transition: all var(--transition);
}

.secondary-btn:hover {
  color: var(--text);
  border-color: var(--accent);
}

.sister-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 9px 16px;
  font-size: 12px;
  color: var(--text-secondary);
  background: color-mix(in srgb, var(--success) 8%, var(--bg-surface));
  border-bottom: 1px solid var(--border);
}

.sister-bar--muted {
  background: var(--bg-surface);
  color: var(--text-muted);
}

.sister-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--success);
  flex-shrink: 0;
}

.sister-name {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text);
}

.page-toolbar {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.page-btn {
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  color: var(--text);
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.page-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
}

.page-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.page-counter {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
  min-width: 56px;
  text-align: center;
}

.canvas-stage {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 14px;
  background: var(--bg);
}

.canvas-frame {
  width: 100%;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
  box-shadow: var(--shadow-lg);
}

.stage-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 280px;
  font-size: 13px;
  color: var(--text-secondary);
}

.stage-state--error {
  color: var(--error);
}

.spinner {
  width: 22px;
  height: 22px;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: drive-spin 0.65s linear infinite;
}

@keyframes drive-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
