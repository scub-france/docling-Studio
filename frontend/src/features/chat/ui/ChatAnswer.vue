<template>
  <p
    ref="root"
    class="answer"
    :class="{ 'answer--live': live }"
    aria-live="polite"
    :aria-busy="live"
    data-e2e="chat-answer"
  >
    <template v-for="(sentence, s) in sentences" :key="s">
      <span
        :class="classOf(sentence)"
        :style="penOf(sentence)"
        :title="sentence.kind === 'unsourced' ? t('chat.answer.unsourced') : undefined"
        :data-e2e="HOOKS[sentence.kind]"
      >
        <template v-for="(piece, p) in sentence.pieces" :key="p">
          <button
            v-if="piece.kind === 'cite'"
            type="button"
            class="cite"
            :class="{
              'cite--unknown': !cited.has(piece.n),
              'cite--uncertain': uncertain(piece.n),
              'cite--focus': piece.n === focus,
            }"
            :style="cited.has(piece.n) ? documentPenStyle(cited.get(piece.n)!.label) : undefined"
            :disabled="!cited.has(piece.n)"
            :aria-label="labelOf(piece.n)"
            :aria-pressed="cited.has(piece.n) ? piece.n === focus : undefined"
            :title="whereOf(piece.n)"
            :data-n="piece.n"
            :data-doc="cited.get(piece.n)?.label"
            :data-certainty="cited.get(piece.n)?.certainty.level"
            data-e2e="chat-cite"
            @click="emit('cite', piece.n)"
            @mouseenter="emit('point', piece.n)"
            @mouseleave="emit('point', null)"
            @focus="emit('point', piece.n)"
            @blur="emit('point', null)"
          >
            {{ piece.n }}<span v-if="uncertain(piece.n)" aria-hidden="true">?</span>
          </button>
          <template v-else>
            <template v-for="(word, w) in wordsOf(piece.text)" :key="w">
              <span v-if="word.trim()" class="word">{{ word }}</span>
              <template v-else>{{ word }}</template>
            </template>
          </template>
        </template>
      </span>
    </template>
    <span v-if="live" class="caret" aria-hidden="true" />
  </p>
</template>

<script setup lang="ts">
/**
 * The answer of a turn, set like a text to read. A sentence that cites is
 * underlined with the pen of the document it cites, and each citation has
 * its numbered mark, in that colour too. A citation to check is told apart
 * by its shape, not by a colour alone: a dashed, hollow mark with a question
 * mark, and a wavy line under its sentence. A sentence nothing backs is in
 * lighter ink, dotted under.
 *
 * Every piece is rendered as text: nothing of the answer is read as markup.
 */
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from '@/shared/i18n'
import { buildAnswer, type AnswerSentence } from '../answerModel'
import { documentPenStyle } from '../colours'
import type { ChatCitation, Claim } from '../types'

const props = defineProps<{
  answer: string
  citations: readonly ChatCitation[]
  claims: readonly Claim[]
  /** Still being written. */
  live: boolean
  /** The citation in focus, when it is one of this answer. */
  focus: number | null
}>()
const emit = defineEmits<{ cite: [n: number]; point: [n: number | null] }>()

const HOOKS: Record<AnswerSentence['kind'], string | undefined> = {
  cited: 'chat-cited',
  unsourced: 'chat-unsourced',
  plain: undefined,
}

const { t } = useI18n()
const root = ref<HTMLElement | null>(null)

const sentences = computed(() => buildAnswer(props.answer, props.claims, props.live))
/** A mark can be written before its citation is known: it waits for it. */
const cited = computed(() => new Map(props.citations.map((citation) => [citation.n, citation])))

const uncertain = (n: number): boolean => cited.value.get(n)?.certainty.level === 'uncertain'

