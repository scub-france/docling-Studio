<template>
  <section class="analysis-detail">
    <div v-if="loading" class="ui-empty">{{ t('analyses.loading') }}</div>
    <div v-else-if="error || !analysis" class="ui-empty state--error">
      {{ t('analyses.failed') }}
    </div>
    <template v-else>
      <header class="detail-header ui-page-header">
        <!-- The document names the page. No status beside it: the page body
             already says when the analysis is running or failed. -->
        <div class="ui-page-header__main detail-title">
          <h1 class="ui-title" :title="documentName">{{ documentName }}</h1>
          <!-- How many pages were checked against the PDF (#459): a state of the
               document, so it sits beside its name, not among the actions. -->
          <PageReviewProgress />
        </div>
        <div class="detail-actions">
          <!-- The panels beside the document: confidence and Ask. -->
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
          </div>
          <!-- An analysis that can be edited is editable from the start: undo,
               redo and save sit here, with no mode to enter. -->
          <AnalysisEditorToolbar v-if="editing" />
          <!-- The rest, less often: the document, the history, the downloads, delete. -->
          <AnalysisActionsMenu
            :document-id="analysis.documentId"
            :analysis-id="analysis.id"
            :edited="editing"
            :history-count="editing ? editor.history.length : null"
            :history-open="historyOpen"
            @open-document="openDocument"
            @toggle-history="historyOpen = !historyOpen"
            @delete="deleteThisAnalysis"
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
import { useRouter } from 'vue-router'
import { fetchAnalysis, fetchAnalysisSummaries, useAnalysisStore } from '../features/analysis'
import { fetchDocumentPages } from '../features/document'
import type { Analysis, AnalysisSummary, Page } from '../shared/types'
import { useI18n } from '../shared/i18n'
import { PageReviewProgress } from '@/features/page-review'
import { ROUTES } from '../shared/routing/names'
import {
  AnalysisActionsMenu,
  AnalysisEditorToolbar,
  AnalysisWorkspace,
  useAnalysisEditorStore,
} from '../features/analysis-editor'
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
const router = useRouter()
const editor = useAnalysisEditorStore()
const analysisStore = useAnalysisStore()

function openDocument(): void {
  if (analysis.value)
    void router.push({ name: ROUTES.DOC_WORKSPACE, params: { id: analysis.value.documentId } })
}

/** Deletes the analysis on screen, once confirmed, and goes back to its document. */
async function deleteThisAnalysis(): Promise<void> {
  const current = analysis.value
  if (!current || !window.confirm(t('analyses.deleteConfirm'))) return
  // Through the store: an analysis still running is also the one it polls.
  if (!(await analysisStore.remove(current.id))) {
    window.alert(t('library.deleteFailed'))
    return
  }
  // The edits not yet saved went with the analysis: dropping them keeps the
  // editor from asking to leave a page that no longer exists.
  editor.discard()
  void router.push({ name: ROUTES.DOC_WORKSPACE, params: { id: current.documentId } })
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
/* The title gives way first, so the actions stay on their row when they grow
 * (a history count, the save buttons) instead of dropping under the title. */
.detail-header .ui-page-header__main {
  flex-basis: 240px;
}
/* The name and its review state on one line; the name gives way first. */
.detail-title {
  flex-direction: row;
  align-items: center;
  gap: 10px;
}
.detail-title > :not(.ui-title) {
  flex: none;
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
 * edit actions and the ⋯ menu on their right. */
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
