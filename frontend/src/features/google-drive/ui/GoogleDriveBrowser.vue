<template>
  <div class="drive-browser" data-e2e="google-drive-browser">
    <!-- Loading connection skeleton -->
    <div
      v-if="store.loadingConnection && !store.connection"
      class="skeleton-panel"
      aria-busy="true"
    >
      <div class="skeleton-line skeleton-line--lg" />
      <div class="skeleton-line" />
      <div class="skeleton-line" />
    </div>

    <!-- Error alert -->
    <div v-if="store.error" class="error-banner" role="alert" data-e2e="drive-error">
      <span>{{ store.error }}</span>
      <button type="button" class="secondary-btn" @click="store.refresh()">
        {{ t('drive.refresh') }}
      </button>
    </div>

    <!-- Unconnected state -->
    <section
      v-if="store.connection && !store.connection.connected"
      class="connect-card"
      data-e2e="drive-connect-card"
    >
      <div class="connect-header">
        <div class="connect-icon-wrap" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
            <path
              d="M3 7a2 2 0 012-2h5l2 2h7a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </div>
        <h2 class="connect-title">{{ t('drive.connectTitle') }}</h2>
      </div>
      <p class="connect-subtitle">{{ t('drive.connectSubtitle') }}</p>
      <div class="connect-actions">
        <button
          type="button"
          class="primary-btn"
          :disabled="store.connecting"
          data-e2e="drive-connect-btn"
          @click="store.connect()"
        >
          {{
            store.connecting
              ? t('drive.connecting')
              : store.connection.mode === 'fake'
                ? t('drive.connectFakeAction')
                : t('drive.connectGoogleAction')
          }}
        </button>
        <span class="mode-badge">
          {{ store.connection.mode === 'fake' ? t('drive.modeFake') : t('drive.modeGoogle') }}
        </span>
      </div>
    </section>

    <!-- Connected two-pane browser + viewer -->
    <template v-else-if="store.connection?.connected">
      <div class="connection-strip" data-e2e="drive-connection-bar">
        <div class="account-info">
          <span class="status-dot" />
          <span class="account-text">
            {{
              t('drive.connectedAs', {
                account:
                  store.connection.accountEmail || store.connection.accountName || 'Google Drive',
              })
            }}
          </span>
          <span class="mode-badge">
            {{ store.connection.mode === 'fake' ? t('drive.modeFake') : t('drive.modeGoogle') }}
          </span>
        </div>

        <div class="strip-actions">
          <button
            type="button"
            class="secondary-btn"
            :disabled="store.loadingFolder"
            data-e2e="drive-refresh-btn"
            @click="store.refresh()"
          >
            {{ t('drive.refresh') }}
          </button>
          <button
            type="button"
            class="secondary-btn"
            :disabled="store.disconnecting"
            data-e2e="drive-disconnect-btn"
            @click="store.disconnect()"
          >
            {{ t('drive.disconnect') }}
          </button>
        </div>
      </div>

      <div class="workspace-grid">
        <!-- Left pane: folders & PDFs -->
        <section class="explorer-pane">
          <!-- Folder breadcrumb + filter bar -->
          <div class="explorer-toolbar">
            <nav
              class="folder-crumbs"
              :aria-label="t('drive.foldersHeading')"
              data-e2e="drive-breadcrumbs"
            >
              <template v-for="(crumb, idx) in store.breadcrumbs" :key="crumb.id">
                <span v-if="idx > 0" class="crumb-sep" aria-hidden="true">/</span>
                <button
                  type="button"
                  class="crumb-btn"
                  :class="{ active: idx === store.breadcrumbs.length - 1 }"
                  :data-e2e="`drive-crumb-${crumb.id}`"
                  @click="store.navigateToCrumb(idx)"
                >
                  {{ idx === 0 ? t('drive.rootFolder') : crumb.name }}
                </button>
              </template>
            </nav>

            <div class="filter-controls">
              <input
                v-model="searchQuery"
                type="search"
                class="search-input"
                :placeholder="t('drive.searchPlaceholder')"
                data-e2e="drive-search-input"
              />
              <div class="filter-pills" role="group">
                <button
                  type="button"
                  class="filter-pill"
                  :class="{ active: filterMode === 'all' }"
                  data-e2e="drive-filter-all"
                  @click="filterMode = 'all'"
                >
                  {{ t('drive.filterAll', { n: store.pdfs.length }) }}
                </button>
                <button
                  type="button"
                  class="filter-pill"
                  :class="{ active: filterMode === 'paired' }"
                  data-e2e="drive-filter-paired"
                  @click="filterMode = 'paired'"
                >
                  {{ t('drive.filterPaired', { n: pairedCount }) }}
                </button>
                <button
                  type="button"
                  class="filter-pill"
                  :class="{ active: filterMode === 'unpaired' }"
                  data-e2e="drive-filter-unpaired"
                  @click="filterMode = 'unpaired'"
                >
                  {{ t('drive.filterUnpaired', { n: unpairedCount }) }}
                </button>
              </div>
            </div>
          </div>

          <div v-if="store.loadingFolder" class="folder-loading" aria-busy="true">
            <span class="spinner" />
          </div>

          <div
            v-else-if="filteredFolders.length === 0 && filteredPdfs.length === 0"
            class="folder-empty"
            data-e2e="drive-empty-folder"
          >
            <p v-if="store.folders.length === 0 && store.pdfs.length === 0">
              {{ t('drive.emptyFolder') }}
            </p>
            <template v-else>
              <p>{{ t('drive.emptyFiltered') }}</p>
              <button type="button" class="secondary-btn" @click="clearFilters">
                {{ t('drive.clearFilter') }}
              </button>
            </template>
          </div>

          <div v-else class="nodes-list">
            <!-- Subfolders -->
            <div v-if="filteredFolders.length > 0" class="node-section">
              <div class="section-label">{{ t('drive.foldersHeading') }}</div>
              <button
                v-for="folder in filteredFolders"
                :key="folder.id"
                type="button"
                class="folder-row"
                :data-e2e="`drive-folder-${folder.id}`"
                @click="store.openFolder(folder)"
              >
                <svg class="folder-icon" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                  <path
                    d="M2 6a2 2 0 012-2h4.2l1.6 1.6H16a2 2 0 012 2V14a2 2 0 01-2 2H4a2 2 0 01-2-2V6z"
                  />
                </svg>
                <span class="node-name">{{ folder.name }}</span>
                <span class="node-meta">{{
                  formatRelativeTime(folder.modifiedTime, appLocale)
                }}</span>
              </button>
            </div>

            <!-- PDF files -->
            <div v-if="filteredPdfs.length > 0" class="node-section">
              <div class="section-label">{{ t('drive.filesHeading') }}</div>
              <div
                v-for="pdf in filteredPdfs"
                :key="pdf.id"
                class="pdf-row"
                :class="{ selected: store.selectedPdfId === pdf.id }"
                :data-e2e="`drive-pdf-${pdf.id}`"
                tabindex="0"
                @click="store.selectPdf(pdf.id)"
                @keydown.enter.prevent="store.selectPdf(pdf.id)"
              >
                <div class="pdf-main">
                  <div class="pdf-title-line">
                    <svg
                      class="pdf-icon"
                      viewBox="0 0 20 20"
                      fill="currentColor"
                      aria-hidden="true"
                    >
                      <path
                        fill-rule="evenodd"
                        d="M4 4a2 2 0 012-2h4.586A2 2 0 0112 2.586L15.414 6A2 2 0 0116 7.414V16a2 2 0 01-2 2H6a2 2 0 01-2-2V4z"
                        clip-rule="evenodd"
                      />
                    </svg>
                    <span class="node-name" :title="pdf.name">{{ pdf.name }}</span>
                    <span
                      v-if="pdf.openedAnalysisId"
                      class="opened-pill"
                      data-e2e="drive-opened-pill"
                    >
                      {{ t('drive.openedBadge') }}
                    </span>
                  </div>

                  <div class="pdf-sub-line">
                    <span
                      v-if="pdf.hasDoclingSister && pdf.sisterFile"
                      class="sister-chip sister-chip--ready"
                      :data-e2e="`drive-sister-badge-${pdf.id}`"
                    >
                      {{ pdf.sisterFile.name }}
                    </span>
                    <span
                      v-else
                      class="sister-chip sister-chip--muted"
                      :data-e2e="`drive-no-sister-${pdf.id}`"
                    >
                      {{ t('drive.sisterMissing') }}
                    </span>
                    <span v-if="pdf.sizeBytes" class="node-meta">{{
                      formatSize(pdf.sizeBytes)
                    }}</span>
                  </div>
                </div>

                <div class="pdf-actions" @click.stop>
                  <button
                    v-if="pdf.hasDoclingSister"
                    type="button"
                    class="row-action-btn"
                    :disabled="store.openingFileId === pdf.id"
                    :data-e2e="`drive-open-analysis-${pdf.id}`"
                    @click="handleOpenAnalysis(pdf)"
                  >
                    {{
                      store.openingFileId === pdf.id
                        ? t('drive.openingAnalysis')
                        : pdf.openedAnalysisId
                          ? t('drive.viewAnalysis')
                          : t('drive.openAnalysis')
                    }}
                  </button>
                </div>
              </div>
            </div>

            <div v-if="store.nextPageToken" class="load-more-row">
              <button
                type="button"
                class="secondary-btn"
                :disabled="store.loadingMore"
                @click="store.loadMore()"
              >
                {{ t('drive.loadMore') }}
              </button>
            </div>
          </div>
        </section>

        <!-- Right pane: live Range PDF preview -->
        <DrivePdfPreviewPane
          :pdf="store.selectedPdf"
          :opening="store.selectedPdf !== null && store.openingFileId === store.selectedPdf.id"
          @open-analysis="handleOpenAnalysis"
        />
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { appLocale } from '@/shared/appConfig'
import { formatRelativeTime, formatSize } from '@/shared/format'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { useGoogleDriveStore } from '../store'
import type { DrivePdfItem } from '../types'
import DrivePdfPreviewPane from './DrivePdfPreviewPane.vue'

