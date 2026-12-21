<template>
  <section class="analysis-detail">
    <div v-if="loading" class="ui-empty">{{ t('analyses.loading') }}</div>
    <div v-else-if="notFoundOrDenied" class="analysis-state ui-canvas state--error">
      <ResourceNotFoundCard kind="analysis" />
    </div>
    <div v-else-if="error || !analysis" class="analysis-state ui-canvas state--error">
      <div class="ui-empty">
        <p class="state--error" role="alert">{{ t('analyses.failed') }}</p>
        <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="ui-btn">
          {{ t('accessDenied.backToDocuments') }}
        </RouterLink>
      </div>
    </div>
    <template v-else>
      <header class="detail-header ui-page-header">
        <div class="ui-page-header__main">
          <div class="ui-eyebrow">
            <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" data-e2e="analysis-back-to-library">
              {{ t('docs.title') }}
            </RouterLink>
            <span class="eyebrow-sep" aria-hidden="true">/</span>
            <span class="ui-chip ui-chip--label" :class="STATUS_CHIP[analysis.status]">{{
              analysis.status
            }}</span>
            <template v-if="previewPages.length">
              <span class="eyebrow-sep" aria-hidden="true">·</span>
              <span>{{ blockCount }}</span>
            </template>
            <!-- The way to the document is navigation: it sits with the trail,
                 the row of buttons keeps the actions on the analysis. -->
            <span class="eyebrow-sep" aria-hidden="true">·</span>
            <RouterLink
              :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: analysis.documentId } }"
              class="eyebrow-link"
              data-e2e="analysis-open-document"
            >
              {{ t('analyses.openDocument') }}
            </RouterLink>
          </div>
          <h1 class="ui-title" :title="analysis.documentFilename || analysis.documentId">
            {{ analysis.documentFilename || analysis.documentId }}
          </h1>
        </div>
        <div class="detail-actions">
          <!-- Docling's confidence in what it read: the way into its panel. -->
          <ConfidenceChip
            v-if="confidence"
            :confidence="confidence"
            :open="confidenceOpen"
            @toggle="confidenceOpen = !confidenceOpen"
          />
          <!-- How many pages were checked against the PDF (#459). -->
          <PageReviewProgress />
          <button
            v-if="askAvailable"
            class="ui-btn"
            :class="{ 'detail-ask--open': askOpen }"
            type="button"
            data-e2e="ask-tab"
            :aria-expanded="askOpen"
            @click="askOpen = !askOpen"
          >
            <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />
            </svg>
            {{ t('ask.title') }}
            <span v-if="askThread.turns.length" class="detail-ask-count">{{
              askThread.turns.length
            }}</span>
          </button>
          <!-- An analysis that can be edited is editable from the start: the
               status, undo, history and save sit here, with no mode to enter. -->
          <AnalysisEditorToolbar
            v-if="editing"
            :history-open="historyOpen"
            :can-edit="canEditDocument"
            @toggle-history="historyOpen = !historyOpen"
          >
            <DownloadDropdown
              :doc-id="analysis.documentId"
              :analysis-id="analysis.id"
              :edited="true"
            />
          </AnalysisEditorToolbar>
          <DownloadDropdown
            v-else
            :doc-id="analysis.documentId"
            :analysis-id="analysis.id"
            :edited="false"
          />
        </div>
      </header>
      <AnalysisWorkspace
        v-model:ask-open="askOpen"
        v-model:history-open="historyOpen"
        v-model:confidence-open="confidenceOpen"
        :analysis="analysis"
        :editing="editing"
        :can-edit="canEditDocument"
        :focus-ref="focusRef"
        :page="page"
        :loading="contentLoading"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { fetchAnalysis, fetchAnalysisSummaries } from '../features/analysis'
import { useAuthStore } from '../features/auth'
import { fetchDocument, fetchDocumentPages } from '../features/document'
import type { Analysis, AnalysisStatus, AnalysisSummary, Document, Page } from '../shared/types'
import { useI18n } from '../shared/i18n'
import { isNotFoundOrAccessError } from '@/shared/api/http'
import { PageReviewProgress } from '@/features/page-review'
import { ROUTES } from '../shared/routing/names'
import { ResourceNotFoundCard } from '../shared/ui'
import DownloadDropdown from '../features/document/ui/DownloadDropdown.vue'
import {
  AnalysisEditorToolbar,
  AnalysisWorkspace,
  parseAnalysisPages,
} from '../features/analysis-editor'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useAskStore } from '../features/ask'
import { ConfidenceChip, parseConfidence } from '../features/confidence'

