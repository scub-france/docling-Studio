<template>
  <div class="workspace-page">
    <!-- Loading doc -->
    <div v-if="loadingDoc" class="workspace-loading">
      <span class="spinner" />
    </div>

    <!-- Doc error -->
    <div v-else-if="docError" class="workspace-error">
      <p>{{ docError }}</p>
      <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="back-link">
        ← {{ t('workspace.backToLibrary') }}
      </RouterLink>
    </div>

    <template v-else-if="doc">
      <DocWorkspaceHeader :doc="doc">
        <template #actions>
          <p
            v-if="launchError"
            class="analyze-error"
            role="alert"
            :title="launchError"
            data-e2e="workspace-analysis-error"
          >
            {{ launchError }}
          </p>
          <template v-if="uiStrategy.showWorkspaceAnalysisToolbar">
            <button
              type="button"
              class="open-analysis-btn"
              :disabled="!docAnalyses.length"
              :title="analysisButtonLabel"
              data-e2e="workspace-open-analysis"
              @click="openDocAnalyses"
            >
              {{ analysisButtonLabel }}
            </button>
            <button
              type="button"
              class="analyze-btn"
              :disabled="analysisStore.running"
              data-e2e="workspace-new-analysis"
              @click="onLaunchAnalysis"
            >
              {{ t('newAnalysis.title') }}
            </button>
          </template>
          <AnalysisImportButton
            v-if="uiStrategy.showWorkspaceImportAction"
            :document-id="id"
            @imported="onAnalysisImported"
          />
          <DocumentActionsMenu
            :document-id="id"
            :start-disabled="analysisStore.running"
            @start="onLaunchAnalysis"
            @imported="onAnalysisImported"
            @delete="onDeleteDocument"
          />
        </template>
      </DocWorkspaceHeader>
      <AnalysisProgressBar v-if="runningAnalysis" :analysis="runningAnalysis" />

      <div class="viewer-content" data-e2e="document-viewer">
        <PagePreviewWithOverlay
          v-if="pages.length"
          :document-id="id"
          :pages="pages"
          :current-page="currentPage"
          :hidden-types="NO_HIDDEN_TYPES"
          :show-labels="false"
          @update:current-page="(p) => (currentPage = p)"
        />
        <p v-else-if="pagesFailed" class="viewer-state viewer-state--error">
          {{ t('workspace.previewUnavailable') }}
        </p>
        <div v-else class="viewer-state"><span class="spinner" /></div>
      </div>

      <DocumentAnalysisPickerModal
        :open="pickerOpen"
        :filename="doc.filename"
        :analyses="docAnalyses"
        @select="onSelectAnalysis"
        @close="pickerOpen = false"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import type { AnalysisSummary, Document, Page } from '../shared/types'
import { deleteDocument, fetchDocument, fetchDocumentPages } from '../features/document/api'
import {
  AnalysisImportButton,
  DocumentAnalysisPickerModal,
  resolveDocumentAnalysisAction,
  sortAnalysesNewestFirst,
  useAnalysisStore,
} from '../features/analysis'
import { fetchDocumentAnalysisSummaries } from '../features/analysis/api'
import { useDocsUiStrategy } from '../features/feature-flags'
import { DocumentActionsMenu } from '../features/document'
import { useCrumbs } from '../shared/breadcrumb/store'
import { truncate } from '../shared/breadcrumb/text'
import type { Crumb } from '../shared/breadcrumb/types'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import AnalysisProgressBar from '../features/analysis/ui/AnalysisProgressBar.vue'
import DocWorkspaceHeader from '../features/document/ui/DocWorkspaceHeader.vue'
import PagePreviewWithOverlay from '../features/document/ui/PagePreviewWithOverlay.vue'
import { reactToOutcome } from './DocWorkspacePage.logic'

// #352 — the document shows in the Parse view's viewer, without boxes.
const NO_HIDDEN_TYPES: ReadonlySet<string> = new Set()

const props = defineProps<{ id: string }>()

const { t } = useI18n()
const router = useRouter()
const analysisStore = useAnalysisStore()
const uiStrategy = useDocsUiStrategy()

const doc = ref<Document | null>(null)
const loadingDoc = ref(true)
const docError = ref<string | null>(null)
const currentPage = ref(1)
const launchError = ref<string | null>(null)
const pages = ref<Page[]>([])
const pagesFailed = ref(false)
const docAnalyses = ref<AnalysisSummary[]>([])
const pickerOpen = ref(false)

const analysisButtonLabel = computed(() => {
  const count = docAnalyses.value.length
  if (count === 0) return t('docs.noAnalysesYet')
  if (count === 1) return t('docs.openAnalysis')
  return t('docs.selectAnalysis', { n: count })
})

function openDocAnalyses(): void {
  const action = resolveDocumentAnalysisAction(docAnalyses.value)
  if (action.kind === 'direct') {
    router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: action.analysis.id } })
  } else if (action.kind === 'picker') {
    pickerOpen.value = true
  }
}

