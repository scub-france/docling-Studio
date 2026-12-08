<template>
  <section class="analyses-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <p class="ui-eyebrow">
          <span>{{ t('nav.analyses') }}</span>
          <template v-if="store.analyses.length">
            <span aria-hidden="true">·</span>
            <span>{{ store.analyses.length }}</span>
          </template>
        </p>
        <h1 class="ui-title">{{ t('analyses.title') }}</h1>
      </div>
      <div class="header-actions">
        <label v-if="showList" class="filter-field">
          <span class="sr-only">{{ t('analyses.filterDocument') }}</span>
          <svg class="filter-icon" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="11" cy="11" r="6.5" />
            <path d="m20 20-4.2-4.2" />
          </svg>
          <input
            v-model="documentFilter"
            class="ui-input filter-input"
            type="search"
            :placeholder="t('analyses.filterPlaceholder')"
          />
        </label>
        <button
          type="button"
          class="ui-btn ui-btn--ghost ui-btn--icon"
          :class="{ 'is-loading': store.loading }"
          :disabled="store.loading"
          :title="t('analyses.refresh')"
          :aria-label="t('analyses.refresh')"
          @click="load"
        >
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M20 11a8 8 0 1 0-2.3 5.7" />
            <path d="M20 4v7h-7" />
          </svg>
        </button>
      </div>
    </header>

    <div class="page-body">
      <div v-if="store.loading && !store.analyses.length" class="ui-empty" role="status">
        {{ t('analyses.loading') }}
      </div>
      <div v-else-if="store.error && !store.analyses.length" class="ui-empty" role="alert">
        <span class="ui-empty__title state-error">{{ t('analyses.failed') }}</span>
      </div>
      <div v-else-if="!store.analyses.length" class="ui-empty">
        <span class="ui-empty__title">{{ t('analyses.empty') }}</span>
      </div>
      <div v-else-if="!filteredAnalyses.length" class="ui-empty">
        {{ t('analyses.noMatches') }}
      </div>
      <ul v-else class="ui-card analysis-list">
        <li
          v-for="analysis in filteredAnalyses"
          :key="analysis.id"
          class="ui-row analysis-row"
          data-e2e="analysis-row"
          :data-document-id="analysis.documentId"
        >
          <span class="cell-name" :title="analysis.documentFilename || analysis.documentId">
            {{ analysis.documentFilename || analysis.documentId }}
          </span>
          <span class="cell-status">
            <span
              class="ui-chip ui-chip--label"
              :class="STATUS_CHIP[analysis.status]"
              data-e2e="analysis-status"
              :data-status="analysis.status"
              :title="analysis.errorMessage ?? undefined"
            >
              <span
                class="ui-chip__dot"
                :class="{ 'dot-active': isActive(analysis) }"
                aria-hidden="true"
              />
              {{ getStatusLabel(analysis) }}
            </span>
            <span
              v-if="getProgressPercent(analysis) !== null"
              class="progress"
              role="progressbar"
              aria-valuemin="0"
              aria-valuemax="100"
              :aria-valuenow="getProgressPercent(analysis) ?? 0"
            >
              <span class="progress-fill" :style="{ width: `${getProgressPercent(analysis)}%` }" />
            </span>
          </span>
          <time class="ui-mono cell-date" :datetime="analysis.createdAt">
            {{ formatDate(analysis.createdAt) }}
          </time>
          <span class="ui-mono cell-id" :title="analysis.id">{{ analysis.id }}</span>
          <span class="cell-actions">
            <RouterLink
              :to="{ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysis.id } }"
              class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :title="t('analyses.open')"
              :aria-label="t('analyses.open')"
            >
              <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z" />
                <circle cx="12" cy="12" r="2.5" />
              </svg>
            </RouterLink>
            <button
              class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm row-delete"
              type="button"
              :title="t('analyses.delete')"
              :aria-label="t('analyses.delete')"
              @click="deleteAnalysis(analysis.id)"
            >
              <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7l1-3h4l1 3" />
              </svg>
            </button>
          </span>
        </li>
      </ul>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { computeAnalysisProgress } from '../features/analysis/progress'
import { useAnalysisStore } from '../features/analysis/store'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { AnalysisStatus, AnalysisSummary } from '../shared/types'

// One chip tone per lifecycle state: queued waits (warning), running works (info).
const STATUS_CHIP: Readonly<Record<AnalysisStatus, string>> = {
  PENDING: 'ui-chip--warning',
  RUNNING: 'ui-chip--info',
  COMPLETED: 'ui-chip--success',
  FAILED: 'ui-chip--error',
}

