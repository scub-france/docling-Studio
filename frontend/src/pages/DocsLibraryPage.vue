<template>
  <div class="library-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <div class="title-row">
          <h1 class="ui-title">{{ t('docs.title') }}</h1>
          <span
            v-if="docStore.documents.length"
            class="ui-chip ui-mono doc-count"
            data-e2e="library-count"
            >{{ docStore.documents.length }}</span
          >
        </div>
      </div>
      <!-- Filter bar (#212) -->
      <label v-if="docStore.documents.length" class="ui-search filter-field">
        <span class="ui-sr-only">{{ t('docs.filterSearch') }}</span>
        <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="11" cy="11" r="6" />
          <path d="m16 16 4 4" />
        </svg>
        <input v-model="searchInput" type="search" :placeholder="t('docs.filterSearch')" />
      </label>
      <ImportButton :label="t('docs.import')" primary icon hook="docs-import" message-align="end" />
    </header>

    <!-- Flash: redirected here because all workspace modes are disabled (#210) -->
    <div v-if="showFlashAllModesDisabled" class="flash flash--warning" role="alert">
      {{ t('flags.allModesDisabled') }}
    </div>

    <div class="content-wrapper">
      <!-- Loading skeleton -->
      <div v-if="docStore.loading" class="loading-state">
        <span class="ui-spinner spinner" />
      </div>

      <!-- Table (#211) -->
      <template v-else-if="docStore.documents.length">
        <div
          v-if="launchFailures.length"
          class="flash flash--error"
          role="alert"
          data-e2e="docs-batch-failures"
        >
          <p>{{ t('docs.batchFailed') }}</p>
          <ul>
            <li v-for="failure in launchFailures" :key="failure.documentId">
              {{ findFilename(failure.documentId) }}: {{ failure.error }}
            </li>
          </ul>
        </div>

        <div class="table-card ui-card">
          <table class="doc-table" data-e2e="docs-table">
            <thead>
              <tr>
                <th class="col-select">
                  <input
                    type="checkbox"
                    class="select-box"
                    :checked="selection === 'all'"
                    :indeterminate="selection === 'some'"
                    :aria-label="t('docs.selectAll')"
                    :disabled="deleting"
                    data-e2e="docs-select-all"
                    @change="onToggleListed"
                  />
                </th>
                <th class="col-toggle">
                  <span class="ui-sr-only">{{ t('library.versions') }}</span>
                </th>
                <th>{{ t('docs.colName') }}</th>
                <th class="col-analysis">{{ t('library.colAnalysis') }}</th>
                <th class="col-verified">{{ t('library.colVerified') }}</th>
                <th class="col-updated">{{ t('docs.colUpdated') }}</th>
                <th class="col-actions">
                  <span class="ui-sr-only">{{ t('docs.download') }}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              <template v-for="doc in filteredDocs" :key="doc.id">
                <tr
                  class="doc-row"
                  :class="{
                    'doc-row--selected': selected.has(doc.id),
                    'doc-row--open': expanded.has(doc.id),
                  }"
                  data-e2e="doc-row"
                  :data-doc-id="doc.id"
                  @click="openDoc(doc)"
                >
                  <td class="col-select" @click.stop>
                    <input
                      type="checkbox"
                      class="select-box"
                      :checked="selected.has(doc.id)"
                      :aria-label="t('docs.selectRow', { name: doc.filename })"
                      :disabled="deleting"
                      data-e2e="doc-select"
                      @change="onToggleOne(doc.id)"
                    />
                  </td>
                  <td class="col-toggle" @click.stop>
                    <button
                      v-if="hasVersions(doc.id)"
                      type="button"
                      class="versions-toggle ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
                      :aria-expanded="expanded.has(doc.id)"
                      :aria-label="t('library.versionsOf', { name: doc.filename })"
                      :title="t('library.versions')"
                      data-e2e="doc-versions-toggle"
                      @click="toggleVersions(doc.id)"
                    >
                      <svg
                        class="ui-icon ui-icon--15 ui-icon--regular"
                        viewBox="0 0 24 24"
                        aria-hidden="true"
                      >
                        <path d="m9 6 6 6-6 6" />
                      </svg>
                    </button>
                  </td>
                  <td class="col-name">
                    <div class="name-cell">
                      <svg
                        class="ui-icon ui-icon--thin doc-icon"
                        viewBox="0 0 24 24"
                        aria-hidden="true"
                      >
                        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
                        <path d="M14 3v5h5" />
                      </svg>
                      <!-- The name is the link: the row opens what it leads to. -->
                      <RouterLink
                        :to="targetOf(doc)"
                        class="doc-filename"
                        :title="doc.filename"
                        data-e2e="doc-open"
                        @click.stop
                      >
                        {{ doc.filename }}
                      </RouterLink>
                      <span
                        v-if="doc.isSample"
                        class="ui-chip ui-chip--label ui-chip--info"
                        data-e2e="doc-sample-chip"
                      >
                        {{ t('sample.chip') }}
                      </span>
                      <span v-if="doc.pageCount" class="ui-mono doc-pages">
                        {{ t('library.pages', { n: doc.pageCount }) }}
                      </span>
                    </div>
                  </td>
                  <td class="col-analysis">
                    <div class="analysis-cell">
                      <!-- The state stays on the cell for the tests; a completed
                           analysis shows no chip, only what is still to come does. -->
                      <span
                        v-if="latestOf(doc.id)"
                        class="analysis-state"
                        data-e2e="doc-analysis-status"
                        :data-status="latestOf(doc.id)!.status"
                      >
                        <AnalysisStatusChip
                          v-if="latestOf(doc.id)!.status !== 'COMPLETED'"
                          :analysis="latestOf(doc.id)!"
                          hook="doc-analysis-chip"
                        />
                      </span>
                      <!-- Said only once known: a list whose analyses could not be
                           read must not call every document "not analysed". -->
                      <span
                        v-else-if="library.overview.has(doc.id)"
                        class="ui-chip ui-chip--label"
                        data-e2e="doc-analysis-status"
                        data-status="NONE"
                      >
                        {{ t('library.status.NONE') }}
                      </span>
                      <span
                        v-if="countOf(doc.id) > 1"
                        class="ui-mono analysis-count"
                        data-e2e="doc-analysis-count"
                      >
                        {{ t('library.analysisCount', { n: countOf(doc.id) }) }}
                      </span>
                    </div>
                  </td>
                  <td class="col-verified">
                    <span
                      v-if="verifiedOf(doc)"
                      class="verified"
                      :class="{ 'verified--complete': verifiedOf(doc)!.complete }"
                      data-e2e="doc-verified"
                      :data-verified="verifiedOf(doc)!.verified"
                      :data-total="verifiedOf(doc)!.total"
                    >
                      <span
                        class="ui-progress verified-bar"
                        :style="{ '--value': verifiedOf(doc)!.percent }"
                        aria-hidden="true"
                      />
                      <span class="ui-mono"
                        >{{ verifiedOf(doc)!.verified }} / {{ verifiedOf(doc)!.total }}</span
                      >
                    </span>
                  </td>
                  <td class="col-updated">
                    <span class="updated-time">{{ formatUpdated(doc) }}</span>
                  </td>
                  <td class="col-actions" @click.stop>
                    <div class="row-actions">
                      <DownloadDropdown :doc-id="doc.id" icon-only pdf-only />
                      <button
                        class="icon-button ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
                        type="button"
                        :disabled="analysisStore.running || deleting"
                        :title="t('newAnalysis.title')"
                        :aria-label="t('newAnalysis.title')"
                        data-e2e="doc-analyze"
                        @click="startAnalysis(doc.id)"
                      >
                        <svg class="ui-icon ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
                          <circle cx="11" cy="11" r="6" />
                          <path d="m16 16 5 5" />
                        </svg>
                      </button>
                      <AnalysisImportButton
                        icon-only
                        :document-id="doc.id"
                        @imported="onAnalysisImported"
                      />
                      <button
                        class="icon-button ui-btn ui-btn--ghost ui-btn--delete ui-btn--icon ui-btn--sm"
                        type="button"
                        :disabled="deleting"
                        :title="t('docs.delete')"
                        :aria-label="t('docs.delete')"
                        data-e2e="doc-delete-row"
                        @click="deleteDoc(doc.id, doc.filename)"
                      >
                        <svg class="ui-icon ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
                          <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7l1-3h4l1 3" />
                        </svg>
                      </button>
                    </div>
                  </td>
                </tr>
                <!-- The analyses of the document: its versions (#460). -->
                <tr v-if="expanded.has(doc.id) && hasVersions(doc.id)" class="versions-row">
                  <td colspan="7">
                    <DocumentVersions
                      :document-id="doc.id"
                      :analyses="library.versions.get(doc.id) ?? null"
                      :current-analysis-id="library.overview.get(doc.id)?.currentAnalysisId ?? null"
                      :failed="library.versionsFailed.has(doc.id)"
                      :busy="changing"
                      @make-current="(analysisId) => makeCurrent(doc.id, analysisId)"
                      @delete="(analysisId) => deleteVersion(doc.id, analysisId)"
                    />
                  </td>
                </tr>
              </template>
            </tbody>
          </table>

          <!-- Filtered empty state -->
          <div v-if="!filteredDocs.length" class="ui-empty">
            <p class="ui-empty__title">{{ t('docs.emptyFiltered') }}</p>
            <button type="button" class="ui-btn" @click="clearFilters">
              {{ t('docs.filterClear') }}
            </button>
          </div>
        </div>
      </template>

      <!-- Empty corpus state: the sample document (#458) beside the way in. -->
      <div
        v-if="!docStore.loading && !docStore.documents.length"
        class="empty-state"
        :class="{ 'empty-state--offer': sampleOffer.offered.value }"
        data-e2e="docs-empty"
      >
        <SampleDocumentCard
          v-if="sampleOffer.offered.value"
          class="empty-sample"
          @opened="onSampleOpened"
          @dismiss="sampleOffer.dismiss"
        />
        <div class="ui-empty empty-import" :class="{ 'ui-well': sampleOffer.offered.value }">
          <span class="ui-empty__icon empty-badge" aria-hidden="true">
            <svg class="ui-icon ui-icon--thin" viewBox="0 0 24 24">
              <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
              <path d="M14 3v5h5" />
            </svg>
          </span>
          <p class="ui-empty__title">{{ t('docs.emptyTitle') }}</p>
          <p>{{ t('docs.emptySubtitle') }}</p>
          <ImportButton :label="t('docs.emptyAction')" hook="docs-empty-import" />
        </div>
      </div>
    </div>

    <!-- Batch analysis (#354) and deletion: floats over the list while rows are selected. -->
    <Transition name="bulk">
      <div
        v-if="selected.size"
        class="bulk-bar ui-glass"
        role="region"
        :aria-label="t('docs.selectedCount', { n: selected.size })"
        data-e2e="docs-bulk-bar"
      >
        <span class="bulk-count">{{ t('docs.selectedCount', { n: selected.size }) }}</span>
        <span class="ui-glass__sep" aria-hidden="true" />
        <button
          type="button"
          class="ui-glass__btn"
          :disabled="launching || deleting"
          data-e2e="docs-clear-selection"
          @click="clearSelection"
        >
          {{ t('docs.clearSelection') }}
        </button>
        <button
          type="button"
          class="ui-glass__btn bulk-delete"
          :disabled="launching || deleting"
          data-e2e="docs-delete-selected"
          @click="deleteSelected"
        >
          {{ deleting ? t('docs.deleting') : t('docs.deleteSelected') }}
        </button>
        <button
          type="button"
          class="ui-glass__btn bulk-go"
          :disabled="launching || deleting"
          data-e2e="docs-analyze-selected"
          @click="analyzeSelected"
        >
          {{ launching ? t('docs.analyzeStarting') : t('docs.analyzeSelected') }}
        </button>
      </div>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter, type RouteLocationRaw } from 'vue-router'

import {
  ImportButton,
  matchesFilename,
  SampleDocumentCard,
  useDocumentStore,
  useSampleOffer,
} from '../features/document'
import DownloadDropdown from '../features/document/ui/DownloadDropdown.vue'
import { AnalysisImportButton } from '../features/analysis'
import { fetchDocumentAnalysisSummaries } from '../features/analysis/api'
import {
  AnalysisStatusChip,
  DocumentVersions,
  getOpenTarget,
  getVerifiedProgress,
  useLibraryStore,
  type VerifiedProgress,
} from '../features/library'
import { useAnalysisStore } from '../features/analysis/store'
import type { BatchLaunch } from '../features/analysis/store'
import {
  keepListed,
  getSelectionState,
  lastActivityAt,
  toggleListed,
  toggleOne,
} from './DocsLibraryPage.logic'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { AnalysisSummary, Document, OpenedSample } from '../shared/types'
import { formatRelativeTime } from '../shared/format'
import { appLocale } from '../shared/appConfig'

const docStore = useDocumentStore()
const library = useLibraryStore()
const sampleOffer = useSampleOffer()
const analysisStore = useAnalysisStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

// ---------------------------------------------------------------------------
// Flash for "no-mode-enabled" redirect (#210)
// ---------------------------------------------------------------------------
const showFlashAllModesDisabled = computed(() => route.query.reason === 'no-mode-enabled')

// ---------------------------------------------------------------------------
// Filters — init from URL query params (#212)
// ---------------------------------------------------------------------------
const searchInput = ref<string>(typeof route.query.q === 'string' ? route.query.q : '')
const debouncedSearch = ref<string>(searchInput.value)

let searchTimer: ReturnType<typeof setTimeout> | null = null
watch(searchInput, (val) => {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    debouncedSearch.value = val
    syncUrl()
  }, 300)
})

function syncUrl(): void {
  const query: Record<string, string> = {}
  if (debouncedSearch.value) query.q = debouncedSearch.value
  router.replace({ query })
}

function clearFilters(): void {
  searchInput.value = ''
  debouncedSearch.value = ''
  router.replace({ query: {} })
}

// ---------------------------------------------------------------------------
// Filtered documents
// ---------------------------------------------------------------------------
const filteredDocs = computed(() =>
  docStore.documents.filter((doc) => matchesFilename(doc, debouncedSearch.value)),
)

// ---------------------------------------------------------------------------
// Selection and batch analysis (#354)
// ---------------------------------------------------------------------------
const selected = ref<Set<string>>(new Set())
const launching = ref(false)
const launchFailures = ref<BatchLaunch['failed']>([])

const listedIds = computed(() => filteredDocs.value.map((doc) => doc.id))
const selection = computed(() => getSelectionState(selected.value, listedIds.value))

// Only listed documents stay selected, so the count and Analyze match the rows shown.
watch(listedIds, (ids) => {
  selected.value = keepListed(selected.value, ids)
})

function onToggleListed(): void {
  selected.value = toggleListed(selected.value, listedIds.value)
}

function onToggleOne(id: string): void {
  selected.value = toggleOne(selected.value, id)
}

function clearSelection(): void {
  selected.value = new Set()
  launchFailures.value = []
}

function findFilename(id: string): string {
  return docStore.documents.find((doc) => doc.id === id)?.filename ?? id
}

// Start one analysis per selected document and follow them here, on their
// rows. Those that cannot start stay selected.
async function analyzeSelected(): Promise<void> {
  launching.value = true
  launchFailures.value = []
  try {
    const ids = listedIds.value.filter((id) => selected.value.has(id))
    const launch = await analysisStore.runBatch(ids)
    selected.value = new Set(launch.failed.map((failure) => failure.documentId))
    launchFailures.value = launch.failed
    await library.load()
    library.follow()
  } finally {
    launching.value = false
  }
}

// ---------------------------------------------------------------------------
// Table helpers
// ---------------------------------------------------------------------------
function formatUpdated(doc: Document): string {
  return formatRelativeTime(lastActivityAt(doc.createdAt, latestOf(doc.id)), appLocale.value)
}

// ---------------------------------------------------------------------------
// The analyses of each document (#460)
// ---------------------------------------------------------------------------
function latestOf(documentId: string): AnalysisSummary | null {
  return library.overview.get(documentId)?.latestAnalysis ?? null
}

function countOf(documentId: string): number {
  return library.overview.get(documentId)?.analysisCount ?? 0
}

/** Whether the row has analyses to unfold. A document known to have none
 * shows no arrow; one whose analyses could not be read keeps it. */
function hasVersions(documentId: string): boolean {
  return !library.overview.has(documentId) || countOf(documentId) > 0
}

function verifiedOf(doc: Document): VerifiedProgress | null {
  return getVerifiedProgress(doc.pageCount, library.overview.get(doc.id))
}

function targetOf(doc: Document): RouteLocationRaw {
  return getOpenTarget(doc.id, library.overview.get(doc.id))
}

function openDoc(doc: Document): void {
  router.push(targetOf(doc))
}

const expanded = ref<Set<string>>(new Set())
/** A version is being made current or deleted. */
const changing = ref(false)

function toggleVersions(documentId: string): void {
  const next = new Set(expanded.value)
  if (next.has(documentId)) {
    next.delete(documentId)
    library.forgetVersions(documentId)
  } else {
    next.add(documentId)
    void library.loadVersions(documentId)
  }
  expanded.value = next
}

async function makeCurrent(documentId: string, analysisId: string): Promise<void> {
  changing.value = true
  try {
    await library.makeCurrent(documentId, analysisId)
  } catch (error) {
    console.error('Failed to make the analysis current', error)
    window.alert(t('library.makeActiveFailed'))
  } finally {
    changing.value = false
  }
}

async function deleteVersion(documentId: string, analysisId: string): Promise<void> {
  if (!window.confirm(t('analyses.deleteConfirm'))) return
  changing.value = true
  try {
    await library.removeVersion(documentId, analysisId)
  } catch (error) {
    console.error('Failed to delete the analysis', error)
    window.alert(t('library.deleteFailed'))
  } finally {
    changing.value = false
  }
}

async function startAnalysis(documentId: string): Promise<void> {
  const analysis = await analysisStore.run(documentId)
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysis.id } })
}

