<template>
  <!-- STATE 1: No document selected — Import view -->
  <div v-if="!selectedDoc" class="import-page">
    <div class="import-center ui-pop">
      <img src="/logo.png" alt="Docling Studio" class="import-logo-img" />
      <h1 class="import-title">{{ t('studio.title') }}</h1>
      <p class="import-subtitle">{{ t('studio.subtitle') }}</p>
      <DocumentUpload />
      <div class="import-docs" v-if="documentStore.documents.length">
        <h2 class="ui-section-title import-docs-title">{{ t('studio.recentDocs') }}</h2>
        <DocumentList />
      </div>
    </div>
  </div>

  <!-- STATE 2 & 3: Document selected — Configurer / V&eacute;rifier -->
  <div v-else class="studio-page">
    <!-- Header: where we are and the document state, the modes, the actions -->
    <header class="ui-page-header studio-header">
      <div class="ui-page-header__main">
        <div class="ui-eyebrow studio-eyebrow">
          <span>{{ t('studio.title') }}</span>
          <span class="eyebrow-sep" aria-hidden="true">/</span>
          <span class="ui-chip ui-chip--label ui-chip--success">{{ t('studio.loaded') }}</span>
          <template v-if="analysisStore.currentAnalysis">
            <template v-if="analysisStore.currentAnalysis.status === 'COMPLETED'">
              <span class="eyebrow-sep" aria-hidden="true">·</span>
              <span>{{ selectedDoc.pageCount || '?' }} pages</span>
            </template>
            <template v-if="analysisStore.currentAnalysis.status === 'RUNNING'">
              <span class="eyebrow-sep" aria-hidden="true">·</span>
              <span class="ui-chip ui-chip--label ui-chip--accent">
                <span class="ui-chip__dot ui-pulse" />
                {{ t('studio.analysisRunning') }}
              </span>
              <span
                v-if="
                  analysisStore.currentAnalysis.progressTotal &&
                  analysisStore.currentAnalysis.progressTotal > 0
                "
                class="header-progress"
              >
                <span class="header-progress-track">
                  <span
                    class="header-progress-fill"
                    :style="{
                      width:
                        Math.min(
                          100,
                          Math.round(
                            ((analysisStore.currentAnalysis.progressCurrent ?? 0) /
                              analysisStore.currentAnalysis.progressTotal) *
                              100,
                          ),
                        ) + '%',
                    }"
                  />
                </span>
                <span
                  >{{ analysisStore.currentAnalysis.progressCurrent ?? 0 }}/{{
                    analysisStore.currentAnalysis.progressTotal
                  }}</span
                >
              </span>
            </template>
            <template v-if="analysisStore.currentAnalysis.status === 'FAILED'">
              <span class="eyebrow-sep" aria-hidden="true">·</span>
              <span class="ui-chip ui-chip--label ui-chip--error">
                <span class="ui-chip__dot" />
                {{ t('studio.failed') }}
              </span>
            </template>
          </template>
        </div>
        <h1 class="ui-title" :title="selectedDoc.filename">{{ selectedDoc.filename }}</h1>
      </div>

      <!-- Modes: a segmented control. Karate reads the `active` class. -->
      <div class="mode-toggle">
        <button
          type="button"
          class="toggle-btn"
          data-e2e="toggle-btn configure-btn"
          :class="{ active: mode === 'configure' }"
          :aria-pressed="mode === 'configure'"
          @click="mode = 'configure'"
        >
          <svg class="toggle-icon" v-bind="STROKE_ICON">
            <path d="M3 6h11M18 6h3M3 12h3M10 12h11M3 18h13M20 18h1" />
            <circle cx="16" cy="6" r="2" />
            <circle cx="8" cy="12" r="2" />
            <circle cx="18" cy="18" r="2" />
          </svg>
          {{ t('studio.configure') }}
        </button>
        <button
          type="button"
          class="toggle-btn"
          data-e2e="toggle-btn verify-btn"
          :class="{ active: mode === 'verify' }"
          :aria-pressed="mode === 'verify'"
          @click="mode = 'verify'"
          :disabled="!analysisStore.currentAnalysis"
        >
          <svg class="toggle-icon" v-bind="STROKE_ICON">
            <circle cx="12" cy="12" r="9" />
            <path d="m8.5 12 2.5 2.5 4.5-5" />
          </svg>
          {{ t('studio.verify') }}
        </button>
        <button
          v-if="chunkingEnabled"
          type="button"
          class="toggle-btn"
          data-e2e="toggle-btn prepare-btn"
          :class="{ active: mode === 'prepare' }"
          :aria-pressed="mode === 'prepare'"
          @click="mode = 'prepare'"
          :disabled="!analysisStore.currentAnalysis"
        >
          <svg class="toggle-icon" v-bind="STROKE_ICON">
            <rect x="4" y="4" width="6.5" height="6.5" rx="1.5" />
            <rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5" />
            <rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5" />
            <rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5" />
          </svg>
          {{ t('studio.prepare') }}
        </button>
        <button
          v-if="chunkingEnabled && ingestionEnabled && ingestionStore.available"
          type="button"
          class="toggle-btn"
          data-e2e="toggle-btn"
          :class="{ active: mode === 'ingest' }"
          :aria-pressed="mode === 'ingest'"
          @click="mode = 'ingest'"
          :disabled="!canIngest"
          :title="!canIngest ? t('ingestion.unavailable') : ''"
        >
          <svg class="toggle-icon" v-bind="STROKE_ICON">
            <path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" />
          </svg>
          {{ t('studio.ingest') }}
        </button>
        <button
          v-if="chunkingEnabled && ingestionEnabled && ingestionStore.available"
          type="button"
          class="toggle-btn"
          data-e2e="toggle-btn maintain-btn"
          :class="{ active: mode === 'maintain' }"
          :aria-pressed="mode === 'maintain'"
          @click="mode = 'maintain'"
          :disabled="!analysisStore.currentAnalysis"
        >
          <svg class="toggle-icon" v-bind="STROKE_ICON">
            <circle cx="6" cy="6" r="2.5" />
            <circle cx="18" cy="8" r="2.5" />
            <circle cx="10" cy="18" r="2.5" />
            <path d="M8.5 6.3 15.5 7.6M6.8 8.4l2.4 7.2M16.6 10.1l-5 6" />
          </svg>
          {{ t('studio.maintain') }}
        </button>
      </div>

      <div class="studio-actions">
        <button type="button" class="ui-btn" @click="addMore">
          <svg class="btn-icon" v-bind="STROKE_ICON"><path d="M12 5v14M5 12h14" /></svg>
          {{ t('studio.addFiles') }}
        </button>
        <!-- The one orange button of the screen. -->
        <button
          v-if="mode === 'configure'"
          type="button"
          class="ui-btn ui-btn--primary"
          data-e2e="run-btn"
          :disabled="analysisStore.running"
          @click="runAnalysis"
        >
          <span v-if="analysisStore.running" class="spinner-inline" aria-hidden="true" />
          <svg v-else class="btn-icon" v-bind="STROKE_ICON">
            <path
              d="M8 5.6v12.8a.8.8 0 0 0 1.2.7l10-6.4a.8.8 0 0 0 0-1.4l-10-6.4a.8.8 0 0 0-1.2.7Z"
            />
          </svg>
          {{ analysisStore.running ? t('studio.analyzing') : t('studio.run') }}
        </button>
      </div>
    </header>

    <!-- Main content area -->
    <div class="studio-main">
      <!-- Left: PDF Viewer -->
      <div class="pdf-viewer-panel">
        <div class="pdf-toolbar">
          <button
            type="button"
            class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
            :aria-label="t('workspace.pagePrev')"
            :title="t('workspace.pagePrev')"
            :disabled="currentPage <= 1"
            @click="currentPage--"
          >
            <svg class="btn-icon" v-bind="STROKE_ICON"><path d="m15 6-6 6 6 6" /></svg>
          </button>
          <input
            type="number"
            class="ui-input pdf-page-input"
            :aria-label="t('workspace.pageNumber')"
            :value="currentPage"
            @change="onPageInput"
            min="1"
            :max="selectedDoc.pageCount || 1"
          />
          <span class="pdf-page-total">/ {{ selectedDoc.pageCount || '?' }}</span>
          <button
            type="button"
            class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
            :aria-label="t('workspace.pageNext')"
            :title="t('workspace.pageNext')"
            :disabled="!selectedDoc.pageCount || currentPage >= selectedDoc.pageCount"
            @click="currentPage++"
          >
            <svg class="btn-icon" v-bind="STROKE_ICON"><path d="m9 6 6 6-6 6" /></svg>
          </button>
          <span class="pdf-separator" aria-hidden="true" />
          <span class="pdf-zoom">100%</span>
          <template v-if="hasAnalysisResults">
            <span class="pdf-separator" aria-hidden="true" />
            <button
              type="button"
              class="ui-btn ui-btn--sm visual-toggle"
              :class="{ active: visualMode }"
              :aria-pressed="visualMode"
              @click="visualMode = !visualMode"
            >
              <svg class="btn-icon" v-bind="STROKE_ICON">
                <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
                <circle cx="12" cy="12" r="2.8" />
              </svg>
              {{ t('studio.visual') }}
            </button>
          </template>
        </div>
        <!-- The page sits on the dotted stage as a sheet. -->
        <div class="pdf-image-area ui-canvas">
          <div class="pdf-image-wrapper">
            <PdfPagePreview
              :document-id="selectedDoc.id"
              :page="currentPage"
              class="pdf-image"
              data-e2e="pdf-image"
              @ready="onPdfPageReady"
            />
            <BboxOverlay
              v-if="(visualMode || mode === 'prepare') && hasAnalysisResults"
              ref="bboxOverlayRef"
              :image-el="pdfPageEl"
              :page-data="currentPageData"
              :highlighted-index="highlightedElementIndex"
              :highlighted-bboxes="highlightedChunkBboxes"
              @highlight-element="highlightedElementIndex = $event"
            />
          </div>
        </div>
      </div>

      <!-- Resize handle -->
      <div class="resize-handle" @mousedown="onResizeStart">
        <div class="resize-grip" />
      </div>

      <!-- Right: Config or Results panel. Each mode settles in (`ui-pop`). -->
      <div class="right-panel" :style="{ width: rightPanelWidth + 'px' }">
        <!-- CONFIGURER MODE -->
        <div v-if="mode === 'configure'" class="config-panel ui-pop" data-e2e="config-panel">
          <section class="config-section">
            <h2 class="ui-section-title">{{ t('config.model') }}</h2>
            <div class="model-card">
              <span class="model-name">Docling</span>
              <span class="model-id">docling-latest</span>
            </div>
          </section>

          <!-- Pipeline options -->
          <section class="config-section">
            <h2 class="ui-section-title">{{ t('config.pipeline') }}</h2>

            <PipelineOptionToggle
              v-model="pipelineOptions.do_ocr"
              :label="t('config.ocr')"
              :hint="t('config.ocrHint')"
            />

            <PipelineOptionToggle
              v-model="pipelineOptions.do_table_structure"
              :label="t('config.tableStructure')"
              :hint="t('config.tableStructureHint')"
            />

            <div class="config-sub-option" v-if="pipelineOptions.do_table_structure">
              <label class="ui-label" for="studio-table-mode">{{ t('config.tableMode') }}</label>
              <select
                id="studio-table-mode"
                class="ui-select"
                data-e2e="config-select"
                v-model="pipelineOptions.table_mode"
              >
                <option value="accurate">{{ t('config.tableModeAccurate') }}</option>
                <option value="fast">{{ t('config.tableModeFast') }}</option>
              </select>
            </div>
          </section>

          <!-- Enrichment options -->
          <section class="config-section">
            <h2 class="ui-section-title">{{ t('config.enrichment') }}</h2>

            <PipelineOptionToggle
              v-model="pipelineOptions.do_code_enrichment"
              :label="t('config.codeEnrichment')"
              :hint="t('config.codeEnrichmentHint')"
            />

            <PipelineOptionToggle
              v-model="pipelineOptions.do_formula_enrichment"
              :label="t('config.formulaEnrichment')"
              :hint="t('config.formulaEnrichmentHint')"
            />
          </section>

          <!-- Picture options -->
          <section class="config-section">
            <h2 class="ui-section-title">{{ t('config.pictures') }}</h2>

            <PipelineOptionToggle
              v-model="pipelineOptions.do_picture_classification"
              :label="t('config.pictureClassification')"
              :hint="t('config.pictureClassificationHint')"
            />

            <PipelineOptionToggle
              v-model="pipelineOptions.do_picture_description"
              :label="t('config.pictureDescription')"
              :hint="t('config.pictureDescriptionHint')"
            />

            <PipelineOptionToggle
              v-model="pipelineOptions.generate_picture_images"
              :label="t('config.generatePictureImages')"
              :hint="t('config.generatePictureImagesHint')"
            />

            <PipelineOptionToggle
              v-model="pipelineOptions.generate_page_images"
              :label="t('config.generatePageImages')"
              :hint="t('config.generatePageImagesHint')"
            />

            <div
              class="config-sub-option"
              v-if="pipelineOptions.generate_picture_images || pipelineOptions.generate_page_images"
            >
              <label class="ui-label" for="studio-images-scale">{{
                t('config.imagesScale')
              }}</label>
              <select
                id="studio-images-scale"
                class="ui-select"
                v-model.number="pipelineOptions.images_scale"
              >
                <option :value="0.5">0.5x</option>
                <option :value="1.0">1.0x</option>
                <option :value="1.5">1.5x</option>
                <option :value="2.0">2.0x</option>
              </select>
            </div>
          </section>

          <!-- Documents list at bottom -->
          <section class="config-section config-docs">
            <h2 class="ui-section-title">{{ t('config.documents') }}</h2>
            <DocumentList />
          </section>
        </div>

        <!-- VERIFIER MODE -->
        <div v-if="mode === 'verify'" class="verify-panel ui-pop">
          <ResultTabs
            :current-page="currentPage"
            :highlighted-index="highlightedElementIndex"
            @highlight-element="highlightedElementIndex = $event"
          />
        </div>

        <!-- PREPARER MODE (feature-flipped) -->
        <div v-if="mode === 'prepare' && chunkingEnabled" class="prepare-panel ui-pop">
          <ChunkPanel
            :current-page="currentPage"
            :analysis-id="analysisStore.currentAnalysis?.id ?? null"
            :analysis-status="analysisStore.currentAnalysis?.status ?? null"
            :has-document-json="analysisStore.currentAnalysis?.hasDocumentJson ?? false"
            :chunks="analysisStore.currentChunks"
            @highlight-bboxes="highlightedChunkBboxes = $event"
          />
        </div>

        <!-- INGEST MODE -->
        <div v-if="mode === 'ingest'" class="ingest-panel-wrapper ui-pop">
          <IngestPanel
            :analysis-id="analysisStore.currentAnalysis?.id ?? null"
            :document-name="selectedDoc?.filename ?? ''"
            :chunk-count="analysisStore.currentChunks?.length ?? 0"
          />
        </div>

        <!-- MAINTAIN MODE -->
        <div v-if="mode === 'maintain'" class="maintain-panel ui-pop">
          <GraphView :doc-id="analysisStore.currentAnalysis?.documentId ?? null" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useDocumentStore } from '../features/document/store'
