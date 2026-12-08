<template>
  <div
    class="result-tabs"
    data-e2e="result-tabs"
    v-if="store.currentAnalysis?.status === 'COMPLETED'"
  >
    <!-- Tabs as a segmented control, the page counter on the right. -->
    <div class="results-bar">
      <div class="tabs-header" data-e2e="tabs-header" role="tablist">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          role="tab"
          class="tab-btn"
          data-e2e="tab-btn"
          :class="{ active: activeTab === tab.id }"
          :aria-selected="activeTab === tab.id"
          @click="activeTab = tab.id"
        >
          {{ tab.label }}
        </button>
      </div>

      <div class="page-indicator" data-e2e="page-indicator" v-if="totalPages > 0">
        <span class="ui-chip page-chip">{{
          t('results.pageOf', { current: currentPage, total: totalPages })
        }}</span>
      </div>
    </div>

    <div class="tab-content">
      <!-- ELEMENTS VIEW — each bbox as a separate card -->
      <div v-if="activeTab === 'elements'" class="elements-list" data-e2e="elements-list">
        <div v-if="!currentElements.length" class="ui-empty elements-empty">
          {{ t('results.noElements') }}
        </div>
        <div
          v-for="(el, idx) in currentElements"
          :key="idx"
          class="element-card"
          data-e2e="element-card"
          :class="{ highlighted: highlightedIndex === idx }"
          @mouseenter="$emit('highlight-element', idx)"
          @mouseleave="$emit('highlight-element', -1)"
        >
          <div class="element-header">
            <!-- The type keeps its overlay colour on the dot only: as a text
                 colour most of the palette fails contrast on light surfaces. -->
            <span class="ui-chip ui-chip--label element-type">
              <span
                class="ui-chip__dot"
                :style="{ background: ELEMENT_COLORS[el.type] || ELEMENT_COLORS.text }"
              />
              {{ el.type }}
            </span>
            <span class="ui-chip ui-chip--label element-level" v-if="el.level"
              >L{{ el.level }}</span
            >
            <button
              v-if="el.content"
              type="button"
              class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm copy-btn copy-btn-element"
              :title="t('results.copy')"
              :aria-label="t('results.copy')"
              @click.stop="copyElement(idx, el.content)"
            >
              <svg
                v-if="!copiedElements[idx]"
                class="copy-icon"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <rect x="8" y="8" width="12" height="12" rx="2" />
                <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
              </svg>
              <svg
                v-else
                class="copy-icon copied"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="m5 12.5 4.5 4.5L19 7.5" />
              </svg>
            </button>
          </div>
          <div class="element-content" v-if="el.content">
            <MarkdownViewer v-if="el.type === 'table'" :content="el.content" />
            <pre v-else-if="el.type === 'code'" class="element-code">{{ el.content }}</pre>
            <span v-else>{{ el.content }}</span>
          </div>
          <div class="element-bbox">
            {{ el.bbox.map((v) => Math.round(v)).join(', ') }}
          </div>
        </div>
      </div>

      <!-- RAW MARKDOWN -->
      <div v-else-if="activeTab === 'markdown'" class="raw-markdown" data-e2e="raw-markdown">
        <button
          type="button"
          class="ui-btn ui-btn--icon ui-btn--sm copy-btn copy-btn-block"
          :title="t('results.copy')"
          :aria-label="t('results.copy')"
          @click="copyMarkdown"
        >
          <svg
            v-if="!copiedMarkdown"
            class="copy-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <rect x="8" y="8" width="12" height="12" rx="2" />
            <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
          </svg>
          <svg
            v-else
            class="copy-icon copied"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="m5 12.5 4.5 4.5L19 7.5" />
          </svg>
        </button>
        <pre class="raw-content" data-e2e="raw-content">{{ pageMarkdown }}</pre>
      </div>

      <!-- IMAGES -->
      <ImageGallery v-else-if="activeTab === 'images'" :pages="currentPageAsArray" />
    </div>
  </div>
  <div v-else-if="store.currentAnalysis?.status === 'RUNNING'" class="result-placeholder">
    <!-- Batch progress: a slim bar, the percent and the pages in mono -->
    <div
      v-if="store.currentAnalysis.progressTotal && store.currentAnalysis.progressTotal > 0"
      class="batch-progress"
    >
      <div class="batch-progress-head">
        <span class="batch-progress-title">{{ t('studio.analysisRunning') }}</span>
        <span class="batch-progress-percent">{{ progressPercent }}%</span>
      </div>
      <div
        class="batch-progress-track"
        role="progressbar"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="progressPercent"
        :aria-label="t('studio.analysisRunning')"
      >
        <div class="batch-progress-fill" :style="{ width: progressPercent + '%' }" />
      </div>
      <span class="batch-progress-sub">
        {{ store.currentAnalysis.progressCurrent ?? 0 }} /
        {{ store.currentAnalysis.progressTotal }} pages
      </span>
    </div>
    <!-- Fallback: no batch info -->
    <template v-else>
      <div class="spinner-large" />
      <span>{{ t('studio.analysisRunning') }}</span>
    </template>
  </div>
  <div
    v-else-if="store.currentAnalysis?.status === 'FAILED'"
    class="result-placeholder error"
    data-e2e="result-error"
    role="alert"
  >
    <svg
      class="placeholder-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v5M12 16h.01" />
    </svg>
    <span>{{ store.currentAnalysis.errorMessage || t('results.analysisFailed') }}</span>
  </div>
  <div v-else class="result-placeholder">
    <svg
      class="placeholder-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" />
      <path d="M14 3v5h5" />
      <circle cx="11.5" cy="14" r="2.5" />
      <path d="m13.5 16 2 2" />
    </svg>
    <span>{{ t('results.runAnalysis') }}</span>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, reactive } from 'vue'
