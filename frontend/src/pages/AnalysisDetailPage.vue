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
          <span
            class="edit-toggle-wrap"
            :tabindex="docAnalyses.length <= 1 ? 0 : undefined"
            :title="docAnalyses.length <= 1 ? t('analyses.switchAnalysisSingle') : undefined"
          >
            <button
              type="button"
              class="analysis-switch-btn"
              :disabled="docAnalyses.length <= 1"
              data-e2e="analysis-switch-btn"
              @click="pickerOpen = true"
            >
              {{ switchAnalysisLabel }}
            </button>
          </span>
          <span
            v-if="!editMode && editorEnabled"
            class="edit-toggle-wrap"
            :tabindex="!analysis.hasDocumentJson ? 0 : undefined"
            :title="!analysis.hasDocumentJson ? t('workspace.editAnalysisUnavailable') : undefined"
            :aria-describedby="!analysis.hasDocumentJson ? editTooltipId : undefined"
          >
            <button
              class="analysis-editor-toggle"
              type="button"
              data-e2e="analysis-edit-toggle"
              :disabled="!analysis.hasDocumentJson"
              @click="editMode = true"
            >
              {{ t('workspace.editAnalysis') }}
            </button>
            <div
              v-if="!analysis.hasDocumentJson"
              :id="editTooltipId"
              class="edit-unavailable-popover"
              role="tooltip"
              data-e2e="analysis-edit-unavailable-tooltip"
            >
              {{ t('workspace.editAnalysisUnavailable') }}
            </div>
          </span>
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
      <DocumentAnalysisPickerModal
        :open="pickerOpen"
        :filename="displayTitle"
        :analyses="docAnalyses"
        :current-analysis-id="analysis.id"
        @select="onSelectAnalysis"
        @close="pickerOpen = false"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import {
  DocumentAnalysisPickerModal,
  fetchAnalysis,
  fetchAnalysisSummaries,
  groupAnalysesByDocument,
} from '../features/analysis'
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
const router = useRouter()
const analysis = ref<Analysis | null>(null)
const docAnalyses = ref<AnalysisSummary[]>([])
const loading = ref(true)
const error = ref(false)
const editMode = ref(false)
const pickerOpen = ref(false)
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
const switchAnalysisLabel = computed(() =>
  docAnalyses.value.length > 1
    ? t('analyses.switchAnalysisCount', { n: docAnalyses.value.length })
    : t('analyses.switchAnalysis'),
)
const infoPopoverId = computed(() => `analysis-info-${props.id}`)
const editTooltipId = computed(() => `analysis-edit-unavailable-${props.id}`)
const previewPages = computed<Page[]>(() => parseAnalysisPages(analysis.value))

function closeEditor(): void {
  if (editorStore.hasUnsavedChanges && !window.confirm(t('analysisEditor.leaveConfirm'))) return
  editMode.value = false
}

function onSelectAnalysis(analysisId: string): void {
  pickerOpen.value = false
  if (analysisId !== analysis.value?.id) {
    void router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysisId } })
  }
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

function syncSiblingAnalyses(summaries: readonly AnalysisSummary[], documentId: string): void {
  docAnalyses.value = groupAnalysesByDocument(summaries).get(documentId) ?? []
}

/** The frame, or null when the summary or page manifest is unavailable:
 * the full analysis request still opens the page in that case. */
async function loadAnalysisFrame(id: string): Promise<Analysis | null> {
  try {
    const summaries = await fetchAnalysisSummaries()
    const summary = summaries.find((item) => item.id === id)
    if (!summary) return null
    syncSiblingAnalyses(summaries, summary.documentId)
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

async function loadAnalysisView(id: string): Promise<void> {
  loading.value = true
  error.value = false
  editMode.value = false
  pickerOpen.value = false
  docAnalyses.value = []

  const frame = await loadAnalysisFrame(id)
  if (props.id !== id) return
  if (frame) {
    analysis.value = frame
    loading.value = false
    await nextTick()
  }

  const full = await loadFullAnalysis(id)
  if (props.id !== id) return
  analysis.value = full
  error.value = full === null
  loading.value = false

  if (full && docAnalyses.value.length === 0) {
    try {
      const summaries = await fetchAnalysisSummaries()
      if (props.id === id) syncSiblingAnalyses(summaries, full.documentId)
    } catch {
      // Optional switcher list failure must not hide the opened analysis.
    }
  }
}

onMounted(() => {
  void loadAnalysisView(props.id)
})

watch(
  () => props.id,
  (nextId, prevId) => {
    if (nextId !== prevId) void loadAnalysisView(nextId)
  },
)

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
.edit-toggle-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}
.edit-toggle-wrap:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
  border-radius: var(--radius-sm);
}
.edit-unavailable-popover {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 60;
  width: 260px;
  padding: 8px 10px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
  box-shadow: var(--shadow-lg);
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.4;
  text-wrap: pretty;
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: translateY(-2px);
  transition:
    opacity var(--transition),
    transform var(--transition),
    visibility var(--transition);
}
.edit-toggle-wrap:hover .edit-unavailable-popover,
.edit-toggle-wrap:focus-within .edit-unavailable-popover {
  opacity: 1;
  visibility: visible;
  transform: translateY(0);
}
.analysis-switch-btn,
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
.analysis-switch-btn:hover:not(:disabled),
.analysis-editor-toggle:hover:not(:disabled),
.detail-actions :deep(.download-btn:hover) {
  color: var(--accent);
  border-color: var(--accent);
}
.analysis-switch-btn:disabled,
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