import { useAnalysisStore } from '../features/analysis/store'
import { useIngestionStore } from '../features/ingestion/store'
import { DocumentUpload, DocumentList, PdfPagePreview } from '../features/document'
import { ResultTabs } from '../features/analysis/index'
import BboxOverlay from '../features/analysis/ui/BboxOverlay.vue'
import GraphView from '../features/analysis/ui/GraphView.vue'
import PipelineOptionToggle from '../features/analysis/ui/PipelineOptionToggle.vue'
import { ChunkPanel } from '../features/chunking'
import { IngestPanel } from '../features/ingestion'
import { useFeatureFlag } from '../features/feature-flags'
import { useI18n } from '../shared/i18n'
import type { ChunkBbox, PipelineOptions } from '../shared/types'

// Attributes shared by the inline stroke icons of the page (Studio look:
// 24px grid, 1.8 stroke, current colour, hidden from assistive tech).
const STROKE_ICON = {
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  'stroke-width': 1.8,
  'stroke-linecap': 'round',
  'stroke-linejoin': 'round',
  'aria-hidden': 'true',
} as const

const route = useRoute()
const router = useRouter()
const documentStore = useDocumentStore()
const analysisStore = useAnalysisStore()
const ingestionStore = useIngestionStore()
const { t } = useI18n()
const chunkingEnabled = useFeatureFlag('chunking')
const ingestionEnabled = useFeatureFlag('ingestion')