import { useAnalysisStore } from '../store'
import MarkdownViewer from '@/shared/ui/MarkdownViewer.vue'
import ImageGallery from './ImageGallery.vue'
import { useI18n } from '../../../shared/i18n'
import type { PageElement } from '../../../shared/types'
import { ELEMENT_COLORS } from '@/shared/elementColors'

const props = defineProps({
  currentPage: { type: Number, default: 1 },
  highlightedIndex: { type: Number, default: -1 },
})

defineEmits(['highlight-element'])

const store = useAnalysisStore()
const { t } = useI18n()
const activeTab = ref('elements')

const tabs = computed(() => [
  { id: 'elements', label: t('results.elements') },
  { id: 'markdown', label: t('results.markdown') },
  { id: 'images', label: t('results.images') },
])

const totalPages = computed(() => store.currentPages.length)

const progressPercent = computed(() => {
  const a = store.currentAnalysis
  if (!a?.progressTotal || a.progressTotal <= 0) return 0
  return Math.min(100, Math.round(((a.progressCurrent ?? 0) / a.progressTotal) * 100))
})

const currentPageData = computed(() => {
  return store.currentPages.find((p) => p.page_number === props.currentPage) || null
})

const currentElements = computed(() => {
  return (currentPageData.value?.elements || []).filter((el) => el.content)
})

const currentPageAsArray = computed(() => {
  return currentPageData.value ? [currentPageData.value] : []
})

/** Build raw markdown content from page elements */
const pageMarkdown = computed(() => {
  const page = currentPageData.value
  if (!page) return ''

  return (page.elements || [])
    .map((el) => formatElement(el))
    .filter(Boolean)
    .join('\n\n')
})

function formatElement(el: PageElement) {
  if (!el.content) return ''
  const indent = '  '.repeat(Math.max(0, (el.level || 0) - 1))
  switch (el.type) {
    case 'title':
      return `# ${el.content}`
    case 'section_header': {
      const depth = Math.min(Math.max(el.level || 2, 2), 4)
      return `${'#'.repeat(depth)} ${el.content}`
    }
    case 'caption':
      return `${indent}*${el.content}*`
    case 'table':
      return el.content
    case 'formula':
      return `${indent}$$${el.content}$$`
    case 'code':
      return `${indent}\`\`\`\n${el.content}\n\`\`\``
    case 'list':
      return `${indent}- ${el.content}`
    default:
      return `${indent}${el.content}`
  }
}

