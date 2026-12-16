<template>
  <div class="versions" data-e2e="doc-versions" :data-doc-id="documentId">
    <p v-if="failed" class="versions-note" role="alert">{{ t('library.versionsFailed') }}</p>
    <p v-else-if="!analyses" class="versions-note" role="status">
      <span class="ui-spinner" aria-hidden="true" />
      {{ t('library.versionsLoading') }}
    </p>
    <p v-else-if="!analyses.length" class="versions-note" data-e2e="doc-versions-empty">
      {{ t('library.versionsEmpty') }}
    </p>
    <ul v-else class="version-list">
      <li
        v-for="analysis in analyses"
        :key="analysis.id"
        class="version"
        :class="{ 'version--current': analysis.id === currentAnalysisId }"
        data-e2e="doc-version"
        :data-analysis-id="analysis.id"
        :data-current="analysis.id === currentAnalysisId"
      >
        <!-- The date is the link, stretched over the row: a click anywhere opens it. -->
        <RouterLink
          :to="{ name: ROUTES.ANALYSIS_DETAIL, params: { id: analysis.id } }"
          class="ui-mono version-date version-link"
          data-e2e="doc-version-open"
        >
          <time :datetime="analysis.createdAt">{{ formatDate(analysis.createdAt) }}</time>
        </RouterLink>
        <!-- A completed analysis needs no chip: only what is still to come says so. -->
        <AnalysisStatusChip
          v-if="analysis.status !== 'COMPLETED'"
          :analysis="analysis"
          hook="doc-version-status"
        />
        <span v-if="analysis.verifiedPageCount" class="ui-mono version-verified">
          {{
            pageCount
              ? t('library.verifiedPagesOf', { n: analysis.verifiedPageCount, total: pageCount })
              : t('library.verifiedPages', { n: analysis.verifiedPageCount })
          }}
        </span>
        <span
          v-if="analysis.status === 'FAILED' && analysis.errorMessage"
          class="version-error"
          :title="analysis.errorMessage"
        >
          {{ analysis.errorMessage }}
        </span>
        <span class="version-actions">
          <!-- Where "Make active" sits on the others, in the accent of the
               current one: a state shown in a button's shape, not a button. -->
          <span
            v-if="analysis.id === currentAnalysisId"
            class="ui-btn ui-btn--sm version-current"
            aria-current="true"
            data-e2e="doc-version-current"
          >
            {{ t('library.active') }}
          </span>
          <button
            v-if="analysis.status === 'COMPLETED' && analysis.id !== currentAnalysisId"
            type="button"
            class="ui-btn ui-btn--sm"
            :disabled="busy"
            data-e2e="doc-version-make-current"
            @click="emit('make-current', analysis.id)"
          >
            {{ t('library.makeActive') }}
          </button>
          <button
            type="button"
            class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--icon ui-btn--sm"
            :disabled="busy"
            :title="t('analyses.delete')"
            :aria-label="t('analyses.delete')"
            data-e2e="doc-version-delete"
            @click="emit('delete', analysis.id)"
          >
            <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7l1-3h4l1 3" />
            </svg>
          </button>
        </span>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
/**
 * The analyses of one document, newest first (#460): its versions. Each
 * opens on a click; the current one, which the document itself opens on, is
 * marked, and another completed one can take its place.
 */
import { RouterLink } from 'vue-router'

import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import type { AnalysisSummary } from '@/shared/types'
import AnalysisStatusChip from './AnalysisStatusChip.vue'

defineProps<{
  documentId: string
  /** Null while they load. */
  analyses: readonly AnalysisSummary[] | null
  currentAnalysisId: string | null
  /** Pages of the document, to say how many of them each analysis verified. */
  pageCount?: number | null
  failed?: boolean
  /** A change is being written: the buttons wait. */
  busy?: boolean
}>()
const emit = defineEmits<{ 'make-current': [analysisId: string]; delete: [analysisId: string] }>()

const { t } = useI18n()

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  )
}
</script>

<style scoped>
.versions {
  padding: 4px 12px 10px 76px;
}

.versions-note {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 8px 0;
  color: var(--text-muted);
  font-size: 12px;
}

.version-list {
  margin: 0;
  padding: 0;
  border-left: 2px solid var(--border);
  list-style: none;
}

.version {
  position: relative;
  display: flex;
  min-height: 38px;
  align-items: center;
  gap: 12px;
  padding: 0 8px 0 14px;
  border-radius: 0 var(--radius) var(--radius) 0;
  font-size: 12px;
  transition: background-color var(--transition);
}

.version:hover {
  background: var(--bg-elevated);
}

/* The current version carries the accent on the rail that joins them. */
.version--current::before {
  position: absolute;
  top: 8px;
  bottom: 8px;
  left: -2px;
  width: 2px;
  background: var(--accent);
  content: '';
}

.version-date {
  flex: none;
  color: var(--text);
  font-size: 12px;
  text-decoration: none;
}

/* Stretched over the row; the buttons sit above it. */
.version-link::after {
  position: absolute;
  inset: 0;
  content: '';
}

.version-link:focus-visible {
  outline: none;
}

.version-link:focus-visible::after {
  border-radius: var(--radius);
  box-shadow: var(--focus-ring);
}

.version-verified {
  color: var(--success);
  font-size: 12px;
}

.version-error {
  min-width: 0;
  overflow: hidden;
  color: var(--error);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.version-actions {
  position: relative;
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}

/* "Active" and "Make active" share one width, so they line up as a column. */
.version-actions > .ui-btn--sm:not(.ui-btn--icon) {
  min-width: 104px;
}

.version-current,
.version-current:hover {
  border-color: color-mix(in srgb, var(--accent) 35%, transparent);
  background: var(--accent-muted);
  box-shadow: none;
  color: var(--accent-text);
  cursor: default;
}

@media (prefers-reduced-motion: reduce) {
  .version {
    transition: none;
  }
}
</style>
