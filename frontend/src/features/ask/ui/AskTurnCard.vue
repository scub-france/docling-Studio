<template>
  <article
    class="turn"
    :class="{ 'turn--active': active }"
    :data-state="turn.state"
    :data-level="turn.level ?? undefined"
    :data-found="turn.found === null ? undefined : turn.found"
    data-e2e="ask-turn"
  >
    <div class="turn-question">
      <span v-if="turn.scope" class="turn-scope">
        <svg
          width="11"
          height="11"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M4 6h16M4 12h10M4 18h13" />
        </svg>
        {{ turn.scope.title }}
      </span>
      <p class="bubble" data-e2e="ask-question">{{ turn.question }}</p>
    </div>

    <AskStrip v-model:open="candidatesOpen" :turn="turn" :page-count="pageCount" />

    <!-- No model writes here: the sections read are the result. -->
    <template v-if="turn.level === 'find'">
      <AskCandidates
        v-if="results.length"
        :candidates="results"
        :read-refs="readRefs"
        :question="turn.question"
        :busy="busy"
        numbered
        @open="openSection"
      />
      <p v-if="others.length && !candidatesOpen" class="turn-others">
        <span class="turn-others__text">
          {{ t('ask.find.others', { titles: others.map((other) => other.title).join(', ') }) }}
        </span>
        <button type="button" class="turn-link" @click="candidatesOpen = true">
          {{ t('ask.find.see') }}
        </button>
      </p>
    </template>

    <AskCandidates
      v-if="candidatesOpen && listed.length"
      class="turn-candidates"
      :candidates="listed"
      :read-refs="readRefs"
      :question="turn.question"
      :busy="busy"
      @open="openSection"
      @also-read="(candidate) => askAgain({ alsoRead: candidate.ref })"
    />

    <AskAnswer
      v-if="turn.level === 'answer' && turn.answer && turn.found !== false"
      :answer="turn.answer"
      :citations="turn.citations"
      :live="turn.state === 'running'"
      @cite="(n) => emit('cite', n)"
    />

    <div v-if="notFound" class="turn-miss" data-e2e="ask-not-found">
      <p class="turn-miss__text">
        {{ turn.level === 'answer' ? t('ask.notFound.read') : t('ask.notFound.text') }}
      </p>
      <p v-if="modelNote" class="turn-miss__note" data-e2e="ask-not-found-note">{{ modelNote }}</p>
      <template v-if="elsewhere.length || turn.scope">
        <p class="turn-label">{{ t('ask.notFound.elsewhere') }}</p>
        <div class="turn-miss__actions">
          <button
            v-if="turn.scope"
            type="button"
            class="ui-btn ui-btn--sm"
            :disabled="busy"
            data-scope="document"
            data-e2e="ask-widen"
            @click="askAgain({ wholeDocument: true })"
          >
            {{ t('ask.scope.document') }}
          </button>
          <button
            v-for="candidate in elsewhere"
            :key="candidate.ref"
            type="button"
            class="ui-btn ui-btn--sm turn-miss__section"
            :disabled="busy"
            :data-ref="candidate.ref"
            data-e2e="ask-widen"
            @click="askAgain({ alsoRead: candidate.ref })"
          >
            {{ candidate.title }}
          </button>
        </div>
      </template>
    </div>

    <AskSources
      v-if="turn.citations.length"
      :citations="turn.citations"
      :focus-n="focusN"
      @cite="(n) => emit('cite', n)"
    />

    <p
      v-if="turn.level === 'find' && turn.state === 'done'"
      class="turn-note"
      data-e2e="ask-find-note"
    >
      {{ t('ask.find.noteBefore') }}<strong>{{ t('ask.find.noteStrong') }}</strong
      >{{ t('ask.find.noteAfter') }}
      <RouterLink :to="{ name: ROUTES.SETTINGS }" class="turn-link">
        {{ t('ask.find.plug') }}
      </RouterLink>
    </p>
    <p v-if="turn.stale" class="turn-note turn-note--warning">{{ t('ask.stale') }}</p>
    <p v-if="turn.state === 'error'" class="turn-error" role="alert" data-e2e="ask-error">
      {{ turn.error || t('ask.error') }}
    </p>
  </article>
</template>

<script setup lang="ts">
/**
 * One turn of the conversation: the question, the sections read for it
 * (the strip), then what came back. With a model, an answer and its
 * sources; without one, the sections themselves; and when the document
 * does not say, where else to look.
 */
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import type { AskCandidate, AskRead, AskTurn } from '../types'
import AskAnswer from './AskAnswer.vue'
import AskCandidates from './AskCandidates.vue'
import AskSources from './AskSources.vue'
import AskStrip from './AskStrip.vue'

/** Asking the same question again, wider: the whole document, or one more section. */
export interface AskAgain {
  turn: AskTurn
  alsoRead?: string
  wholeDocument?: boolean
}