const store = useAnalysisStore()
const { t } = useI18n()
const documentFilter = ref('')

// The filter only makes sense once there is a list to filter.
const showList = computed(
  () => !(store.loading && !store.analyses.length) && !(store.error && !store.analyses.length),
)

const filteredAnalyses = computed(() => {
  const query = documentFilter.value.trim().toLocaleLowerCase()
  const analyses = query
    ? store.analyses.filter((analysis) =>
        (analysis.documentFilename || analysis.documentId).toLocaleLowerCase().includes(query),
      )
    : [...store.analyses]

  return analyses.sort((a, b) => {
    const documentOrder = getDate(b.createdAt) - getDate(a.createdAt)
    if (a.documentId !== b.documentId && documentOrder !== 0) return documentOrder
    return getDate(b.createdAt) - getDate(a.createdAt)
  })
})

async function load(): Promise<void> {
  await store.load()
  // #354 — pending and running analyses refresh until they end.
  store.followActive()
}

function isActive(analysis: AnalysisSummary): boolean {
  return analysis.status === 'RUNNING' || analysis.status === 'PENDING'
}

// A batched analysis reports its pages done; any other one has no share to show.
function getProgressPercent(analysis: AnalysisSummary): number | null {
  if (analysis.status !== 'RUNNING') return null
  const progress = computeAnalysisProgress(analysis, Date.now())
  return progress.kind === 'pages' ? progress.percent : null
}

// Show the share next to RUNNING when there is one.
function getStatusLabel(analysis: AnalysisSummary): string {
  const percent = getProgressPercent(analysis)
  if (percent === null) return analysis.status
  return `${analysis.status} · ${t('analyses.statusPercent', { percent })}`
}

async function deleteAnalysis(id: string): Promise<void> {
  if (!window.confirm(t('analyses.deleteConfirm'))) return
  await store.remove(id)
}

function getDate(value: string): number {
  return Date.parse(value) || 0
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  )
}

onMounted(load)
onBeforeUnmount(() => store.stopFollowing())
</script>

<style scoped>
.analyses-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.filter-field {
  position: relative;
  display: block;
  width: 260px;
}
.filter-icon {
  position: absolute;
  top: 50%;
  left: 11px;
  width: 15px;
  height: 15px;
  transform: translateY(-50%);
  color: var(--text-muted);
  pointer-events: none;
}
.filter-input {
  padding-left: 33px;
}
.icon,
.filter-icon {
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.icon {
  width: 16px;
  height: 16px;
}
/* The refresh arrow turns while the list reloads. */
.is-loading .icon {
  animation: spin 0.9s linear infinite;
}

.page-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px clamp(16px, 4vw, 40px) 40px;
}
.analysis-list {
  max-width: 1120px;
  margin: 0 auto;
  list-style: none;
  overflow: hidden;
}
.analysis-row {
  min-height: 54px;
  gap: 16px;
}
.analysis-row:hover {
  background: var(--bg-elevated);
}
.cell-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  color: var(--text);
  font-size: 13.5px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cell-status {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  width: 196px;
}
.progress {
  position: relative;
  width: 56px;
  height: 3px;
  overflow: hidden;
  border-radius: var(--radius-pill);
  background: var(--bg-hover);
}
.progress-fill {
  position: absolute;
  inset: 0 auto 0 0;
  border-radius: inherit;
  background: var(--info);
  transition: width 240ms var(--ease-out);
}
/* A running or queued analysis breathes, a finished one sits still. */
.dot-active {
  animation: status-breathe 1.6s ease-in-out infinite;
}
@keyframes status-breathe {
  50% {
    opacity: 0.35;
  }
}
.cell-date {
  flex: none;
  width: 150px;
  color: var(--text-secondary);
  white-space: nowrap;
}
.cell-id {
  flex: none;
  width: 92px;
  overflow: hidden;
  color: var(--text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cell-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
}
.row-delete:hover:not(:disabled) {
  background: var(--error-muted);
  color: var(--error);
}
.state-error {
  color: var(--error);
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

@media (max-width: 900px) {
  .cell-id {
    display: none;
  }
}
@media (max-width: 640px) {
  .filter-field {
    width: 100%;
  }
  .header-actions {
    flex: 1 1 100%;
  }
  .cell-date {
    display: none;
  }
  .cell-status {
    width: auto;
  }
}
@media (prefers-reduced-motion: reduce) {
  .is-loading .icon,
  .dot-active {
    animation: none;
  }
  .progress-fill {
    transition: none;
  }
}
</style>