const mode = ref('configure')
const currentPage = ref(1)
const visualMode = ref(false)
const highlightedElementIndex = ref(-1)
const highlightedChunkBboxes = ref<ChunkBbox[]>([])
const pdfPageEl = ref<HTMLElement | null>(null)
const bboxOverlayRef = ref<InstanceType<typeof BboxOverlay> | null>(null)

// --- Resizable right panel ---
const RIGHT_PANEL_MIN = 280
const RIGHT_PANEL_MAX_RATIO = 0.7
const rightPanelWidth = ref(380)
let resizing = false

function onResizeStart(e: MouseEvent) {
  e.preventDefault()
  resizing = true
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
  document.addEventListener('mousemove', onResizeMove)
  document.addEventListener('mouseup', onResizeEnd)
}

function onResizeMove(e: MouseEvent) {
  if (!resizing) return
  const maxWidth = window.innerWidth * RIGHT_PANEL_MAX_RATIO
  const newWidth = window.innerWidth - e.clientX
  rightPanelWidth.value = Math.max(RIGHT_PANEL_MIN, Math.min(newWidth, maxWidth))
}

function onResizeEnd() {
  resizing = false
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  document.removeEventListener('mousemove', onResizeMove)
  document.removeEventListener('mouseup', onResizeEnd)
  // Redraw bbox overlay after resize
  nextTick(() => bboxOverlayRef.value?.draw())
}

