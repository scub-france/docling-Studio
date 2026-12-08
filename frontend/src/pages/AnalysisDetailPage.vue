<template>
  <section class="analysis-detail">
    <div v-if="loading" class="state">{{ t('analyses.loading') }}</div>
    <div v-else-if="error || !analysis" class="state state--error">{{ t('analyses.failed') }}</div>
    <template v-else>
      <header class="detail-header" :class="{ 'detail-header--editing': editing }">
        <RouterLink v-if="!editing" :to="{ name: ROUTES.ANALYSIS_LIBRARY }" class="back-link">
          ← {{ t('analyses.title') }}
        </RouterLink>
        <div class="detail-title">
          <p class="eyebrow-line">
            <span class="eyebrow">{{
              editing ? t('analysisEditor.editing') : analysis.status
            }}</span>
            <span v-if="editing" class="meta"
              >{{ analysis.id }} · {{ formatDate(analysis.createdAt) }}</span
            >
          </p>
          <h1>{{ analysis.documentFilename || analysis.documentId }}</h1>
          <p v-if="!editing" class="meta">
            {{ analysis.id }} · {{ formatDate(analysis.createdAt) }}
          </p>
        </div>
        <div class="detail-actions">
          <AnalysisEditorToolbar
            v-if="editing"
            :history-open="editorPanel === 'history'"
            @toggle-history="editorPanel = editorPanel === 'history' ? null : 'history'"
          >
            <DownloadDropdown
              :doc-id="analysis.documentId"
              :analysis-id="analysis.id"
              :edited="true"
            />
            <button
              class="analysis-editor-toggle"
              type="button"
              data-e2e="analysis-inspect-toggle"
              @click="closeEditor"
            >
              {{ t('workspace.inspectAnalysis') }}
            </button>
          </AnalysisEditorToolbar>
          <template v-else>
            <RouterLink
              :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: analysis.documentId } }"
              class="open-document-link"
              data-e2e="analysis-open-document"
            >
              {{ t('analyses.openDocument') }}
            </RouterLink>
            <button
              v-if="editorEnabled"
              class="analysis-editor-toggle"
              type="button"
              data-e2e="analysis-edit-toggle"
              :disabled="!analysis.hasDocumentJson"
              @click="editMode = true"
            >
              {{ t('workspace.editAnalysis') }}
            </button>
            <DownloadDropdown
              :doc-id="analysis.documentId"
              :analysis-id="analysis.id"
              :edited="false"
            />
          </template>
        </div>
      </header>
      <AnalysisEditor
        v-if="editing"
        v-model:panel="editorPanel"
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
  AnalysisEditorToolbar,
  parseAnalysisPages,
  useAnalysisEditorStore,
} from '../features/analysis-editor'
import { useFeatureFlagStore } from '../features/feature-flags/store'

const props = defineProps<{ id: string; focusRef?: string; page?: number }>()
const { t } = useI18n()
const analysis = ref<Analysis | null>(null)
const loading = ref(true)
const error = ref(false)
const editMode = ref(false)
const editorStore = useAnalysisEditorStore()
const featureFlags = useFeatureFlagStore()
const editorEnabled = computed(() => featureFlags.isEnabled('analysisEditor'))
const editing = computed(() => editMode.value && editorEnabled.value)
/** The editor drawer open over the page; the toolbar's History button toggles it. */
const editorPanel = ref<'structure' | 'history' | null>(null)
const previewPages = computed<Page[]>(() => parseAnalysisPages(analysis.value))

function closeEditor(): void {
  if (editorStore.hasUnsavedChanges && !window.confirm(t('analysisEditor.leaveConfirm'))) return
  editMode.value = false
  editorPanel.value = null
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
  align-items: flex-start;
  gap: 20px;
  flex-shrink: 0;
  padding: 18px 24px 14px;
  border-bottom: 1px solid var(--border);
}
.detail-header--editing {
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  padding: 12px 16px;
}
.detail-title {
  min-width: 0;
  flex: 1 1 280px;
}
/* The title gives way first, so the toolbar stays on its row when it grows
 * (a history count, a longer status) instead of dropping under the title. */
.detail-header--editing .detail-title {
  flex-basis: 160px;
}
.eyebrow-line {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 10px;
}
.eyebrow-line .meta {
  margin-top: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.detail-header--editing h1 {
  overflow: hidden;
  font-size: 18px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.back-link {
  display: inline-block;
  margin-bottom: 14px;
  color: var(--accent);
  font-size: 12px;
  text-decoration: none;
}
.eyebrow {
  color: var(--accent);
  font:
    500 11px 'IBM Plex Mono',
    monospace;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}
h1 {
  margin-top: 3px;
  font-size: 20px;
}
.meta {
  margin-top: 3px;
  color: var(--text-muted);
  font:
    11px 'IBM Plex Mono',
    monospace;
}
.detail-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
}
.open-document-link {
  padding: 4px 10px;
  font-size: 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  text-decoration: none;
  transition: all var(--transition);
}
.open-document-link:hover {
  color: var(--accent);
  border-color: var(--accent);
}
.analysis-editor-toggle {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  font-size: 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--transition);
}
.analysis-editor-toggle:hover:not(:disabled) {
  color: var(--accent);
  border-color: var(--accent);
}
.analysis-editor-toggle:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}
/* In the editor, the page's own actions match the toolbar buttons around them. */
.detail-header--editing .analysis-editor-toggle,
.detail-header--editing :deep(.download-btn) {
  height: 28px;
  box-sizing: border-box;
  font-weight: 500;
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