function classOf(sentence: AnswerSentence): Record<string, boolean> {
  const known = sentence.cites.filter((n) => cited.value.has(n))
  return {
    span: true,
    'span--cited': sentence.kind === 'cited' && known.length > 0,
    'span--uncertain': known.some(uncertain),
    'span--unsourced': sentence.kind === 'unsourced',
  }
}

/** A sentence takes the pen of the first document it cites. */
function penOf(sentence: AnswerSentence): Record<string, string> | undefined {
  const first = sentence.cites.map((n) => cited.value.get(n)).find(Boolean)
  return sentence.kind === 'cited' && first ? documentPenStyle(first.label) : undefined
}

function labelOf(n: number): string {
  const citation = cited.value.get(n)
  if (!citation) return t('chat.cite.pending', { n })
  const key = uncertain(n) ? 'chat.cite.uncertain' : 'chat.cite.solid'
  return t(key, { n, doc: citation.label })
}

/** Where a citation was taken from: its document, its section, its page. */
function whereOf(n: number): string | undefined {
  const citation = cited.value.get(n)
  if (!citation) return undefined
  const page = citation.page === null ? '' : ` · ${t('chat.page', { n: citation.page })}`
  return `${citation.label} · ${citation.sectionTitle}${page}`
}

/** Words and the spaces between them, so each word can come in on its own. */
function wordsOf(text: string): string[] {
  return text.split(/(\s+)/)
}

// A citation pointed at elsewhere (on its staff) is brought into view here.
watch(
  () => props.focus,
  (n) => {
    if (n === null) return
    void nextTick(() =>
      root.value
        ?.querySelector<HTMLElement>(`.cite[data-n="${n}"]`)
        ?.scrollIntoView?.({ block: 'nearest' }),
    )
  },
)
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
/* A sentence that cites: a stroke of the pen of its document, under its words. */
.span--cited {
  background-image: linear-gradient(
    transparent 0 54%,
    color-mix(in srgb, var(--pen) 72%, transparent) 54% 95%,
    transparent 95%
  );
  -webkit-box-decoration-break: clone;
  box-decoration-break: clone;
}
/* One of its citations is to check: the stroke gives way to a wavy line. */
.span--uncertain {
  background-image: none;
  text-decoration: underline wavy var(--warning);
  text-decoration-thickness: 1.5px;
  text-underline-offset: 4px;
}
/* Nothing backs it: the model's own wording. */
.span--unsourced {
  color: var(--text-secondary);
  text-decoration: underline dotted var(--text-faint);
  text-decoration-thickness: 1.5px;
  text-underline-offset: 4px;
}
/* The numbered mark of a citation: a small disc in the colour of its document. */
.cite {
  display: inline-flex;
  min-width: 16px;
  height: 16px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  margin: 0 1px 0 2px;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: var(--pen);
  color: var(--pen-ink);
  font:
    700 11px/1 var(--font-mono),
    monospace;
  text-decoration: none;
  vertical-align: 0.28em;
  white-space: nowrap;
  cursor: pointer;
  transition:
    transform 120ms var(--ease-out),
    box-shadow 200ms ease;
  animation: cite-in 260ms var(--ease-out) both;
}
.cite:hover:not(:disabled) {
  transform: scale(1.2);
}
.cite:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.cite--uncertain {
  padding: 0 4px;
  border: 1px dashed var(--warning);
  background: var(--bg-surface);
  color: var(--warning);
}
.cite--unknown {
  background: var(--bg-elevated);
  color: var(--text-muted);
  cursor: default;
}
.cite--focus {
  box-shadow:
    0 0 0 2px var(--bg-surface),
    0 0 0 3.5px var(--text);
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
}
@keyframes cite-in {
  from {
    opacity: 0;
    transform: scale(0.4);
  }
}
@keyframes caret {
  to {
    visibility: hidden;
  }
}
@media (prefers-reduced-motion: reduce) {
  .answer--live .word,
  .cite,
  .caret {
    animation: none;
  }
  .cite {
    transition: none;
  }
}
</style>
