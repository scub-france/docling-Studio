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
        <AnalysisStatusChip :analysis="analysis" hook="doc-version-status" />
        <span
          v-if="analysis.id === currentAnalysisId"
          class="ui-chip ui-chip--label ui-chip--accent"
          data-e2e="doc-version-current"
        >
          {{ t('library.active') }}
        </span>
        <span v-if="analysis.verifiedPageCount" class="ui-mono version-verified">
          {{ t('library.verifiedPages', { n: analysis.verifiedPageCount }) }}
        </span>
        <span
          v-if="analysis.createdByName?.trim()"
          class="version-author"
          data-e2e="doc-version-author"
        >
          {{ analysis.createdByName.trim() }}
        </span>
        <span
          v-if="analysis.status === 'FAILED' && analysis.errorMessage"
          class="version-error"
          :title="analysis.errorMessage"
        >
          {{ analysis.errorMessage }}
        </span>
        <span v-if="canMakeCurrent || canDeleteAnalysis" class="version-actions">
          <button
            v-if="
              canMakeCurrent && analysis.status === 'COMPLETED' && analysis.id !== currentAnalysisId
            "
            type="button"
            class="ui-btn ui-btn--sm"
            :disabled="busy"
            data-e2e="doc-version-make-current"
            @click="emit('make-current', analysis.id)"
          >
            {{ t('library.makeActive') }}
          </button>
          <button
            v-if="canDeleteAnalysis"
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
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { useAuthStore } from '@/features/auth'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import type { AnalysisSummary } from '@/shared/types'
import AnalysisStatusChip from './AnalysisStatusChip.vue'

const props = withDefaults(
  defineProps<{
    documentId: string
    /** Null while they load. */
    analyses: readonly AnalysisSummary[] | null
    currentAnalysisId: string | null
    failed?: boolean
    /** A change is being written: the buttons wait. */
    busy?: boolean
    /** Per-document edit capability override (ADR-003 Phase B). */
    canEdit?: boolean
    /** Per-document delete capability override (ADR-003 Phase B). */
    canDelete?: boolean
  }>(),
  {
    canEdit: undefined,
    canDelete: undefined,
  },
)
const emit = defineEmits<{ 'make-current': [analysisId: string]; delete: [analysisId: string] }>()

const { t } = useI18n()
const authStore = useAuthStore()
const canMakeCurrent = computed(() => props.canEdit ?? authStore.can('document:write'))
const canDeleteAnalysis = computed(() => props.canDelete ?? authStore.can('document:delete'))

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

.version-author {
  min-width: 0;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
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

@media (prefers-reduced-motion: reduce) {
  .version {
    transition: none;
  }
}
</style>