function onAnalysisImported(analysisId: string): void {
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysisId } })
}

// The sample (#458) is created with its analysis: open that, not a conversion.
function onSampleOpened(sample: OpenedSample): void {
  router.push({ name: ROUTES.ANALYSIS_DETAIL, params: { id: sample.analysisId } })
}

async function deleteDoc(id: string, filename: string): Promise<void> {
  let analysisCount = 0
  try {
    analysisCount = (await fetchDocumentAnalysisSummaries(id)).length
  } catch (error) {
    console.error('Failed to load analyses before document deletion', error)
    window.alert(t('docs.deleteAnalysisLookupFailed'))
    return
  }

  if (!window.confirm(t('docs.deleteConfirm', { n: 1, name: filename, analyses: analysisCount })))
    return
  await docStore.remove(id)
  expanded.value = new Set([...expanded.value].filter((docId) => docId !== id))
  await library.load()
}

// Delete the selected documents, one confirmation for all. Those that could
// not be deleted stay listed and selected.
const deleting = ref(false)

async function deleteSelected(): Promise<void> {
  const ids = listedIds.value.filter((id) => selected.value.has(id))
  if (!ids.length) return

  let analyses = 0
  try {
    for (const id of ids) {
      const known = library.overview.get(id)
      analyses += known ? known.analysisCount : (await fetchDocumentAnalysisSummaries(id)).length
    }
  } catch (error) {
    console.error('Failed to load analyses before document deletion', error)
    window.alert(t('docs.deleteAnalysisLookupFailed'))
    return
  }
  if (!window.confirm(t('docs.deleteConfirm', { n: ids.length, analyses }))) return

  deleting.value = true
  try {
    for (const id of ids) await docStore.remove(id)
    const left = ids.filter((id) => docStore.documents.some((doc) => doc.id === id))
    const gone = new Set(ids.filter((id) => !left.includes(id)))
    selected.value = new Set(left)
    expanded.value = new Set([...expanded.value].filter((id) => !gone.has(id)))
    for (const id of gone) library.forgetVersions(id)
    if (left.length) window.alert(t('docs.deleteSelectedFailed', { n: left.length }))
    await library.load()
  } finally {
    deleting.value = false
  }
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------
onMounted(async () => {
  await Promise.all([docStore.load(), library.load()])
  // An analysis left running, here or from another page, is followed to its end.
  library.follow()
})
onBeforeUnmount(() => library.stopFollowing())
</script>

<style scoped>
.library-page {
  position: relative;
  display: flex;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
}

/* The title, and how many documents the library holds beside it. */
.title-row {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}
.doc-count {
  height: 20px;
  padding: 0 7px;
  font-size: 11px;
}

/* Filter bar (#212): a search field beside the call to action. */
.filter-field {
  width: min(260px, 100%);
}

/* Banners */
.flash {
  flex-shrink: 0;
  margin: 16px clamp(20px, 4vw, 48px) 0;
  padding: 10px 14px;
  border-radius: var(--radius);
  font-size: 13px;
}

.flash--warning {
  background: var(--warning-muted);
  color: var(--warning);
}

.content-wrapper .flash {
  margin: 0 0 14px;
}

.flash--error {
  background: var(--error-muted);
  color: var(--error);
}

.flash--error ul {
  margin: 6px 0 0;
  padding-left: 18px;
}

/* The bottom padding keeps the last rows clear of the floating bulk bar. */
.content-wrapper {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px clamp(20px, 4vw, 48px) 96px;
}

/* Loading */
.loading-state {
  display: flex;
  justify-content: center;
  padding: 60px;
}

.spinner {
  font-size: 26px;
}

/* Table (#211) */
.table-card {
  min-width: 800px;
}

/* Fixed columns: a long file name is cut in its own cell and never pushes
 * the other columns out of view. The card holds the minimum width rather than
 * scrolling on its own, so the page scrolls it and the header can stick. */
.doc-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
  table-layout: fixed;
}