const pipelineOptions = reactive<PipelineOptions>({
  do_ocr: true,
  do_table_structure: true,
  table_mode: 'accurate',
  do_code_enrichment: false,
  do_formula_enrichment: false,
  do_picture_classification: false,
  do_picture_description: false,
  generate_picture_images: false,
  generate_page_images: false,
  images_scale: 1.0,
})

const canIngest = computed(() => {
  return (
    ingestionStore.available &&
    analysisStore.currentAnalysis?.status === 'COMPLETED' &&
    analysisStore.currentAnalysis?.chunksJson != null
  )
})

const hasAnalysisResults = computed(() => {
  return (
    analysisStore.currentAnalysis?.status === 'COMPLETED' && analysisStore.currentPages?.length > 0
  )
})

const currentPageData = computed(() => {
  if (!analysisStore.currentPages) return null
  return analysisStore.currentPages.find((p) => p.page_number === currentPage.value) || null
})

function onPdfPageReady(element: HTMLElement | null) {
  pdfPageEl.value = element
  nextTick(() => bboxOverlayRef.value?.draw())
}

const selectedDoc = computed(() => {
  return documentStore.documents.find((d) => d.id === documentStore.selectedId)
})

function onPageInput(e: Event) {
  const val = parseInt((e.target as HTMLInputElement).value)
  if (!val || val < 1) return
  const max = selectedDoc.value?.pageCount || val
  currentPage.value = Math.min(val, max)
}

