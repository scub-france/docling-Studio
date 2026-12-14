<template>
  <ul class="sources" :aria-label="t('ask.sources')">
    <li v-for="(citation, index) in citations" :key="citation.n">
      <!-- The whole card goes to the passage on the page. -->
      <button
        type="button"
        class="source"
        :class="{ 'source--focus': focusN === citation.n }"
        :style="{ ...penStyle(citation.n), '--i': index }"
        :data-n="citation.n"
        :data-verified="citation.verified"
        :data-ref="citation.ref"
        data-e2e="ask-source"
        @click="emit('cite', citation.n)"
      >
        <span class="source-head">
          <span class="source-n" aria-hidden="true">{{ citation.n }}</span>
          <span class="source-where">{{ whereOf(citation) }}</span>
          <span v-if="citation.verified" class="source-check source-check--ok">
            <svg
              width="11"
              height="11"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="3"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M5 12.5l4.5 4.5L19 7.5" />
            </svg>
            {{ t('ask.source.verified') }}
          </span>
          <span v-else class="source-check source-check--missing">
            {{ t('ask.source.notFound') }}
          </span>
        </span>
        <span v-if="citation.sectionTitle" class="source-section">{{ citation.sectionTitle }}</span>
        <span class="source-quote">{{ t('ask.source.quote', { quote: citation.quote }) }}</span>
      </button>
    </li>
  </ul>
</template>

<script setup lang="ts">
/**
 * The sources of an answer: each citation with its number, where it comes
 * from, its exact words, and whether those words were found in the document.
 */
import { useI18n } from '@/shared/i18n'
import { penStyle } from '../pens'
import type { AskCitation } from '../types'

defineProps<{
  citations: readonly AskCitation[]
  /** The citation last pointed at, on this turn. */
  focusN: number | null
}>()
const emit = defineEmits<{ cite: [n: number] }>()
const { t } = useI18n()

/** "Table · page 11": the type of the element quoted, as the editor names it. */
function whereOf(citation: AskCitation): string {
  const key = `analysisEditor.type.${citation.label}`
  const named = t(key)
  const type = named === key ? citation.label : named
  const page = citation.page === null ? '' : t('ask.page', { n: citation.page })
  return [type, page].filter(Boolean).join(' · ')
}
</script>

<style scoped>
.sources {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.source {
  position: relative;
  display: flex;
  width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px 10px 18px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  color: var(--text);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--transition),
    box-shadow var(--transition),
    transform 140ms var(--ease-out);
  animation: source-in 340ms calc(var(--i) * 70ms) var(--ease-out) backwards;
}
/* The pen of the citation, down the side of its card. */
.source::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 4px;
  background: var(--pen);
  content: '';
}
.source:hover {
  border-color: var(--border-light);
  box-shadow: var(--shadow-sm);
  transform: translateY(-1px);
}
.source:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.source--focus {
  border-color: var(--pen);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--pen) 45%, transparent);
}
.source-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.source-n {
  display: inline-flex;
  width: 18px;
  height: 18px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--pen);
  color: var(--pen-ink);
  font:
    700 11px/1 var(--font-mono),
    monospace;
}
.source-where {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.source-check {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 600;
}
.source-check--ok {
  color: var(--success);
}
.source-check--missing {
  color: var(--warning);
}
.source-section {
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.source-quote {
  color: var(--text-secondary);
  font:
    400 14px/1.5 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
  overflow-wrap: anywhere;
}
@keyframes source-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .source {
    transition: none;
    animation: none;
  }
  .source:hover {
    transform: none;
  }
}
</style>