/* The header stays in view while the list scrolls. A sticky cell drops its
 * collapsed border, so the line under it is a shadow. Sticking is measured
 * inside the scroller's 24 px top padding: -24px pins it to the very top. */
.doc-table th {
  position: sticky;
  z-index: 1;
  top: -24px;
  height: 38px;
  padding: 0 12px;
  background: var(--bg-surface);
  box-shadow: inset 0 -1px 0 var(--border);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-align: left;
  text-transform: uppercase;
}

.doc-table th:first-child {
  border-top-left-radius: var(--radius-lg);
}

.doc-table th:last-child {
  border-top-right-radius: var(--radius-lg);
}

.doc-table td {
  height: 48px;
  padding: 0 12px;
  vertical-align: middle;
}

.doc-row {
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  transition: background-color var(--transition);
}

.doc-row:last-child {
  border-bottom: 0;
}

.doc-row:hover {
  background: var(--bg-elevated);
}

.doc-row--selected,
.doc-row--selected:hover {
  background: var(--accent-muted);
}

.col-select {
  width: 44px;
  padding-right: 0 !important;
  padding-left: 16px !important;
}

.select-box {
  display: block;
  width: 15px;
  height: 15px;
  accent-color: var(--accent);
  cursor: pointer;
}

.select-box:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.name-cell {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}

