<template>
  <aside class="ask-panel" :aria-label="t('ask.title')" :data-level="level" data-e2e="ask-panel">
    <header class="ask-head">
      <h2 class="ask-title">{{ t('ask.title') }}</h2>
      <span class="ask-model" :class="{ 'ask-model--on': level === 'answer' }">
        <span class="ask-model__dot" aria-hidden="true" />
        {{ modelLabel }}
      </span>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm ui-btn--delete"
        :disabled="!store.turns.length"
        :aria-label="t('ask.clear')"
        :title="t('ask.clear')"
        data-e2e="ask-clear"
        @click="store.clear()"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />
        </svg>
      </button>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        :aria-label="t('ask.close')"
        :title="t('ask.close')"
        data-e2e="ask-close"
        @click="emit('close')"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>

    <div ref="body" class="ask-body" @scroll.passive="onScroll">
      <p v-if="store.threadError" class="ask-notice" role="alert" data-e2e="ask-thread-error">
        {{ t('ask.threadError') }}
      </p>
      <AskInvitation
        v-if="!store.turns.length && !store.loading"
        :level="level"
        :starters="starters"
        :disabled="!ready"
        @ask="(question) => ask(question, null)"
      />
      <AskTurnCard
        v-for="turn in store.turns"
        :key="turn.id"
        :turn="turn"
        :active="turn.id === store.activeTurn?.id"
        :focus-n="store.focus?.turnId === turn.id ? store.focus.n : null"
        :page-count="pageCount"
        :busy="store.running || !ready"
        @cite="(n) => cite(turn, n)"
        @section="(read) => openSection(turn, read)"
        @again="askAgain"
      />
    </div>

    <!-- Said where the question is typed: with a model outside the machine,
         what Ask reads to answer leaves it. -->
    <p v-if="remote" class="ask-remote" data-e2e="ask-remote-notice">
      <svg
        width="13"
        height="13"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M12 19V5M5 12l7-7 7 7" />
      </svg>
      {{ t('ask.remoteNotice', { company: remote }) }}
    </p>
    <AskComposer
      ref="composer"
      :scope="activeScope"
      :running="store.running"
      :disabled="!ready"
      @ask="(question) => ask(question, activeScope)"
      @stop="store.stop()"
      @clear-scope="dismissedScope = scope?.ref ?? null"
    />
  </aside>
</template>

<script setup lang="ts">
/**
 * Ask, docked on the right of the analysis: a conversation about the
 * document on screen. Each answer cites its exact words, and those words are
 * passed over with a highlighter on the page beside it; the panel says which
 * citation or section was pointed at, and whoever mounts it shows it on the
 * page. Where no model writes answers (`find`), the panel shows where the
 * document speaks of what is asked.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from '@/shared/i18n'
import { starterQuestions, type AskOutline } from '../starters'
import { useAskStore } from '../store'
import type { AskCitation, AskLevel, AskRead, AskScope, AskTurn } from '../types'
import AskComposer from './AskComposer.vue'
import AskInvitation from './AskInvitation.vue'
import AskTurnCard, { type AskAgain } from './AskTurnCard.vue'

const props = defineProps<{
  level: AskLevel
  /** Who writes the answers, outside the machine: what is read is sent to them. */
  remote?: string | null
  /** The section of the block selected on the page; null when there is none. */
  scope: AskScope | null
  /** What the document holds, to offer first questions it can answer. */
  outline: AskOutline
  pageCount: number
  /** The content of the analysis is on screen: questions can be asked. */
  ready: boolean
}>()
const emit = defineEmits<{
  close: []
  /** A citation was pointed at: show its passage on the page. */
  cite: [citation: AskCitation]
  /** A section was pointed at: show it on the page. */
  section: [read: AskRead]
}>()

const { t } = useI18n()
const store = useAskStore()
const body = ref<HTMLElement | null>(null)
const composer = ref<InstanceType<typeof AskComposer> | null>(null)

