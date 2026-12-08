<template>
  <div class="history-list">
    <div v-if="store.analyses.length === 0" class="ui-empty">
      {{ t('history.empty') }}
    </div>
    <ul v-else class="ui-card history-items">
      <li
        v-for="analysis in store.analyses"
        :key="analysis.id"
        class="ui-row ui-row--link history-item"
      >
        <!-- The name is the real button; its ::after stretches over the row so
             the whole row still opens the analysis, keyboard included. -->
        <button type="button" class="item-open" @click="openAnalysis(analysis)">
          {{ analysis.documentFilename }}
        </button>
        <span class="ui-chip ui-chip--label item-status" :class="STATUS_CHIP[analysis.status]">
          <span class="ui-chip__dot" aria-hidden="true" />
          {{ analysis.status }}
        </span>
        <span class="ui-mono item-meta">
          <time :datetime="analysis.createdAt">{{ formatDate(analysis.createdAt) }}</time>
          <template v-if="analysis.completedAt">
            <span aria-hidden="true"> · </span>{{ formatDuration(analysis) }}
          </template>
        </span>
        <button
          type="button"
          class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm item-delete"
          :title="t('analyses.delete')"
          :aria-label="t('analyses.delete')"
          @click.stop="store.remove(analysis.id)"
        >
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7l1-3h4l1 3" />
          </svg>
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'
import { useHistoryStore } from '../store'
import { useI18n } from '../../../shared/i18n'
import type { AnalysisStatus, AnalysisSummary } from '../../../shared/types'

// Same tones as the Analyses list: queued waits, running works.
const STATUS_CHIP: Readonly<Record<AnalysisStatus, string>> = {
  PENDING: 'ui-chip--warning',
  RUNNING: 'ui-chip--info',
  COMPLETED: 'ui-chip--success',
  FAILED: 'ui-chip--error',
}

const store = useHistoryStore()
const router = useRouter()
const { t } = useI18n()

function openAnalysis(analysis: AnalysisSummary) {
  router.push({ name: 'studio', query: { analysisId: analysis.id } })
}

function formatDate(iso: string) {
  if (!iso) return ''
  return new Date(iso).toLocaleString()
}

function formatDuration(analysis: AnalysisSummary) {
  if (!analysis.startedAt || !analysis.completedAt) return ''
  const ms = new Date(analysis.completedAt!).getTime() - new Date(analysis.startedAt!).getTime()
  const secs = Math.round(ms / 1000)
  return secs < 60 ? `${secs}s` : `${Math.floor(secs / 60)}m ${secs % 60}s`
}
</script>

<style scoped>
.history-items {
  max-width: 1120px;
  margin: 0 auto;
  list-style: none;
  overflow: hidden;
}

.history-item {
  position: relative;
  min-height: 52px;
  gap: 14px;
}

.item-open {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  padding: 0;
  border: 0;
  background: none;
  color: var(--text);
  font: inherit;
  font-size: 13.5px;
  font-weight: 500;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}
.item-open::after {
  content: '';
  position: absolute;
  inset: 0;
}
.item-open:focus-visible {
  outline: none;
}
.item-open:focus-visible::after {
  box-shadow: inset var(--focus-ring);
}

.item-meta {
  flex: none;
  color: var(--text-secondary);
  white-space: nowrap;
}

/* Above the stretched open target, so a click here never opens the row. */
.item-delete {
  position: relative;
  z-index: 1;
  color: var(--text-muted);
}
.item-delete:hover:not(:disabled) {
  background: var(--error-muted);
  color: var(--error);
}
.icon {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

@media (max-width: 640px) {
  .item-meta {
    display: none;
  }
}
</style>