.doc-icon {
  stroke: var(--text-muted);
}

.doc-filename {
  overflow: hidden;
  border-radius: 4px;
  color: var(--text);
  font-weight: 500;
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-filename:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.doc-pages {
  flex: none;
  color: var(--text-muted);
  font-size: 12px;
}

/* The chevron that unfolds the analyses of a document: its versions (#460). */
.col-toggle {
  width: 30px;
  padding-right: 0 !important;
  padding-left: 4px !important;
}

.versions-toggle {
  color: var(--text-muted);
}

.versions-toggle svg {
  transition: transform 180ms var(--ease-out);
}

.versions-toggle[aria-expanded='true'] svg {
  transform: rotate(90deg);
}

/* An unfolded document and its versions read as one block. */
.doc-row--open {
  border-bottom-color: transparent;
}

.versions-row td {
  height: auto;
  padding: 0;
}

.versions-row {
  border-bottom: 1px solid var(--border);
}

.col-analysis {
  width: 236px;
  white-space: nowrap;
}

/* A running analysis shows its progress: the count gives way first, and
 * nothing runs over the next column. */
.analysis-cell {
  display: flex;
  overflow: hidden;
  align-items: center;
  gap: 10px;
}

/* Carries the state, not a box: an empty one leaves no gap. */
.analysis-state {
  display: contents;
}

.analysis-count {
  min-width: 0;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
}

/* How far the current analysis is verified (#459): a thin bar and the count. */
.col-verified {
  width: 120px;
  white-space: nowrap;
}

.verified {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--text-muted);
  font-size: 12px;
}