const starters = computed(() => starterQuestions(props.outline, t))
const modelLabel = computed(() => {
  if (props.level === 'find') return t('ask.model.none')
  const named = [...store.turns].reverse().find((turn) => turn.modelId)?.modelId
  if (named) return named
  // Anthropic's model has a name of its own.
  if (props.remote) return props.remote === 'Anthropic' ? 'Claude' : props.remote
  return t('ask.model.local')
})

// ------------------------------------------------------------ the scope

/** The section sent away with its cross: the whole document, until another one is selected. */
const dismissedScope = ref<string | null>(null)
const activeScope = computed(() =>
  props.scope && props.scope.ref !== dismissedScope.value ? props.scope : null,
)
watch(
  () => props.scope?.ref ?? null,
  (ref) => {
    // Nothing selected any more: selecting the section again asks inside it again.
    if (ref === null) dismissedScope.value = null
  },
)

// ------------------------------------------------------------ asking

/** The reader is at the end of the conversation: what arrives stays in view. */
let pinned = true

function ask(question: string, scope: AskScope | null, alsoRead: string[] = []): void {
  pinned = true
  void store.ask(question, { scope, alsoRead })
}
/** The same question, wider: one more section read, or the whole document. */
function askAgain({ turn, alsoRead, wholeDocument }: AskAgain): void {
  const refs = alsoRead ? [...turn.alsoRead, alsoRead] : turn.alsoRead
  ask(turn.question, wholeDocument ? null : turn.scope, refs)
}
function cite(turn: AskTurn, n: number): void {
  const citation = turn.citations.find((candidate) => candidate.n === n)
  if (!citation) return
  store.focusCitation(turn.id, n)
  emit('cite', citation)
}
function openSection(turn: AskTurn, read: AskRead): void {
  store.activate(turn.id)
  emit('section', read)
}

// ------------------------------------------------------------ following the answer

function onScroll(): void {
  const el = body.value
  if (el) pinned = el.scrollHeight - el.scrollTop - el.clientHeight < 80
}
const growth = computed(() => {
  const last = store.turns[store.turns.length - 1]
  return last
    ? `${store.turns.length}:${last.state}:${last.answer.length}:${last.reads.length}:${last.citations.length}`
    : ''
})
watch(growth, async () => {
  if (!pinned) return
  await nextTick()
  const el = body.value
  if (el) el.scrollTop = el.scrollHeight
})

onMounted(() => composer.value?.focus())
</script>

<style scoped>
.ask-panel {
  position: relative;
  z-index: 8;
  display: flex;
  flex: none;
  /* Docked at every width: nothing goes over the page. It gives up width
     before the page does. */
  width: clamp(320px, 34vw, 460px);
  max-width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  border-left: 1px solid var(--border);
  /* A wash of highlighter at the top: the panel's signature. */
  background:
    radial-gradient(
      120% 220px at 80% -60px,
      rgba(255, 225, 77, 0.3),
      rgba(255, 158, 196, 0.14) 45%,
      transparent 75%
    ),
    var(--bg-surface);
}
.ask-head {
  display: flex;
  height: 50px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  gap: 4px;
  padding: 0 10px 0 18px;
}
.ask-title {
  margin: 0;
  color: var(--text);
  font-size: 15px;
  font-weight: 650;
  letter-spacing: -0.01em;
}
.ask-model {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  margin: 0 auto 0 10px;
  overflow: hidden;
  color: var(--text-muted);
  font:
    500 11px/1 var(--font-mono),
    monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ask-model__dot {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: var(--text-faint);
}
.ask-model--on .ask-model__dot {
  background: var(--success);
  box-shadow: 0 0 0 3px var(--success-muted);
}
.ask-body {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 26px;
  padding: 10px 18px 12px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.ask-remote {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin: 0;
  padding: 8px 16px 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.45;
}
.ask-remote svg {
  flex: none;
  margin-top: 2px;
}
.ask-notice {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--warning-muted);
  color: var(--text-secondary);
  font-size: 13px;
}
</style>
