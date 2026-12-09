<template>
  <section class="analysis-detail">
    <div v-if="loading" class="ui-empty">{{ t('analyses.loading') }}</div>
    <div v-else-if="error || !analysis" class="ui-empty state--error">
      {{ t('analyses.failed') }}
    </div>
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
            <button
              v-if="askAvailable"
              class="ui-btn"
              :class="{ 'detail-ask--open': askOpen }"
              type="button"
              data-e2e="ask-tab"
              :aria-expanded="askOpen"
              @click="askOpen = !askOpen"
            >
              <svg
                width="15"
                height="15"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />
              </svg>
              {{ t('ask.tab') }}
              <span v-if="reasoning.turns.length" class="detail-ask-count">{{
                reasoning.turns.length
              }}</span>
            </button>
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
              @click="openEditor()"
            >
              {{ t('workspace.editAnalysis') }}
            </button>
          </template>
        </div>
      </header>
      <AnalysisEditor
        v-if="editing"
        v-model:history-open="historyOpen"
        v-model:view="sceneView"
        v-model:structure-open="structureOpen"
        :document-id="analysis.documentId"
        :analysis-id="analysis.id"
        :preview-pages="previewPages"
        :initial-ref="editRef"
      />
      <AnalysisViewer
        v-else
        v-model:ask-open="askOpen"
        v-model:view="sceneView"
        v-model:structure-open="structureOpen"
        :analysis="analysis"
        :focus-ref="focusRef"
        :page="page"
        :loading="contentLoading"
        :can-edit="editorEnabled && analysis.hasDocumentJson"
        @edit="openEditor"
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
import { STORAGE_KEYS } from '../shared/storage/keys'
import { ROUTES } from '../shared/routing/names'
import DownloadDropdown from '../features/document/ui/DownloadDropdown.vue'
import {
  AnalysisEditor,
  AnalysisEditorToolbar,
  AnalysisViewer,
  parseAnalysisPages,
  useAnalysisEditorStore,
  type SceneView,
} from '../features/analysis-editor'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useReasoningStore } from '../features/reasoning'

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
/** Only the frame (page sizes) is on screen: the content is still downloading. */
const contentLoading = ref(true)
const error = ref(false)
const editMode = ref(false)
/** The element the editor opens on, when Edit came from the read view's info bar. */
const editRef = ref<string | undefined>()
const editorStore = useAnalysisEditorStore()
const reasoning = useReasoningStore()
const featureFlags = useFeatureFlagStore()
const editorEnabled = computed(() => featureFlags.isEnabled('analysisEditor'))
const editing = computed(() => editMode.value && editorEnabled.value)
/** Ask is offered on the read view only, as the old Ask tab was. */
const askAvailable = computed(() => featureFlags.isEnabled('reasoning'))
/** The editor's history drawer; the toolbar's History button toggles it. */
const historyOpen = ref(false)
/** The read view's Ask drawer; the header's Ask button toggles it. */
const askOpen = ref(false)
/** The view of the scene: Edit and Inspect swap the scene, not the way it is looked at. */
const sceneView = ref<SceneView>('page')
/** The structure drawer, as it was left: open or closed, in both modes. */
const structureOpen = ref(readStructureOpen())
function readStructureOpen(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEYS.structureOpen) === 'on'
  } catch {
    return false
  }
}
watch(structureOpen, (open) => {
  try {
    localStorage.setItem(STORAGE_KEYS.structureOpen, open ? 'on' : 'off')
  } catch {
    // Storage can be unavailable (private mode): the drawer still works for this visit.
  }
})
const previewPages = computed<Page[]>(() => parseAnalysisPages(analysis.value))
const pageCount = computed(() => {
  const n = previewPages.value.length
  return n === 1 ? t('analysisEditor.pagesOne') : t('analysisEditor.pagesMany', { n })
})
const blockCount = computed(() => {
  const n = previewPages.value.reduce((sum, page) => sum + page.elements.length, 0)
  return n === 1 ? t('analysisEditor.blocksOne') : t('analysisEditor.blocksMany', { n })
})

function openEditor(selfRef?: string): void {
  editRef.value = selfRef
  askOpen.value = false
  editMode.value = true
}

function closeEditor(): void {
  if (editorStore.hasUnsavedChanges && !window.confirm(t('analysisEditor.leaveConfirm'))) return
  editMode.value = false
  editRef.value = undefined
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
  contentLoading.value = false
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
    600 10px/16px var(--font-mono),
    monospace;
  text-align: center;
}
.state--error {
  color: var(--error);
}
</style>
