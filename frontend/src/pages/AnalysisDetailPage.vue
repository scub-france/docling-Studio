<template>
  <section class="analysis-detail">
    <div v-if="loading" class="ui-empty">{{ t('analyses.loading') }}</div>
    <div v-else-if="error || !analysis" class="ui-empty state--error">
      {{ t('analyses.failed') }}
    </div>
    <template v-else>
      <header class="detail-header ui-page-header">
        <div class="ui-page-header__main">
          <!-- The trail is navigation only: where the analysis belongs. -->
          <nav class="ui-eyebrow detail-trail" :aria-label="t('analyses.trail')">
            <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" data-e2e="analysis-back-to-library">
              {{ t('docs.title') }}
            </RouterLink>
            <span class="eyebrow-sep" aria-hidden="true">/</span>
            <RouterLink
              :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: analysis.documentId } }"
              class="trail-document"
              :title="documentName"
              data-e2e="analysis-open-document"
            >
              {{ documentName }}
            </RouterLink>
          </nav>
          <div class="detail-title">
            <h1 class="ui-title" :title="title">{{ title }}</h1>
            <!-- A finished analysis needs no badge: only a state to wait for, or a failure, shows. -->
            <AnalysisStatusChip
              v-if="analysis.status !== 'COMPLETED'"
              :analysis="analysis"
              hook="analysis-detail-status"
            />
          </div>
        </div>
        <div class="detail-actions">
          <!-- How many pages were checked against the PDF (#459): a state, not a button. -->
          <PageReviewProgress />
          <!-- The panels beside the document, side by side: confidence, Ask, history. -->
          <div class="detail-panels">
            <ConfidenceChip
              v-if="confidence"
              :confidence="confidence"
              :open="confidenceOpen"
              @toggle="confidenceOpen = !confidenceOpen"
            />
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
            <!-- An analysis that can be edited is editable from the start: history
                 opens with the panels, then undo, redo and save, with no mode to enter. -->
            <AnalysisEditorToolbar
              v-if="editing"
              :history-open="historyOpen"
              @toggle-history="historyOpen = !historyOpen"
            />
          </div>
          <DownloadDropdown
            :doc-id="analysis.documentId"
            :analysis-id="analysis.id"
            :edited="editing"
          />
        </div>
      </header>
      <AnalysisWorkspace
        v-model:ask-open="askOpen"
        v-model:history-open="historyOpen"
        v-model:confidence-open="confidenceOpen"
        :analysis="analysis"
        :editing="editing"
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
import { fetchDocumentPages } from '../features/document'
import type { Analysis, AnalysisSummary, Page } from '../shared/types'
import { useI18n } from '../shared/i18n'
import { appLocale } from '../shared/appConfig'
import { PageReviewProgress } from '@/features/page-review'
import { ROUTES } from '../shared/routing/names'
import DownloadDropdown from '../features/document/ui/DownloadDropdown.vue'
import { AnalysisEditorToolbar, AnalysisWorkspace } from '../features/analysis-editor'
import { AnalysisStatusChip } from '../features/library'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useAskStore } from '../features/ask'
import { ConfidenceChip, parseConfidence } from '../features/confidence'

const props = defineProps<{ id: string; focusRef?: string; page?: number }>()
const { t } = useI18n()
const analysis = ref<Analysis | null>(null)
const loading = ref(true)
/** Only the frame (page sizes) is on screen: the content is still downloading. */
const contentLoading = ref(true)
const error = ref(false)
const askThread = useAskStore()
const featureFlags = useFeatureFlagStore()
/**
 * There is no edit mode to enter: an analysis that can be edited (the editor
 * is on, the analysis is complete and kept its Docling document) is editable
 * as soon as it is on screen. Any other is shown read only.
 */
const editing = computed(
  () =>
    featureFlags.isEnabled('analysisEditor') &&
    analysis.value?.status === 'COMPLETED' &&
    Boolean(analysis.value.hasDocumentJson),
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
const documentName = computed(() => analysis.value?.documentFilename || analysis.value?.documentId)
/** The page is one analysis of the document: named by its date, as in the document's list. */
const title = computed(() =>
  analysis.value
    ? t('analyses.titleOf', {
        date: new Intl.DateTimeFormat(appLocale.value, {
          dateStyle: 'medium',
          timeStyle: 'short',
        }).format(new Date(analysis.value.createdAt)),
      })
    : '',
)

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
  flex-basis: 240px;
}
/* Narrow headers keep the count of verified pages and drop its bar. */
@media (max-width: 1400px) {
  .detail-actions :deep(.review-bar) {
    display: none;
  }
}
.detail-trail {
  min-width: 0;
}
.detail-trail .trail-document {
  overflow: hidden;
  min-width: 0;
  color: var(--text-secondary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.detail-trail .trail-document:hover {
  color: var(--text);
  text-decoration: underline;
}
.detail-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}
.detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  margin-left: auto;
}
/* The panel toggles hold together; the gaps around them part them from the
 * state on their left and the download on their right. */
.detail-panels {
  display: flex;
  align-items: center;
  gap: 6px;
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
.state--error {
  color: var(--error);
}
</style>
