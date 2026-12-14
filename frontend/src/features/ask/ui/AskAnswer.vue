<template>
  <p class="answer" :class="{ 'answer--live': live }" data-e2e="ask-answer">
    <template v-for="(part, index) in parts" :key="index">
      <button
        v-if="part.kind === 'cite'"
        type="button"
        class="cite"
        :class="{ 'cite--unknown': !known.has(part.n), 'cite--unverified': unverified.has(part.n) }"
        :style="penStyle(part.n)"
        :disabled="!known.has(part.n)"
        :aria-label="t('ask.citation', { n: part.n })"
        :data-n="part.n"
        data-e2e="ask-cite"
        @click="emit('cite', part.n)"
      >
        {{ part.n }}
      </button>
      <mark v-else-if="part.kind === 'quote'" class="pen" :style="penStyle(part.n)">{{
        part.text
      }}</mark>
      <template v-else>
        <template v-for="(word, at) in wordsOf(part.text)" :key="at">
          <span v-if="word.trim()" class="word">{{ word }}</span>
          <template v-else>{{ word }}</template>
        </template>
      </template>
    </template>
    <span v-if="live" class="caret" aria-hidden="true" />
  </p>
</template>

<script setup lang="ts">
/**
 * The answer, set like a text to read. The words it quotes from the document
 * are passed over with the pen of their citation, and each citation has its
 * numbered mark, which goes to the passage on the page. While the answer is
 * being written, its words come in one by one.
 */
import { computed } from 'vue'
import { useI18n } from '@/shared/i18n'
import { splitAnswer } from '@/shared/answerText'
import { penStyle } from '../pens'
import type { AskCitation } from '../types'

const props = defineProps<{
  answer: string
  citations: readonly AskCitation[]
  /** Still being written. */
  live: boolean
}>()
const emit = defineEmits<{ cite: [n: number] }>()
const { t } = useI18n()

// Only words the server found in the document go under the pen: a quote it
// did not find is the model's word, and must not look like the document's.
const verified = computed(() => props.citations.filter((citation) => citation.verified))
const unverified = computed(
  () => new Set(props.citations.filter((c) => !c.verified).map((c) => c.n)),
)
const parts = computed(() => splitAnswer(props.answer, verified.value, props.live))
/** A mark can be written before its citation is known: it waits for it. */
const known = computed(() => new Set(props.citations.map((citation) => citation.n)))

/** Words and the spaces between them, so each word can come in on its own. */
function wordsOf(text: string): string[] {
  return text.split(/(\s+)/)
}
</script>

<style scoped>
.answer {
  margin: 0;
  color: var(--text);
  font:
    400 17px/1.62 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
/* A word arrives: it fades in and comes into focus. */
.answer--live .word {
  animation: word-in 380ms var(--ease-out) both;
}
/* The quoted words, passed over with the highlighter of their citation. */
.pen {
  padding: 0.05em 0.16em;
  border-radius: 0.5em 0.25em 0.45em 0.3em;
  background-color: transparent;
  background-image: linear-gradient(
    100deg,
    transparent 0.8%,
    var(--pen) 2.6%,
    color-mix(in srgb, var(--pen) 72%, transparent) 6%,
    color-mix(in srgb, var(--pen) 63%, transparent) 92%,
    var(--pen) 96.5%,
    transparent 99%
  );
  background-repeat: no-repeat;
  background-size: 100% 100%;
  -webkit-box-decoration-break: clone;
  box-decoration-break: clone;
  color: var(--on-bright);
  animation: pen-sweep 620ms var(--ease-out) both;
}
/* The numbered mark of a citation: a small disc in the colour of its pen. */
.cite {
  display: inline-flex;
  width: 16px;
  height: 16px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  margin: 0 1px 0 2px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: var(--pen);
  color: var(--pen-ink);
  font:
    700 11px/1 var(--font-mono),
    monospace;
  vertical-align: 0.28em;
  white-space: nowrap;
  cursor: pointer;
  transition: transform 120ms var(--ease-out);
  animation: cite-in 260ms var(--ease-out) both;
}
.cite:hover:not(:disabled) {
  transform: scale(1.2);
}
.cite:focus-visible {
  outline: 2px solid var(--pen-ink);
  outline-offset: 1px;
}
.cite--unverified {
  border: 1px dashed var(--border-strong, var(--border));
  background: transparent;
  color: var(--text-muted);
}
.cite--unknown {
  background: var(--bg-elevated);
  color: var(--text-muted);
  cursor: default;
}
.caret {
  display: inline-block;
  width: 7px;
  height: 1em;
  margin-left: 2px;
  border-radius: 2px;
  background: var(--accent);
  vertical-align: -0.14em;
  animation: caret 900ms steps(2, start) infinite;
}
@keyframes word-in {
  from {
    opacity: 0;
    filter: blur(4px);
  }
  to {
    opacity: 1;
    filter: blur(0);
  }
}
@keyframes pen-sweep {
  from {
    background-size: 0% 100%;
  }
  to {
    background-size: 100% 100%;
  }
}
@keyframes cite-in {
  from {
    opacity: 0;
    transform: scale(0.4);
  }
  to {
    opacity: 1;
    transform: scale(1);
  }
}
@keyframes caret {
  to {
    visibility: hidden;
  }
}
@media (prefers-reduced-motion: reduce) {
  .answer--live .word,
  .pen,
  .cite,
  .caret {
    animation: none;
  }
  .cite {
    transition: none;
  }
}
</style>
