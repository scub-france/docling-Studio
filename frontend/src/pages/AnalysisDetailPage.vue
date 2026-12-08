<template>
  <section class="analysis-detail">
    <div v-if="loading" class="state">{{ t('analyses.loading') }}</div>
    <div v-else-if="error || !analysis" class="state state--error">{{ t('analyses.failed') }}</div>
    <template v-else>
      <header class="detail-header ui-page-header">
        <div class="ui-page-header__main">
          <div class="ui-eyebrow">
            <RouterLink :to="{ name: ROUTES.ANALYSIS_LIBRARY }">
              {{ t('analyses.title') }}
            </RouterLink>
            <span class="eyebrow-sep" aria-hidden="true">/</span>
            <span v-if="editing" class="ui-chip ui-chip--label ui-chip--accent">{{
              t('analysisEditor.editing')
            }}</span>
            <template v-else>
              <span class="ui-chip ui-chip--label" :class="STATUS_CHIP[analysis.status]">{{
                analysis.status
              }}</span>
              <template v-if="previewPages.length">
                <span class="eyebrow-sep" aria-hidden="true">·</span>
                <span>{{ blockCount }}</span>
                <span class="eyebrow-sep" aria-hidden="true">·</span>
                <span>{{ pageCount }}</span>
              </template>
            </template>
          </div>
          <h1 class="ui-title">{{ analysis.documentFilename || analysis.documentId }}</h1>
        </div>
        <div class="detail-actions">
          <AnalysisEditorToolbar
            v-if="editing"
            :history-open="historyOpen"
            @toggle-history="historyOpen = !historyOpen"
          >
            <DownloadDropdown
              :doc-id="analysis.documentId"
              :analysis-id="analysis.id"
              :edited="true"
            />
            <button
              class="ui-btn ui-btn--ghost"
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
              class="ui-btn"
              data-e2e="analysis-open-document"
            >
              {{ t('analyses.openDocument') }}
            </RouterLink>
            <DownloadDropdown
              :doc-id="analysis.documentId"
              :analysis-id="analysis.id"
              :edited="false"
            />
            <button
              v-if="editorEnabled"
              class="ui-btn ui-btn--primary"
              type="button"
              data-e2e="analysis-edit-toggle"
              :disabled="!analysis.hasDocumentJson"
              @click="editMode = true"
            >
              {{ t('workspace.editAnalysis') }}
            </button>
          </template>
        </div>
      </header>
      <AnalysisEditor
        v-if="editing"
        v-model:history-open="historyOpen"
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
import type { Analysis, AnalysisStatus, AnalysisSummary, Page } from '../shared/types'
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

// One chip tone per lifecycle state, as in the analysis library.
const STATUS_CHIP: Readonly<Record<AnalysisStatus, string>> = {
  PENDING: 'ui-chip--warning',
  RUNNING: 'ui-chip--info',
  COMPLETED: 'ui-chip--success',
  FAILED: 'ui-chip--error',
}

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
/** The editor's history drawer; the toolbar's History button toggles it. */
const historyOpen = ref(false)
const previewPages = computed<Page[]>(() => parseAnalysisPages(analysis.value))
const pageCount = computed(() => {
  const n = previewPages.value.length
  return n === 1 ? t('analysisEditor.pagesOne') : t('analysisEditor.pagesMany', { n })
})
const blockCount = computed(() => {
  const n = previewPages.value.reduce((sum, page) => sum + page.elements.length, 0)
  return n === 1 ? t('analysisEditor.blocksOne') : t('analysisEditor.blocksMany', { n })
})

function closeEditor(): void {
  if (editorStore.hasUnsavedChanges && !window.confirm(t('analysisEditor.leaveConfirm'))) return
  editMode.value = false
  historyOpen.value = false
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
.eyebrow-sep {
  color: var(--text-faint);
}
/* The title gives way first, so the actions stay on their row when they grow
 * (a history count, a longer status) instead of dropping under the title. */
.detail-header .ui-page-header__main {
  flex-basis: 160px;
}
.detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  margin-left: auto;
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
