<template>
  <footer class="dock" data-e2e="home-dock">
    <div class="dock-doc">
      <div class="dock-meta ui-mono">
        {{ formatMonth(new Date(doc.createdAt)) }} ·
        {{ formatPages(doc.pageCount) }}
      </div>
      <div class="dock-name" :title="doc.filename">{{ doc.filename }}</div>
    </div>
    <div class="dock-facts">
      <AnalysisStatusChip
        v-if="status.status !== 'NONE'"
        :analysis="status.analysis"
        :status="status.status"
        hook="home-dock-status"
      />
      <span v-if="entry?.analysisCount" class="dock-fact ui-mono">
        {{ t('library.analysisCount', { n: entry.analysisCount }) }}
      </span>
      <span v-if="verified" class="dock-fact dock-fact--verified ui-mono">
        {{
          t('home.stacks.verified', {
            verified: verified.verified,
            total: verified.total,
          })
        }}
      </span>
    </div>
    <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="dock-library">
      {{ t('home.allDocuments') }}
    </RouterLink>
    <RouterLink
      :to="getOpenTarget(doc.id, entry)"
      class="ui-btn ui-btn--primary dock-open"
      data-e2e="home-open"
    >
      {{ t('home.stacks.open') }}
    </RouterLink>
  </footer>
</template>

<script setup lang="ts">
/**
 * The dock under the home page's table (#472): the selected document, where
 * its analysis stands, and the way in. On dark glass in both themes.
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import {
  AnalysisStatusChip,
  getDocumentStatus,
  getOpenTarget,
  getVerifiedProgress,
} from '../features/library'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { Document, DocumentAnalysisOverview } from '../shared/types'
import { useStackWords } from './stackWords'

const props = defineProps<{
  doc: Document
  entry: DocumentAnalysisOverview | undefined
}>()

const { t } = useI18n()
const { formatMonth, formatPages } = useStackWords()

const verified = computed(() => getVerifiedProgress(props.doc.pageCount, props.entry))
/** The state of the active analysis, as in the library row. */
const status = computed(() => getDocumentStatus(props.entry))
</script>

<style scoped>
.dock {
  display: flex;
  min-height: 76px;
  box-sizing: border-box;
  flex: none;
  align-items: center;
  gap: 20px;
  padding: 0 32px;
  border-top: 1px solid var(--glass-border);
  background: var(--glass-bg);
  color: var(--glass-text);
}
.dock-doc {
  min-width: 0;
  flex: 1 1 200px;
}
.dock-meta {
  color: var(--glass-muted);
  font-size: 11px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.dock-name {
  overflow: hidden;
  margin-top: 4px;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dock-facts {
  display: flex;
  overflow: hidden;
  min-width: 0;
  flex: 0 1 auto;
  white-space: nowrap;
  align-items: center;
  gap: 12px;
}
.dock-fact {
  color: var(--glass-muted);
  font-size: 12px;
}
.dock-fact--verified {
  color: var(--verified);
}
.dock-library {
  color: var(--glass-muted);
  font-size: 13px;
  text-decoration: none;
  white-space: nowrap;
}
.dock-library:hover {
  color: var(--glass-text);
}
.dock-open {
  min-height: 44px;
  padding: 0 22px;
}

/* The table needs room: below this, the page shows a list and no dock. */
@media (max-width: 720px) {
  .dock {
    display: none;
  }
}
</style>