type FilterMode = 'all' | 'paired' | 'unpaired'

const store = useGoogleDriveStore()
const router = useRouter()
const { t } = useI18n()

const searchQuery = ref('')
const filterMode = ref<FilterMode>('all')

const pairedCount = computed(() => store.pdfs.filter((p) => p.hasDoclingSister).length)
const unpairedCount = computed(() => store.pdfs.filter((p) => !p.hasDoclingSister).length)

const filteredFolders = computed(() => {
  if (filterMode.value !== 'all') return []
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return store.folders
  return store.folders.filter((folder) => folder.name.toLowerCase().includes(q))
})

const filteredPdfs = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return store.pdfs.filter((pdf) => {
    if (filterMode.value === 'paired' && !pdf.hasDoclingSister) return false
    if (filterMode.value === 'unpaired' && pdf.hasDoclingSister) return false
    if (!q) return true
    return (
      pdf.name.toLowerCase().includes(q) ||
      (pdf.sisterFile?.name.toLowerCase().includes(q) ?? false)
    )
  })
})

function clearFilters(): void {
  searchQuery.value = ''
  filterMode.value = 'all'
}

async function handleOpenAnalysis(pdf: DrivePdfItem): Promise<void> {
  const res = await store.openSisterAnalysis(pdf)
  if (res) {
    await router.push({
      name: ROUTES.ANALYSIS_DETAIL,
      params: { id: res.analysisId },
    })
  }
}
</script>