const props = defineProps<{
  turn: AskTurn
  /** Its citations are the ones drawn on the page. */
  active: boolean
  /** The citation last pointed at, when it is one of this turn. */
  focusN: number | null
  pageCount: number
  /** A turn runs: nothing else can be asked. */
  busy: boolean
}>()
const emit = defineEmits<{
  cite: [n: number]
  section: [read: AskRead]
  again: [request: AskAgain]
}>()
const { t } = useI18n()

const candidatesOpen = ref(false)

const readRefs = computed(
  () =>
    new Set([
      ...props.turn.reads.map((read) => read.ref),
      ...props.turn.candidates.filter((candidate) => candidate.read).map((item) => item.ref),
    ]),
)
const candidateByRef = computed(
  () => new Map(props.turn.candidates.map((candidate) => [candidate.ref, candidate])),
)
function asCandidate(read: AskRead, index: number): AskCandidate {
  return {
    rank: index + 1,
    ref: read.ref,
    title: read.title,
    breadcrumb: read.title,
    pageStart: read.pageStart,
    pageEnd: read.pageEnd,
    estTokens: read.tokens,
    score: 1,
    read: true,
    snippet: '',
  }
}
/** The sections read, in the order they were opened: the results where no model writes. */
const results = computed(() =>
  props.turn.reads.map(
    (read, index) => candidateByRef.value.get(read.ref) ?? asCandidate(read, index),
  ),
)
/** Offered by the ranker, not read. */
const others = computed(() =>
  props.turn.candidates.filter((candidate) => !readRefs.value.has(candidate.ref)),
)
/** Under the strip: every section offered, or only the others where the ones read already show. */
const listed = computed(() => (props.turn.level === 'find' ? others.value : props.turn.candidates))

/** The turn ended and the document did not say. */
const notFound = computed(() => props.turn.state === 'done' && props.turn.found === false)
// What the model said when it found nothing, shown under the panel's own
// sentence: a small model often says it in English whatever the question.
// The server's stock sentence adds nothing to ours.
const STOCK_NOT_FOUND = 'The sections read do not answer this question.'
const modelNote = computed(() => {
  const said = props.turn.level === 'answer' ? (props.turn.answer ?? '').trim() : ''
  return said && said !== STOCK_NOT_FOUND ? said : ''
})
const elsewhere = computed(() => others.value.slice(0, 3))

function openSection(candidate: AskCandidate): void {
  const read = props.turn.reads.find((item) => item.ref === candidate.ref)
  emit(
    'section',
    read ?? {
      ref: candidate.ref,
      title: candidate.title,
      pageStart: candidate.pageStart,
      pageEnd: candidate.pageEnd,
      tokens: candidate.estTokens,
      elementRefs: [],
    },
  )
}
function askAgain(request: Omit<AskAgain, 'turn'>): void {
  emit('again', { turn: props.turn, ...request })
}
</script>

<style scoped>
.turn {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.turn-question {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 5px;
  animation: bubble-in 320ms var(--ease-out) both;
}
.turn-scope {
  display: inline-flex;
  max-width: 85%;
  align-items: center;
  gap: 5px;
  overflow: hidden;
  color: var(--text-muted);
  font:
    600 10px/1.3 var(--font-mono),
    monospace;
  letter-spacing: 0.06em;
  text-overflow: ellipsis;
  text-transform: uppercase;
  white-space: nowrap;
}
.turn-scope > svg {
  flex: none;
}
/* The question: the reader's own words, in ink. */
.bubble {
  max-width: 85%;
  margin: 0;
  padding: 10px 15px;
  border-radius: 18px 18px 5px 18px;
  background: var(--text);
  color: var(--bg-surface);
  font-size: 14px;
  line-height: 1.45;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.turn-candidates {
  margin: -4px -6px 0;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
}
.turn-others {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: -4px 0 0;
  color: var(--text-muted);
  font-size: 12.5px;
}
.turn-others__text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.turn-link {
  flex: none;
  padding: 0;
  border: 0;
  background: none;
  color: var(--accent-text);
  font: inherit;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}
.turn-link:hover {
  text-decoration: underline;
}
.turn-link:focus-visible {
  border-radius: 3px;
  outline: none;
  box-shadow: var(--focus-ring);
}
.turn-miss {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.turn-miss__note {
  margin: 6px 0 0;
  color: var(--text-muted);
  font-size: 12.5px;
  line-height: 1.5;
}

.turn-miss__text {
  margin: 0;
  color: var(--text);
  font:
    400 17px/1.55 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
}
.turn-label {
  margin: 6px 0 0;
  color: var(--text-muted);
  font:
    600 10.5px/1 var(--font-mono),
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.turn-miss__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.turn-miss__section {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.turn-note {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.5;
}
.turn-note strong {
  color: var(--text);
  font-weight: 600;
}
.turn-note--warning {
  background: var(--warning-muted);
}
.turn-error {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
@keyframes bubble-in {
  from {
    opacity: 0;
    transform: translateY(8px) scale(0.98);
  }
}
@media (prefers-reduced-motion: reduce) {
  .turn-question {
    animation: none;
  }
}
</style>
