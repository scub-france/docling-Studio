<template>
  <section class="analysis-detail">
    <div v-if="loading" class="state">{{ t('analyses.loading') }}</div>
    <div v-else-if="error || !analysis" class="state state--error">{{ t('analyses.failed') }}</div>
    <template v-else>
      <header class="detail-header">
        <RouterLink
          v-if="backLink"
          :to="backLink.to"
          class="back-link"
          :title="backLinkLabel"
          data-e2e="analysis-back-link"
        >
          ← {{ backLinkLabel }}
        </RouterLink>
        <div class="detail-title-group">
          <h1 class="detail-title" :title="displayTitle" data-e2e="analysis-detail-title">
            {{ displayTitle }}
          </h1>
          <div class="detail-info-wrap">
            <button
              type="button"
              class="info-btn"
              :aria-label="t('analyses.infoLabel')"
              :aria-describedby="infoPopoverId"
              data-e2e="analysis-info-btn"
            >
              <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                <path
                  fill-rule="evenodd"
                  d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a1 1 0 000 2v3a1 1 0 001 1h1a1 1 0 100-2v-3a1 1 0 00-1-1H9z"
                  clip-rule="evenodd"
                />
              </svg>
            </button>
            <div
              :id="infoPopoverId"
              class="info-popover"
              role="tooltip"
              data-e2e="analysis-info-popover"
            >
              <div class="info-row">
                <span class="info-label">{{ t('analyses.status') }}</span>
                <span class="info-value info-value--status">{{ analysis.status }}</span>
              </div>
              <div class="info-row">
                <span class="info-label">{{ t('analyses.analysisId') }}</span>
                <code class="info-value info-value--mono">{{ analysis.id }}</code>
              </div>
              <div class="info-row">
                <span class="info-label">{{ t('analyses.datetime') }}</span>
                <span class="info-value">{{ formatDate(analysis.createdAt) }}</span>
              </div>
            </div>
          </div>
        </div>
        <div class="detail-actions">
          <RouterLink
            :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: analysis.documentId } }"
            class="open-document-link"
            data-e2e="analysis-open-document"
          >
            {{ t('analyses.openDocument') }}
          </RouterLink>
          <button
            class="analysis-editor-toggle"
            v-if="!editMode && editorEnabled"
            type="button"
            data-e2e="analysis-edit-toggle"
            :disabled="!analysis.hasDocumentJson"
            @click="editMode = true"
          >
            {{ t('workspace.editAnalysis') }}
          </button>
          <button
            class="analysis-editor-toggle"
            v-else-if="editMode && editorEnabled"
            type="button"
            data-e2e="analysis-inspect-toggle"
            @click="closeEditor"
          >
            {{ t('workspace.inspectAnalysis') }}
          </button>
          <DownloadDropdown
            :doc-id="analysis.documentId"
            :analysis-id="analysis.id"
            :edited="editMode && editorEnabled"
          />
        </div>
      </header>
      <AnalysisEditor
        v-if="editMode && editorEnabled"
        :document-id="analysis.documentId"
        :analysis-id="analysis.id"
        :preview-pages="previewPages"
      />
      <DocParseTab
        v-else
        :doc-id="analysis.documentId"
        :analysis="analysis"
        :focus-ref="focusRef"
        :page="page"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { fetchAnalysis, fetchAnalysisSummaries } from '../features/analysis'
import { fetchDocumentPages } from '../features/document'
import type { Analysis, AnalysisSummary, Page } from '../shared/types'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import DocParseTab from './DocParseTab.vue'
import DownloadDropdown from '../features/document/ui/DownloadDropdown.vue'
import {
  AnalysisEditor,
  parseAnalysisPages,
  useAnalysisEditorStore,
} from '../features/analysis-editor'
import { useDocsUiStrategy, useFeatureFlagStore } from '../features/feature-flags'

const props = defineProps<{ id: string; focusRef?: string; page?: number }>()
const { t } = useI18n()
const analysis = ref<Analysis | null>(null)
const loading = ref(true)
const error = ref(false)
const editMode = ref(false)
const editorStore = useAnalysisEditorStore()
const featureFlags = useFeatureFlagStore()
const uiStrategy = useDocsUiStrategy()
const editorEnabled = computed(() => featureFlags.isEnabled('analysisEditor'))
const backLink = computed(() =>
  analysis.value ? uiStrategy.value.resolveAnalysisBackLink(analysis.value) : null,
)
const backLinkLabel = computed(() =>
  backLink.value ? (backLink.value.customLabel ?? t(backLink.value.labelKey)) : '',
)
const displayTitle = computed(
  () => analysis.value?.documentFilename || analysis.value?.documentId || '',
)
const infoPopoverId = computed(() => `analysis-info-${props.id}`)
const previewPages = computed<Page[]>(() => parseAnalysisPages(analysis.value))