<style scoped>
.drive-browser {
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-width: 1320px;
  margin: 0 auto;
  height: 100%;
}

.skeleton-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 20px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.skeleton-line {
  height: 40px;
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}

.skeleton-line--lg {
  height: 64px;
}

.error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-radius: var(--radius);
  border: 1px solid var(--error);
  background: color-mix(in srgb, var(--error) 10%, var(--bg-surface));
  color: var(--text);
  font-size: 13px;
}

.connect-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  gap: 12px;
  max-width: 540px;
  margin: 48px auto;
  padding: 28px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
}

.connect-header {
  display: flex;
  align-items: center;
  gap: 12px;
}

.connect-icon-wrap {
  width: 36px;
  height: 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  background: var(--accent-muted);
  color: var(--accent);
  flex-shrink: 0;
}

.connect-icon-wrap svg {
  width: 20px;
  height: 20px;
}

.connect-title {
  font-size: 17px;
  font-weight: 600;
  color: var(--text);
}

.connect-subtitle {
  font-size: 13px;
  color: var(--text-secondary);
  max-width: 48ch;
  line-height: 1.5;
  text-wrap: pretty;
}

.connect-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 6px;
}

.connection-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.account-info {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text);
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--success);
}

.mode-badge {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text-secondary);
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 2px 8px;
}