function onSelectAnalysis(analysisId: string): void {
  pickerOpen.value = false
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysisId } })
}

async function onLaunchAnalysis(): Promise<void> {
  if (analysisStore.running) return
  launchError.value = null
  try {
    await analysisStore.run(props.id)
  } catch {
    // Reported through `analysisStore.lastOutcome`, like every other failure.
  }
}

function onAnalysisImported(analysisId: string): void {
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysisId } })
}

async function onDeleteDocument(): Promise<void> {
  if (!window.confirm(`${t('docs.delete')} "${doc.value?.filename ?? props.id}"?`)) return
  await deleteDocument(props.id)
  router.push({ name: ROUTES.DOCS_LIBRARY })
}

// #342 — when the analysis run ends, open the analysis it produced, or say
// why it failed. `reactToOutcome` ignores runs of another document.
watch(
  () => analysisStore.lastOutcome,
  (outcome) => {
    const reaction = reactToOutcome(outcome, props.id)
    if (reaction.kind === 'open') {
      router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: reaction.analysisId } })
    } else if (reaction.kind === 'error') {
      launchError.value = reaction.reason
        ? t('newAnalysis.failedWithReason', { reason: reaction.reason })
        : t('newAnalysis.failed')
    }
  },
)

const crumbs = computed<Crumb[]>(() => [
  { kind: 'link', label: t('breadcrumb.studio'), to: { name: ROUTES.HOME } },
  {
    kind: 'link',
    label: doc.value ? truncate(doc.value.filename, 40) : truncate(props.id, 40),
    to: { name: ROUTES.DOC_WORKSPACE, params: { id: props.id } },
  },
])
useCrumbs(crumbs)

// #344 — the analysis running on this document, whose progress shows under the header.
const runningAnalysis = computed(() => {
  const analysis = analysisStore.currentAnalysis
  return analysisStore.running && analysis?.documentId === props.id ? analysis : null
})

async function loadDoc(): Promise<void> {
  loadingDoc.value = true
  docError.value = null
  doc.value = null
  const requestedId = props.id
  try {
    const fetched = await fetchDocument(requestedId)
    if (requestedId !== props.id) return
    doc.value = fetched
  } catch (e) {
    if (requestedId !== props.id) return
    docError.value = (e as Error).message || 'Failed to load document'
  } finally {
    if (requestedId === props.id) loadingDoc.value = false
  }
}

// The viewer needs each page's size to lay out its frames before any analysis.
async function loadPages(): Promise<void> {
  pages.value = []
  pagesFailed.value = false
  const requestedId = props.id
  try {
    const fetched = await fetchDocumentPages(requestedId)
    if (requestedId !== props.id) return
    pages.value = fetched
    pagesFailed.value = fetched.length === 0
  } catch {
    if (requestedId === props.id) pagesFailed.value = true
  }
}

async function loadAnalyses(): Promise<void> {
  const requestedId = props.id
  pickerOpen.value = false
  try {
    const fetched = await fetchDocumentAnalysisSummaries(requestedId)
    if (requestedId !== props.id) return
    docAnalyses.value = sortAnalysesNewestFirst(fetched)
  } catch {
    if (requestedId === props.id) docAnalyses.value = []
  }
}

onMounted(async () => {
  await Promise.all([loadDoc(), loadPages(), loadAnalyses()])
})

watch(
  () => props.id,
  (newId, oldId) => {
    if (newId !== oldId) loadDoc()
    if (newId !== oldId) loadPages()
    if (newId !== oldId) void loadAnalyses()
    if (newId !== oldId) currentPage.value = 1
    if (newId !== oldId) launchError.value = null
  },
)
</script>

<style scoped>
.workspace-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.workspace-loading,
.workspace-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  gap: 12px;
  color: var(--text-muted);
  font-size: 13px;
}

.workspace-error {
  color: var(--error);
}

.back-link {
  font-size: 13px;
  color: var(--text-secondary);
  text-decoration: none;
}

.back-link:hover {
  color: var(--text);
}

.viewer-content {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 12px 16px;
}

.viewer-state {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  margin: 0;
  color: var(--text-muted);
  font-size: 13px;
}

.viewer-state--error {
  color: var(--error);
}

.open-analysis-btn {
  padding: 7px 12px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent);
  color: #09090b;
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.open-analysis-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.open-analysis-btn:disabled {
  border-color: var(--border);
  background: var(--bg-elevated);
  color: var(--text-muted);
  cursor: not-allowed;
}

.analyze-btn {
  padding: 7px 12px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent-muted);
  color: var(--accent);
  cursor: pointer;
  font-size: 12px;
  white-space: nowrap;
}

.analyze-btn:disabled {
  opacity: 0.5;
  cursor: default;
}

.analyze-error {
  max-width: 360px;
  margin: 0;
  overflow: hidden;
  color: var(--error);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.spinner {
  width: 28px;
  height: 28px;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
