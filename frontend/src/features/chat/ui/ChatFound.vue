<template>
  <ol class="found" data-e2e="chat-found">
    <li v-for="read in reads" :key="read.ref" :style="documentPenStyle(read.label)">
      <!-- The whole row opens the section in its analysis, where it is read at the source. -->
      <RouterLink
        class="found-row"
        :to="{
          name: ROUTES.ANALYSIS_DETAIL,
          params: { id: read.analysisId },
          query: { ref: read.elementRefs[0] ?? read.ref, page: read.pageStart },
        }"
        :data-label="read.label"
        :data-ref="read.ref"
        data-e2e="chat-found-section"
      >
        <span class="ui-mono found-mark">{{ read.label }}</span>
        <span class="found-body">
          <span class="found-title">{{ read.title }}</span>
          <span v-if="snippetOf(read)" class="found-snippet">{{ snippetOf(read) }}</span>
        </span>
        <span class="ui-mono found-page">{{ t('chat.page', { n: read.pageStart }) }}</span>
      </RouterLink>
    </li>
  </ol>
</template>

<script setup lang="ts">
/**
 * What a turn found when no model writes an answer: the sections it read, in
 * the order it opened them, each with what the ranking saw of it. A row
 * leads to the section in its analysis.
 */
import { RouterLink } from 'vue-router'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { documentPenStyle } from '../colours'
import type { SectionCandidate, SectionRead } from '../types'

const props = defineProps<{
  reads: readonly SectionRead[]
  candidates: readonly SectionCandidate[]
}>()
const { t } = useI18n()

const snippetOf = (read: SectionRead): string =>
  props.candidates.find(
    (candidate) => candidate.documentId === read.documentId && candidate.ref === read.ref,
  )?.snippet ?? ''
</script>

<style scoped>
.found {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.found-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  color: var(--text);
  text-decoration: none;
  transition:
    border-color var(--transition),
    background-color var(--transition);
  animation: found-rise 320ms var(--ease-out) backwards;
}
.found-row:hover {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}
.found-row:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.found-mark {
  display: inline-flex;
  width: 30px;
  height: 20px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: var(--pen);
  color: var(--pen-ink);
  font-size: 11px;
  font-weight: 600;
}
.found-body {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 3px;
}
.found-title {
  font-size: 14px;
  font-weight: 600;
}
.found-snippet {
  display: -webkit-box;
  overflow: hidden;
  color: var(--text-secondary);
  font:
    400 14px/1.5 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
.found-page {
  flex: none;
  padding-top: 2px;
  color: var(--text-muted);
  font-size: 12px;
}
@keyframes found-rise {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .found-row {
    transition: none;
    animation: none;
  }
}
</style>