.strip-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(360px, 1fr);
  gap: 16px;
  flex: 1;
  min-height: 0;
}

.explorer-pane {
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  overflow: hidden;
  min-height: 460px;
}

.explorer-toolbar {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-elevated);
}

.folder-crumbs {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

.crumb-sep {
  color: var(--text-muted);
  font-size: 12px;
}

.crumb-btn {
  padding: 3px 8px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
  background: transparent;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.crumb-btn:hover {
  color: var(--text);
  background: var(--bg-hover);
}

.crumb-btn.active {
  color: var(--text);
  font-weight: 600;
  background: var(--bg-surface);
  border-color: var(--border);
}

.filter-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.search-input {
  flex: 1;
  min-width: 180px;
  height: 32px;
  padding: 0 10px;
  font-size: 13px;
  color: var(--text);
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.filter-pills {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}

.filter-pill {
  height: 28px;
  padding: 0 9px;
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 999px;
  cursor: pointer;
}

.filter-pill.active {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--accent-muted);
}

.folder-loading,
.folder-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 40px 20px;
  font-size: 13px;
  color: var(--text-secondary);
}

.nodes-list {
  flex: 1;
  overflow-y: auto;
}

.node-section {
  display: flex;
  flex-direction: column;
}

.section-label {
  padding: 8px 14px;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-muted);
  background: var(--bg);
  border-bottom: 1px solid var(--border);
}

.folder-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 11px 14px;
  text-align: left;
  background: transparent;
  border: none;
  border-bottom: 1px solid var(--border);
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
  transition: background var(--transition);
}

.folder-row:hover {
  background: var(--bg-hover);
}

.folder-icon {
  width: 17px;
  height: 17px;
  color: var(--text-secondary);
  flex-shrink: 0;
}

.pdf-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  transition: background var(--transition);
}

.pdf-row:hover {
  background: var(--bg-hover);
}

.pdf-row.selected {
  background: color-mix(in srgb, var(--accent-muted) 65%, transparent);
}

.pdf-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.pdf-title-line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.pdf-icon {
  width: 15px;
  height: 15px;
  color: var(--accent);
  flex-shrink: 0;
}

.node-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pdf-sub-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding-left: 23px;
}

.sister-chip {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--border);
}

.sister-chip--ready {
  color: var(--success);
  border-color: color-mix(in srgb, var(--success) 40%, var(--border));
  background: color-mix(in srgb, var(--success) 10%, transparent);
}

.sister-chip--muted {
  color: var(--text-muted);
  background: var(--bg-elevated);
}

.opened-pill {
  font-size: 11px;
  font-weight: 600;
  color: var(--accent);
  background: var(--accent-muted);
  border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--border));
  border-radius: 999px;
  padding: 1px 6px;
}

.node-meta {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  margin-left: auto;
}

.pdf-sub-line .node-meta {
  margin-left: 0;
}

.pdf-actions {
  flex-shrink: 0;
}

.row-action-btn {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 600;
  color: #09090b;
  background: var(--accent);
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.row-action-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.row-action-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.primary-btn {
  height: 36px;
  padding: 0 16px;
  font-size: 13px;
  font-weight: 600;
  color: #09090b;
  background: var(--accent);
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.primary-btn:hover:not(:disabled) {
  background: var(--accent-hover);
}

.secondary-btn {
  height: 32px;
  padding: 0 12px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text);
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  cursor: pointer;
}

.secondary-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
}

.primary-btn:disabled,
.secondary-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.load-more-row {
  display: flex;
  justify-content: center;
  padding: 12px;
}

.spinner {
  width: 22px;
  height: 22px;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: drive-browser-spin 0.65s linear infinite;
}

@keyframes drive-browser-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 960px) {
  .workspace-grid {
    grid-template-columns: 1fr;
  }
}
</style>