// One chip tone per lifecycle state, as in the analysis library.
const STATUS_CHIP: Readonly<Record<AnalysisStatus, string>> = {
  PENDING: 'ui-chip--warning',
  RUNNING: 'ui-chip--info',
  COMPLETED: 'ui-chip--success',
  FAILED: 'ui-chip--error',
}

const props = defineProps<{ id: string; focusRef?: string; page?: number }>()
const { t } = useI18n()
const authStore = useAuthStore()
const analysis = ref<Analysis | null>(null)
const doc = ref<Document | null>(null)
const loading = ref(true)
/** Only the frame (page sizes) is on screen: the content is still downloading. */
const contentLoading = ref(true)
const error = ref(false)
const notFoundOrDenied = ref(false)
const askThread = useAskStore()
const featureFlags = useFeatureFlagStore()
const canEditDocument = computed(() => doc.value?.canEdit ?? authStore.can('document:write'))
/**
 * There is no edit mode to enter: an analysis that can be edited (the editor
 * is on, the analysis is complete, kept its Docling document, and the caller
 * has write capability on the document) is editable as soon as it is on
 * screen. Any other is shown read only.
 */
const editing = computed(
  () =>
    featureFlags.isEnabled('analysisEditor') &&
    analysis.value?.status === 'COMPLETED' &&
    Boolean(analysis.value.hasDocumentJson) &&
    canEditDocument.value,
)
/** Ask is shown, and the backend can at least say where the document speaks of a question. */
const askAvailable = computed(() => featureFlags.isEnabled('askPanel'))
/** The history drawer; the toolbar's History button toggles it. */
const historyOpen = ref(false)
/** The Ask panel; the header's Ask button toggles it. */
const askOpen = ref(false)
/** The confidence panel; the header's chip toggles it. Absent without scores. */
const confidenceOpen = ref(false)
const confidence = computed(() => parseConfidence(analysis.value?.confidenceJson))
const previewPages = computed<Page[]>(() => parseAnalysisPages(analysis.value))
const blockCount = computed(() => {
  const n = previewPages.value.reduce((sum, page) => sum + page.elements.length, 0)
  return n === 1 ? t('analysisEditor.blocksOne') : t('analysisEditor.blocksMany', { n })
})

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
  } catch (e) {
    if (isNotFoundOrAccessError(e)) {
      notFoundOrDenied.value = true
    }
    return null
  }
}

async function loadDocument(documentId: string): Promise<Document | null> {
  try {
    if (typeof fetchDocument !== 'function') return null
    return await fetchDocument(documentId)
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
  const frameDocId = analysis.value?.documentId ?? null
  const frameDocPromise = frameDocId ? loadDocument(frameDocId) : null
  // A failed full request must not leave the frame posing as a saved analysis.
  const full = await loadFullAnalysis(props.id)
  if (full) {
    doc.value =
      frameDocPromise && full.documentId === frameDocId
        ? await frameDocPromise
        : await loadDocument(full.documentId)
  } else {
    doc.value = null
  }
  analysis.value = full
  error.value = analysis.value === null
  loading.value = false
  contentLoading.value = false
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
  flex-basis: 280px;
}
.ui-eyebrow .eyebrow-link {
  color: var(--accent-text);
}
.ui-eyebrow .eyebrow-link:hover {
  color: var(--accent-text);
  text-decoration: underline;
}
.detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  margin-left: auto;
}
.detail-ask--open {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}
.detail-ask-count {
  min-width: 18px;
  box-sizing: border-box;
  padding: 0 5px;
  border-radius: var(--radius-pill);
  background: var(--accent-muted);
  color: var(--accent-text);
  font:
    600 11px/16px var(--font-mono),
    monospace;
  text-align: center;
}
.analysis-state {
  display: flex;
  flex: 1;
  min-height: 0;
  align-items: center;
  justify-content: center;
  padding: 24px;
}
.state--error {
  color: var(--error);
}
</style>