async function runAnalysis() {
  if (!documentStore.selectedId) return
  await analysisStore.run(documentStore.selectedId, { ...pipelineOptions })
}

function addMore() {
  documentStore.selectedId = null
}

// Clear highlights when switching modes or pages
watch(mode, () => {
  highlightedElementIndex.value = -1
  highlightedChunkBboxes.value = []
})
watch(currentPage, () => {
  highlightedElementIndex.value = -1
  highlightedChunkBboxes.value = []
})

// Auto-switch to verify when analysis completes + refresh document data (pageCount)
watch(
  () => analysisStore.currentAnalysis?.status,
  (status) => {
    if (status === 'COMPLETED') {
      mode.value = 'verify'
      documentStore.load()
    }
  },
)

onMounted(async () => {
  await documentStore.load()
  analysisStore.load()
  if (ingestionEnabled.value) {
    ingestionStore.checkAvailability()
  }

  // Restore analysis from history via query param
  const analysisId = route.query.analysisId
  if (analysisId) {
    await analysisStore.select(analysisId as string)
    const analysis = analysisStore.currentAnalysis
    if (analysis) {
      documentStore.select(analysis.documentId)
      if (analysis.status === 'COMPLETED') {
        mode.value = 'verify'
      }
    }
    // Clean query param from URL
    router.replace({ query: {} })
  }
})

