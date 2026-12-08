<template>
  <div class="documents-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <div class="ui-eyebrow">
          <span>{{ t('breadcrumb.studio') }}</span>
          <template v-if="docStore.documents.length">
            <span class="eyebrow-sep" aria-hidden="true">/</span>
            <span>{{ filteredDocs.length }}/{{ docStore.documents.length }}</span>
          </template>
        </div>
        <h1 class="ui-title">{{ t('nav.documents') }}</h1>
      </div>
      <div class="header-actions">
        <label class="search-field">
          <span class="sr-only">{{ t('ingestion.search') }}</span>
          <svg class="search-icon" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6" />
            <path d="m16 16 4 4" />
          </svg>
          <input
            v-model="searchQuery"
            type="text"
            class="ui-input"
            :placeholder="t('ingestion.search')"
          />
        </label>
        <div v-if="ingestionEnabled" class="segmented" role="group">
          <button
            v-for="f in filters"
            :key="f.value"
            type="button"
            class="segmented-btn"
            :class="{ active: activeFilter === f.value }"
            :aria-pressed="activeFilter === f.value"
            @click="activeFilter = f.value"
          >
            {{ f.label }}
          </button>
        </div>
        <div class="segmented" role="group">
          <button
            type="button"
            class="segmented-btn"
            :class="{ active: sortBy === 'name' }"
            :aria-pressed="sortBy === 'name'"
            @click="sortBy = 'name'"
          >
            {{ t('ingestion.sortName') }}
          </button>
          <button
            type="button"
            class="segmented-btn"
            :class="{ active: sortBy === 'date' }"
            :aria-pressed="sortBy === 'date'"
            @click="sortBy = 'date'"
          >
            {{ t('ingestion.sortDate') }}
          </button>
        </div>
      </div>
    </header>
    <div class="page-content">
      <div v-if="filteredDocs.length === 0" class="ui-empty">
        {{ t('history.emptyDocs') }}
      </div>
      <ul v-else class="doc-items ui-card">
        <li v-for="doc in filteredDocs" :key="doc.id" class="doc-row ui-row">
          <svg class="doc-row-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
            <path d="M14 3v5h5" />
          </svg>
          <div class="doc-row-meta">
            <span class="doc-row-name">{{ doc.filename }}</span>
            <span class="doc-row-detail">
              {{ formatSize(doc.fileSize) }}
              <template v-if="doc.pageCount"> · {{ doc.pageCount }} pages</template>
              <template v-if="doc.createdAt"> · {{ formatDate(doc.createdAt) }}</template>
            </span>
          </div>
          <template v-if="ingestionEnabled">
            <span
              v-if="ingestionStore.ingestedDocs[doc.id]"
              class="ui-chip ui-chip--label ui-chip--success"
              :title="t('ingestion.chunksIndexed', { n: ingestionStore.ingestedDocs[doc.id] })"
            >
              {{ t('ingestion.indexed') }}
              <span class="badge-count">{{ ingestionStore.ingestedDocs[doc.id] }}</span>
            </span>
            <span v-else class="ui-chip ui-chip--label">
              {{ t('ingestion.notIndexed') }}
            </span>
          </template>
          <div class="doc-row-actions">
            <button
              type="button"
              class="action-btn ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :title="t('ingestion.openInStudio')"
              :aria-label="t('ingestion.openInStudio')"
              @click="openInStudio(doc)"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z" />
                <circle cx="12" cy="12" r="2.5" />
              </svg>
            </button>
            <button
              type="button"
              class="action-btn ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :disabled="analysisStore.running"
              :title="t('newAnalysis.title')"
              :aria-label="t('newAnalysis.title')"
              @click="startAnalysis(doc.id)"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <circle cx="11" cy="11" r="6" />
                <path d="m16 16 5 5" />
              </svg>
            </button>
            <AnalysisImportButton icon-only :document-id="doc.id" @imported="onAnalysisImported" />
            <button
              v-if="ingestionEnabled && ingestionStore.ingestedDocs[doc.id]"
              type="button"
              class="action-btn action-btn--warning ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :title="t('ingestion.deleteIndex')"
              :aria-label="t('ingestion.deleteIndex')"
              @click="confirmRemoveFromIndex(doc.id)"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 7h16M4 12h10M4 17h7M16 15l5 5m0-5-5 5" />
              </svg>
            </button>
            <button
              type="button"
              class="action-btn action-btn--danger ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :title="t('docs.delete')"
              :aria-label="t('docs.delete')"
              @click="handleDelete(doc.id)"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7l1-3h4l1 3" />
              </svg>
            </button>
          </div>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useDocumentStore } from '../features/document/store'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useIngestionStore } from '../features/ingestion/store'
import { AnalysisImportButton, useAnalysisStore } from '../features/analysis'
import { useI18n } from '../shared/i18n'
import { formatSize } from '../shared/format'
import type { Document } from '../shared/types'