.verified-bar {
  width: 40px;
}

.verified--complete {
  color: var(--success);
}

.verified--complete .verified-bar::after {
  background: var(--success);
}

.col-updated {
  width: 138px;
  white-space: nowrap;
}

.updated-time {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.col-actions {
  width: 148px;
  padding-right: 10px !important;
  text-align: right !important;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
}

/* Row actions stay calm, muted until the row is under the pointer. */
.icon-button,
.row-actions :deep(.download-btn--icon),
.row-actions :deep(.analysis-import-button) {
  color: var(--text-muted);
}

.doc-row:hover .icon-button,
.doc-row:hover .row-actions :deep(.download-btn--icon),
.doc-row:hover .row-actions :deep(.analysis-import-button) {
  color: var(--text-secondary);
}

.icon-button:hover:not(:disabled),
.row-actions :deep(.download-btn--icon:hover:not(:disabled)),
.row-actions :deep(.analysis-import-button:hover:not(:disabled)) {
  color: var(--text);
}

.row-actions :deep(.analysis-import-button svg) {
  width: 16px;
  height: 16px;
}

/* Empty corpus: alone, the way in sits in the middle of the page; with the
   sample document (#458) the two share a row, the sample first. */
.empty-state--offer {
  display: flex;
  max-width: 980px;
  flex-wrap: wrap;
  align-items: stretch;
  gap: 20px;
  margin: 16px auto 0;
}

.empty-sample {
  flex: 3 1 480px;
}

.empty-state--offer .empty-import {
  flex: 2 1 280px;
  justify-content: center;
  padding: 24px;
}

.empty-badge svg {
  width: 19px;
  height: 19px;
}

/* Batch analysis (#354): the floating bar and its one bright action. */
.bulk-bar {
  position: absolute;
  bottom: 22px;
  left: 50%;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 5px 5px 14px;
  border-radius: var(--radius-lg);
  transform: translateX(-50%);
}

.bulk-count {
  color: var(--glass-text);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.bulk-go,
.bulk-go:hover:not(:disabled) {
  background: var(--glass-on);
  color: var(--glass-on-text);
  font-weight: 600;
}

.bulk-go:hover:not(:disabled) {
  opacity: 0.9;
}

.bulk-delete:hover:not(:disabled),
.bulk-delete:focus-visible {
  background: var(--error);
  color: var(--on-accent);
}

.bulk-go:disabled {
  background: var(--glass-hover);
  color: var(--glass-text);
}

.bulk-enter-active,
.bulk-leave-active {
  transition:
    opacity 200ms var(--ease-out),
    transform 200ms var(--ease-out);
}

.bulk-enter-from,
.bulk-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px);
}

@media (prefers-reduced-motion: reduce) {
  .doc-row,
  .versions-toggle svg {
    transition: none;
  }
  .bulk-enter-active,
  .bulk-leave-active {
    transition: none;
  }
}
</style>