onBeforeUnmount(() => {
  analysisStore.stopPolling()
  document.removeEventListener('mousemove', onResizeMove)
  document.removeEventListener('mouseup', onResizeEnd)
})
</script>

<style scoped>
/* ===== IMPORT PAGE ===== */
/* Centred with an auto margin, not with align/justify: when the recent list
 * is taller than the screen, a centred flex child is cut off at the top. */
.import-page {
  display: flex;
  height: 100%;
  padding: 40px;
  overflow-y: auto;
}

.import-center {
  max-width: 480px;
  width: 100%;
  margin: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
}

.import-logo-img {
  width: 56px;
  height: 56px;
  object-fit: contain;
  margin-bottom: 4px;
  border-radius: var(--radius-lg);
}

.import-title {
  font-size: 22px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--text);
  text-align: center;
}

.import-subtitle {
  margin-bottom: 8px;
  color: var(--text-secondary);
  font-size: 14px;
  line-height: 1.6;
  text-align: center;
}

.import-docs {
  width: 100%;
  margin-top: 20px;
}

.import-docs-title {
  margin-bottom: 10px;
}

/* ===== STUDIO PAGE ===== */
.studio-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* --- Header --- */
.eyebrow-sep {
  color: var(--text-faint);
}

/* Batch progress in the eyebrow: a slim bar and the pages done, in mono. */
.header-progress {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.header-progress-track {
  width: 64px;
  height: 3px;
  overflow: hidden;
  border-radius: var(--radius-pill);
  background: var(--bg-hover);
}

.header-progress-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transition: width 280ms var(--ease-out);
}

/* Segmented control: the active mode is a raised surface on the well. */
.mode-toggle {
  display: flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.toggle-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 12px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color var(--transition),
    box-shadow var(--transition),
    color var(--transition);
}

.toggle-icon {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}

.toggle-btn:hover:not(:disabled) {
  color: var(--text);
}