// --- Copy to clipboard ---
const copiedMarkdown = ref(false)
const copiedElements: Record<number, boolean> = reactive({})

async function copyMarkdown() {
  try {
    await navigator.clipboard.writeText(pageMarkdown.value)
    copiedMarkdown.value = true
    setTimeout(() => {
      copiedMarkdown.value = false
    }, 1500)
  } catch {
    /* clipboard not available */
  }
}

async function copyElement(idx: number, content: string) {
  try {
    await navigator.clipboard.writeText(content)
    copiedElements[idx] = true
    setTimeout(() => {
      copiedElements[idx] = false
    }, 1500)
  } catch {
    /* clipboard not available */
  }
}
</script>

<style scoped>
.result-tabs {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.results-bar {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border);
}

/* Segmented control: the active tab is a raised surface on the well. */
.tabs-header {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.tab-btn {
  height: 26px;
  padding: 0 12px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color var(--transition),
    box-shadow var(--transition),
    color var(--transition);
}

.tab-btn:hover {
  color: var(--text);
}

.tab-btn.active {
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.tab-btn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.page-chip {
  font-family: var(--font-mono);
  font-size: 11px;
}

.tab-content {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px;
}

/* --- Elements list --- */
.elements-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.elements-empty {
  padding: 40px 16px;
}

/* A card per element; hovered or picked on the page, it turns amber like its
   box on the overlay. */
.element-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  cursor: default;
  transition:
    border-color var(--transition),
    background-color var(--transition),
    box-shadow var(--transition);
}

.element-card:hover {
  border-color: var(--border-light);
}

.element-card.highlighted {
  border-color: var(--chunk-highlight);
  background: var(--highlight-muted);
  box-shadow: 0 0 0 3px var(--highlight-ring);
}

.element-header {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 24px;
}

.element-type {
  color: var(--text-secondary);
}

.element-level {
  color: var(--text-muted);
}

.element-content {
  max-height: 200px;
  overflow-y: auto;
  color: var(--text);
  font-size: 13px;
  line-height: 1.6;
  word-break: break-word;
}

.element-code {
  margin: 0;
  padding: 10px 12px;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
}

.element-bbox {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 10px;
}

/* --- Copy buttons: shown on hover of their block, or when focused --- */
.copy-btn {
  opacity: 0;
  transition:
    opacity var(--transition),
    background-color var(--transition),
    color var(--transition);
}

.copy-btn:focus-visible,
.element-card:hover .copy-btn,
.raw-markdown:hover .copy-btn {
  opacity: 1;
}

.copy-icon {
  width: 14px;
  height: 14px;
}

.copy-icon.copied {
  color: var(--success);
}

.copy-btn-element {
  margin-left: auto;
}

.copy-btn-block {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 2;
}

/* --- Raw markdown: mono on a well --- */
.raw-markdown {
  position: relative;
  min-height: 100%;
}

.raw-content {
  margin: 0;
  padding: 16px 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

/* --- Placeholders --- */
.result-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  height: 100%;
  padding: 32px 24px;
  color: var(--text-secondary);
  font-size: 13px;
  text-align: center;
}

.result-placeholder.error {
  color: var(--error);
}

.placeholder-icon {
  width: 32px;
  height: 32px;
}

.result-placeholder:not(.error) .placeholder-icon {
  color: var(--text-muted);
}

.spinner-large {
  width: 28px;
  height: 28px;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

/* --- Batch progress --- */
.batch-progress {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: min(280px, 100%);
}

.batch-progress-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.batch-progress-title {
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}

.batch-progress-percent {
  color: var(--accent-text);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
}

.batch-progress-track {
  height: 4px;
  overflow: hidden;
  border-radius: var(--radius-pill);
  background: var(--bg-hover);
}

.batch-progress-fill {
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transition: width 280ms var(--ease-out);
}

.batch-progress-sub {
  align-self: flex-start;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

@media (prefers-reduced-motion: reduce) {
  .tab-btn,
  .element-card,
  .copy-btn,
  .batch-progress-fill {
    transition: none;
  }
}
</style>