const docStore = useDocumentStore()
const featureStore = useFeatureFlagStore()
const ingestionStore = useIngestionStore()
const analysisStore = useAnalysisStore()
const ingestionEnabled = computed(() => featureStore.isEnabled('ingestion'))
const router = useRouter()
const { t } = useI18n()

const searchQuery = ref('')
const activeFilter = ref<'all' | 'indexed' | 'not-indexed'>('all')
const sortBy = ref<'name' | 'date'>('date')

const filters = computed(() => [
  { value: 'all' as const, label: t('ingestion.filterAll') },
  { value: 'indexed' as const, label: t('ingestion.filterIndexed') },
  { value: 'not-indexed' as const, label: t('ingestion.filterNotIndexed') },
])

const filteredDocs = computed(() => {
  let docs = [...docStore.documents]

  // Search filter
  if (searchQuery.value.trim()) {
    const q = searchQuery.value.toLowerCase()
    docs = docs.filter((d) => d.filename.toLowerCase().includes(q))
  }

  // Status filter
  if (activeFilter.value === 'indexed') {
    docs = docs.filter((d) => ingestionStore.ingestedDocs[d.id])
  } else if (activeFilter.value === 'not-indexed') {
    docs = docs.filter((d) => !ingestionStore.ingestedDocs[d.id])
  }

  // Sort
  if (sortBy.value === 'name') {
    docs.sort((a, b) => a.filename.localeCompare(b.filename))
  } else {
    docs.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime())
  }

  return docs
})

function formatDate(iso: string) {
  if (!iso) return ''
  return new Date(iso).toLocaleString()
}

function openInStudio(doc: Document) {
  docStore.select(doc.id)
  router.push('/studio')
}

async function startAnalysis(documentId: string) {
  const analysis = await analysisStore.run(documentId)
  router.push({ name: 'analysis-detail', params: { id: analysis.id } })
}

function onAnalysisImported(analysisId: string) {
  router.push({ name: 'analysis-detail', params: { id: analysisId } })
}

function confirmRemoveFromIndex(docId: string) {
  if (confirm(t('ingestion.deleteConfirm'))) {
    ingestionStore.deleteIngested(docId)
  }
}

async function handleDelete(docId: string) {
  if (ingestionEnabled.value && ingestionStore.ingestedDocs[docId]) {
    await ingestionStore.deleteIngested(docId)
  }
  await docStore.remove(docId)
}

onMounted(() => {
  docStore.load()
  if (ingestionEnabled.value) {
    ingestionStore.checkAvailability()
  }
})
</script>

<style scoped>
.documents-page {
  display: flex;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
}

.eyebrow-sep {
  color: var(--text-faint);
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.search-field {
  position: relative;
  display: block;
  width: 220px;
}

.search-field .ui-input {
  padding-left: 32px;
}

.search-icon {
  position: absolute;
  top: 50%;
  left: 11px;
  width: 15px;
  height: 15px;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 1.8;
  stroke-linecap: round;
  transform: translateY(-50%);
  pointer-events: none;
}

/* Segmented control: the active segment is a raised surface on the well. */
.segmented {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  height: 34px;
  box-sizing: border-box;
  padding: 3px;
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.segmented-btn {
  height: 100%;
  padding: 0 11px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--transition),
    box-shadow var(--transition),
    color var(--transition);
}

.segmented-btn:hover {
  color: var(--text);
}

.segmented-btn.active {
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text);
}

.segmented-btn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.page-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px clamp(20px, 4vw, 48px) 48px;
}

.doc-items {
  overflow: hidden;
  list-style: none;
}

.doc-row:hover {
  background: var(--bg-elevated);
}

.doc-row-icon {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.doc-row-meta {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  padding: 7px 0;
}

.doc-row-name {
  overflow: hidden;
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-row-detail {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

.badge-count {
  opacity: 0.8;
}

.doc-row-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
}

/* Row actions stay calm, muted until the row is under the pointer. */
.action-btn,
.doc-row-actions :deep(.analysis-import-button) {
  color: var(--text-muted);
}

.doc-row:hover .action-btn,
.doc-row:hover .doc-row-actions :deep(.analysis-import-button) {
  color: var(--text-secondary);
}

.action-btn:hover:not(:disabled),
.doc-row-actions :deep(.analysis-import-button:hover:not(:disabled)) {
  color: var(--text);
}

.action-btn--danger:hover:not(:disabled) {
  background: var(--error-muted);
  color: var(--error);
}

.action-btn--warning:hover:not(:disabled) {
  background: var(--warning-muted);
  color: var(--warning);
}

.action-btn svg,
.doc-row-actions :deep(.analysis-import-button svg) {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  padding: 0;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
  white-space: nowrap;
}

@media (prefers-reduced-motion: reduce) {
  .segmented-btn {
    transition: none;
  }
}
</style>