.toggle-btn.active {
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.toggle-btn.active .toggle-icon {
  color: var(--accent-text);
}

.toggle-btn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.toggle-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.studio-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.btn-icon {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}

/* Spinner on a button: drawn in the button's own ink, so it reads on the
   orange primary as well as on a default button. */
.spinner-inline {
  width: 13px;
  height: 13px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

/* --- Main content --- */
.studio-main {
  flex: 1;
  display: flex;
  min-height: 0;
  overflow: hidden;
}

/* PDF Viewer fills remaining space */
.pdf-viewer-panel {
  flex: 1;
  min-width: 200px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.pdf-toolbar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
  height: 44px;
  padding: 0 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.pdf-page-input {
  width: 44px;
  height: 28px;
  padding: 0 4px;
  border-radius: var(--radius-sm);
  font-family: var(--font-mono);
  font-size: 12px;
  text-align: center;
  -moz-appearance: textfield;
}

.pdf-page-input::-webkit-outer-spin-button,
.pdf-page-input::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.pdf-page-total,
.pdf-zoom {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.pdf-page-total {
  margin: 0 2px 0 4px;
}

.pdf-separator {
  width: 1px;
  height: 18px;
  margin: 0 8px;
  background: var(--border);
}

/* Pressed: the overlay is drawn on the page. */
.visual-toggle.active {
  border-color: transparent;
  background: var(--accent-muted);
  box-shadow: none;
  color: var(--accent-text);
}

.visual-toggle.active:hover:not(:disabled) {
  border-color: transparent;
  background: var(--accent-muted);
}

.pdf-image-area {
  flex: 1;
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding: 32px 24px;
  overflow: auto;
}

.pdf-image-wrapper {
  position: relative;
  display: inline-block;
  width: min(100%, 900px);
  max-width: 100%;
}

/* The page is a sheet: the paper stays white in both themes (it is the PDF),
   lifted by the page shadow. */
.pdf-image {
  display: block;
  max-width: 100%;
  height: auto;
  border-radius: 2px;
  box-shadow: var(--shadow-page);
}

/* Resize handle: a hairline that turns orange when grabbed. */
.resize-handle {
  position: relative;
  z-index: 5;
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 7px;
  margin: 0 -3px;
  cursor: col-resize;
}

.resize-handle::before {
  content: '';
  position: absolute;
  top: 0;
  bottom: 0;
  left: 3px;
  width: 1px;
  background: var(--border);
  transition: background-color var(--transition);
}

.resize-handle:hover::before,
.resize-handle:active::before {
  background: var(--accent);
}

.resize-grip {
  position: relative;
  width: 4px;
  height: 28px;
  border-radius: var(--radius-pill);
  background: var(--accent);
  opacity: 0;
  transition: opacity var(--transition);
}

.resize-handle:hover .resize-grip,
.resize-handle:active .resize-grip {
  opacity: 1;
}

/* Right panel — width set via inline style */
.right-panel {
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  min-width: 280px;
  max-width: 70vw;
  overflow: hidden;
  background: var(--bg-surface);
}

/* --- Config panel --- */
.config-panel {
  display: flex;
  flex-direction: column;
  gap: 20px;
  height: 100%;
  padding: 20px;
  overflow-y: auto;
}

.config-section {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.config-section .ui-section-title {
  margin-bottom: 8px;
}

.config-section + .config-section {
  padding-top: 18px;
  border-top: 1px solid var(--border);
}

.model-card {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.model-name {
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
}

.model-id {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

/* A setting that belongs to the switch above it: indented under its label. */
.config-sub-option {
  margin: 4px 0 8px;
  padding-left: 42px;
}

.config-docs {
  margin-top: auto;
}

/* Verify / Prepare / Ingest / Maintain panels */
.verify-panel,
.prepare-panel,
.ingest-panel-wrapper,
.maintain-panel {
  height: 100%;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

@media (prefers-reduced-motion: reduce) {
  .header-progress-fill,
  .toggle-btn,
  .resize-handle::before,
  .resize-grip {
    transition: none;
  }
}
</style>
