<template>
  <ol class="candidates" :class="{ 'candidates--results': numbered }">
    <li
      v-for="(candidate, index) in candidates"
      :key="candidate.ref"
      class="candidate"
      :class="{ 'candidate--read': readRefs.has(candidate.ref) }"
      :style="{ '--i': index }"
      :data-ref="candidate.ref"
      :data-read="readRefs.has(candidate.ref)"
      data-e2e="ask-candidate"
    >
      <!-- The whole row goes to the section on the page. -->
      <button type="button" class="candidate-main" @click="emit('open', candidate)">
        <span v-if="numbered" class="candidate-rank" aria-hidden="true">{{
          String(index + 1).padStart(2, '0')
        }}</span>
        <span class="candidate-body">
          <span class="candidate-head">
            <span class="candidate-title">{{ candidate.title || candidate.breadcrumb }}</span>
            <span class="candidate-pages">{{ pagesOf(candidate) }}</span>
          </span>
          <span
            v-if="candidate.breadcrumb && candidate.breadcrumb !== candidate.title && !numbered"
            class="candidate-crumb"
            >{{ candidate.breadcrumb }}</span
          >
          <span v-if="candidate.snippet" class="candidate-snippet">
            <template v-for="(part, at) in snippetOf(candidate)" :key="at">
              <mark v-if="part.hit" class="hit">{{ part.text }}</mark>
              <template v-else>{{ part.text }}</template>
            </template>
          </span>
        </span>
      </button>
      <span v-if="readRefs.has(candidate.ref) && !numbered" class="candidate-state">
        {{ t('ask.candidate.read') }}
      </span>
      <button
        v-else-if="!readRefs.has(candidate.ref)"
        type="button"
        class="ui-btn ui-btn--sm candidate-also"
        :disabled="busy"
        data-e2e="ask-also-read"
        @click="emit('also-read', candidate)"
      >
        {{ t('ask.candidate.alsoRead') }}
      </button>
    </li>
  </ol>
</template>

<script setup lang="ts">
/**
 * Sections the ranker offered for a question. As results (`numbered`), they
 * are what the document says where no model writes an answer: the sections
 * read, with the words of the question pointed out. As a plain list, they
 * are what was read and what was not, each of the others one click from
 * being read too.
 */
import { useI18n } from '@/shared/i18n'
import { highlightTerms, type SnippetPart } from '../answerText'
import type { AskCandidate } from '../types'

const props = defineProps<{
  candidates: readonly AskCandidate[]
  /** The sections opened for the question. */
  readRefs: ReadonlySet<string>
  question: string
  numbered?: boolean
  /** A turn runs: nothing else can be asked. */
  busy: boolean
}>()
const emit = defineEmits<{
  open: [candidate: AskCandidate]
  'also-read': [candidate: AskCandidate]
}>()
const { t } = useI18n()

function pagesOf(candidate: AskCandidate): string {
  return candidate.pageEnd > candidate.pageStart
    ? t('ask.pages', { from: candidate.pageStart, to: candidate.pageEnd })
    : t('ask.page', { n: candidate.pageStart })
}
function snippetOf(candidate: AskCandidate): SnippetPart[] {
  return highlightTerms(candidate.snippet, props.question)
}
</script>

<style scoped>
.candidates {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.candidate {
  display: flex;
  align-items: center;
  gap: 8px;
  border-radius: var(--radius);
  animation: candidate-in 300ms calc(var(--i) * 45ms) var(--ease-out) backwards;
}
.candidate-main {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: flex-start;
  gap: 12px;
  padding: 8px 10px;
  border: 0;
  border-radius: var(--radius);
  background: transparent;
  color: var(--text);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--transition);
}
.candidate-main:hover {
  background: var(--bg-elevated);
}
.candidate-main:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.candidate-rank {
  flex: none;
  padding-top: 2px;
  color: var(--ask-rank);
  font:
    600 12px/1.4 var(--font-mono),
    monospace;
}
.candidate-body {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 3px;
}
.candidate-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.candidate-title {
  min-width: 0;
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.candidate-pages {
  flex: none;
  color: var(--text-muted);
  font:
    500 11px/1.4 var(--font-mono),
    monospace;
}
.candidate-crumb {
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* Two lines of the section, set like the document. */
.candidate-snippet {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  color: var(--text-secondary);
  font:
    400 14px/1.5 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
}
.candidates--results .candidate-snippet {
  font-size: 15px;
}
/* A word of the question, found in the section. */
.hit {
  padding: 0 0.12em;
  border-radius: 0.4em 0.2em 0.35em 0.25em;
  background-color: color-mix(in srgb, var(--highlighter) 78%, transparent);
  color: var(--on-bright);
}
.candidate-state {
  flex: none;
  padding-right: 10px;
  color: var(--success);
  font-size: 12px;
  font-weight: 600;
}
.candidate-also {
  flex: none;
  margin-right: 4px;
}
@keyframes candidate-in {
  from {
    opacity: 0;
    transform: translateY(5px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .candidate {
    animation: none;
  }
  .candidate-main {
    transition: none;
  }
}
</style>