function closeEditor(): void {
  if (editorStore.hasUnsavedChanges && !window.confirm(t('analysisEditor.leaveConfirm'))) return
  editMode.value = false
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  )
}

/** Frame-only analysis built from the light summary and page sizes, shown
 * while the full payload is still downloading. */
function buildAnalysisFrame(summary: AnalysisSummary, pages: Page[]): Analysis {
  return {
    ...summary,
    contentMarkdown: null,
    contentHtml: null,
    pagesJson: JSON.stringify(pages),
    chunksJson: null,
    // Keeps editing disabled until the full analysis arrives.
    hasDocumentJson: false,
  }
}

/** The frame, or null when the summary or page manifest is unavailable:
 * the full analysis request still opens the page in that case. */
async function loadAnalysisFrame(id: string): Promise<Analysis | null> {
  try {
    const summary = (await fetchAnalysisSummaries()).find((item) => item.id === id)
    if (!summary) return null
    return buildAnalysisFrame(summary, await fetchDocumentPages(summary.documentId))
  } catch {
    return null
  }
}

async function loadFullAnalysis(id: string): Promise<Analysis | null> {
  try {
    return await fetchAnalysis(id)
  } catch {
    return null
  }
}

async function showFrame(id: string): Promise<void> {
  analysis.value = await loadAnalysisFrame(id)
  if (!analysis.value) return
  loading.value = false
  await nextTick()
}

onMounted(async () => {
  await showFrame(props.id)
  // A failed full request must not leave the frame posing as a saved analysis.
  analysis.value = await loadFullAnalysis(props.id)
  error.value = analysis.value === null
  loading.value = false
})

watch(editorEnabled, (enabled) => {
  if (!enabled) editMode.value = false
})
</script>

<style scoped>
.analysis-detail {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.detail-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
  flex-shrink: 0;
  padding: 14px 24px;
  border-bottom: 1px solid var(--border);
}
.back-link {
  flex-shrink: 0;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--accent);
  font-size: 12px;
  text-decoration: none;
}
.detail-title-group {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1 1 240px;
}
.detail-title {
  margin: 0;
  font-size: 18px;
  line-height: 1.25;
  min-width: 0;
  max-width: 44ch;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.detail-info-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
}
.info-btn {
  width: 26px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--transition);
}
.info-btn svg {
  width: 14px;
  height: 14px;
}
.info-btn:hover,
.info-btn:focus-visible {
  color: var(--accent);
  border-color: var(--accent);
  outline: none;
}
.info-popover {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  z-index: 60;
  min-width: 290px;
  max-width: 420px;
  padding: 10px 12px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
  box-shadow: var(--shadow-lg);
  display: flex;
  flex-direction: column;
  gap: 6px;
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: translateY(-2px);
  transition:
    opacity var(--transition),
    transform var(--transition),
    visibility var(--transition);
}
.detail-info-wrap:hover .info-popover,
.detail-info-wrap:focus-within .info-popover {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
  transform: translateY(0);
}
.info-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 12px;
}
.info-label {
  color: var(--text-secondary);
  flex-shrink: 0;
}
.info-value {
  color: var(--text);
  text-align: right;
  word-break: break-all;
}
.info-value--status {
  color: var(--accent);
  font-weight: 600;
}
.info-value--mono {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
}
.detail-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.open-document-link,
.analysis-editor-toggle,
.detail-actions :deep(.download-btn) {
  height: 32px;
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  text-align: center;
  white-space: nowrap;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  text-decoration: none;
  cursor: pointer;
  transition: all var(--transition);
}
.open-document-link:hover,
.analysis-editor-toggle:hover:not(:disabled),
.detail-actions :deep(.download-btn:hover) {
  color: var(--accent);
  border-color: var(--accent);
}
.analysis-editor-toggle:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
.analysis-detail :deep(.parse-tab) {
  min-height: 0;
  flex: 1;
}
.state {
  padding: 56px 24px;
  color: var(--text-secondary);
}
.state--error {
  color: var(--error);
}
</style>
