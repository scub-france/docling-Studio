<template>
  <article
    class="turn"
    :data-status="turn.status"
    :data-level="turn.level"
    :data-found="turn.found ?? undefined"
    :data-id="turn.id"
    data-e2e="chat-turn"
  >
    <div class="turn-q">
      <!-- With several turns, the question shows its own result in the rail. -->
      <button
        v-if="selectable"
        type="button"
        class="bubble bubble--btn"
        :aria-pressed="shown"
        :title="t('chat.turn.show')"
        data-e2e="chat-question"
        @click="emit('show')"
      >
        {{ turn.question }}
      </button>
      <p v-else class="bubble" data-e2e="chat-question">{{ turn.question }}</p>
    </div>
    <p v-if="turn.standalone" class="turn-understood" data-e2e="chat-understood-as">
      {{ t('chat.turn.understoodAs') }} <q>{{ turn.standalone }}</q>
    </p>

    <p v-if="running" class="turn-status" role="status" data-e2e="chat-status">{{ status }}</p>

    <ChatAnswer
      v-if="turn.answer && turn.found !== false"
      :answer="turn.answer"
      :citations="turn.citations"
      :claims="turn.claims"
      :live="running"
      :focus="focus"
      @cite="(n) => emit('cite', n)"
    />

    <ChatNotFound
      v-if="turn.status === 'completed' && turn.found === false"
      :sources="turn.sources"
      :documents="turn.documents"
      :skipped="turn.skipped"
    />

    <!-- No model wrote here: the sections read are the result. -->
    <template v-if="turn.level === 'find' && turn.reads.length">
      <ChatFound :reads="turn.reads" :candidates="turn.candidates" />
      <p v-if="turn.status === 'completed'" class="turn-note" data-e2e="chat-find-note">
        {{ t('chat.find.note') }}
        <RouterLink :to="{ name: ROUTES.SETTINGS }" class="turn-link">
          {{ t('chat.find.plug') }}
        </RouterLink>
      </p>
    </template>

    <p v-if="turn.status === 'cancelled'" class="turn-end" data-e2e="chat-stopped">
      <span class="ui-chip ui-chip--label">{{ t('chat.turn.stopped') }}</span>
      {{ t('chat.turn.stoppedNote') }}
    </p>
    <p v-if="turn.status === 'interrupted'" class="turn-end" role="alert">
      <span class="ui-chip ui-chip--label ui-chip--warning">{{ t('chat.turn.interrupted') }}</span>
      {{ t('chat.turn.interruptedNote') }}
      <button
        type="button"
        class="ui-btn ui-btn--sm"
        :disabled="busy"
        data-e2e="chat-retry"
        @click="emit('retry')"
      >
        {{ t('chat.turn.askAgain') }}
      </button>
    </p>
    <p
      v-if="turn.failure"
      class="turn-end"
      role="alert"
      :data-code="turn.failure.code"
      data-e2e="chat-failure"
    >
      <span class="ui-chip ui-chip--label ui-chip--error">{{ t('chat.turn.failed') }}</span>
      <span :title="turn.failure.message">{{ t(`chat.failure.${turn.failure.code}`) }}</span>
      <button
        v-if="turn.failure.retryable"
        type="button"
        class="ui-btn ui-btn--sm"
        :disabled="busy"
        data-e2e="chat-retry"
        @click="emit('retry')"
      >
        {{ t('chat.turn.retry') }}
      </button>
    </p>

    <ChatSummaryLine
      v-if="turn.summary || turn.citations.length"
      :turn="turn"
      @check="checkFirst"
    />
    <p v-if="turn.sent?.provider" class="turn-sent" data-e2e="chat-sent">
      {{
        t('chat.turn.sent', {
          provider: turn.sent.provider,
          sections: plural('chat.sections', turn.sent.sections),
          documents: count(turn.sent.documents),
        })
      }}
    </p>
  </article>
</template>

<script setup lang="ts">
/**
 * One turn: the question, how it was understood, then what came back. While
 * it runs, a line says what it is doing; once over, it says how it ended:
 * an answer, a "not found" with what was read, a stop or a failure, each
 * with what was written until then.
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { useChatWords } from '../words'
import { phaseOf } from '../turnPhase'
import type { ChatTurn } from '../types'
import ChatAnswer from './ChatAnswer.vue'
import ChatFound from './ChatFound.vue'
import ChatNotFound from './ChatNotFound.vue'
import ChatSummaryLine from './ChatSummaryLine.vue'

const props = defineProps<{
  turn: ChatTurn
  /** Its result is the one the rail shows. */
  shown: boolean
  /** The conversation has other turns: this one can be picked for the rail. */
  selectable: boolean
  /** The citation in focus, when it is one of this turn. */
  focus: number | null
  /** A turn runs in the conversation: nothing can be asked again yet. */
  busy: boolean
}>()
const emit = defineEmits<{ cite: [n: number]; retry: []; show: [] }>()
const { t } = useI18n()
const { count, plural } = useChatWords()

const running = computed(() => props.turn.status === 'running')

/** What a running turn is doing, in words. */
function sayStatus(turn: ChatTurn): string {
  const kept = turn.documents.filter((document) => document.kept).length
  const last = turn.reads[turn.reads.length - 1]
  const reading = (): string =>
    last.round > 1
      ? t('chat.status.readingRound', { title: last.title, round: last.round })
      : t('chat.status.reading', { title: last.title })
  switch (phaseOf(turn)) {
    case 'selecting':
      return turn.perimeter.kind === 'document'
        ? t('chat.status.opening')
        : t('chat.status.selecting', { documents: count(turn.perimeter.size) })
    case 'ranking':
      return t('chat.status.ranking', { documents: count(kept), size: turn.perimeter.size })
    case 'reading':
      return reading()
    case 'answering':
      return t('chat.status.answering')
    case 'proving':
      // Without a model nothing is left to check: the reading is what ends.
      return turn.level === 'answer' || !last ? t('chat.status.proving') : reading()
  }
}
const status = computed(() => sayStatus(props.turn))

/** Go to the first citation to check. */
function checkFirst(): void {
  const first = props.turn.citations.find((citation) => citation.certainty.level === 'uncertain')
  if (first) emit('cite', first.n)
}
</script>

<style scoped>
.turn {
  display: flex;
  min-width: 0;
  max-width: 680px;
  flex-direction: column;
  gap: 14px;
}
.turn-q {
  display: flex;
  justify-content: flex-end;
}
.bubble {
  max-width: 85%;
  margin: 0;
  padding: 10px 15px;
  border: 0;
  border-radius: 18px 18px 5px 18px;
  background: var(--text);
  color: var(--bg-surface);
  font: inherit;
  font-size: 14px;
  line-height: 1.45;
  text-align: left;
  animation: turn-rise 320ms var(--ease-out) both;
}
.bubble--btn {
  cursor: pointer;
  transition: box-shadow var(--transition);
}
/* The turn whose result the rail shows. */
.bubble--btn[aria-pressed='true'] {
  box-shadow:
    0 0 0 2px var(--bg-surface),
    0 0 0 4px var(--chunk-highlight);
}
.bubble--btn:focus-visible {
  outline: none;
  box-shadow:
    0 0 0 2px var(--bg-surface),
    0 0 0 4px var(--accent);
}
.turn-understood {
  margin: -6px 0 0;
  color: var(--text-muted);
  font-size: 12px;
  text-align: right;
}
.turn-understood q {
  color: var(--text-secondary);
}
/* What the turn is doing: a light passes over the words while it works. */
.turn-status {
  min-height: 19px;
  margin: 0;
  background: linear-gradient(
      100deg,
      var(--text-muted) 0%,
      var(--text-muted) 40%,
      var(--text) 50%,
      var(--text-muted) 60%,
      var(--text-muted) 100%
    )
    0 0 / 220% 100%;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  font-size: 13px;
  line-height: 1.4;
  animation: turn-shimmer 1.6s linear infinite;
}
.turn-note,
.turn-sent {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.45;
}
.turn-sent {
  color: var(--text-muted);
  font-size: 12px;
}
.turn-link {
  color: var(--accent-text);
  font-weight: 500;
}
.turn-end {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
}
@keyframes turn-rise {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
}
@keyframes turn-shimmer {
  from {
    background-position: 100% 0;
  }
  to {
    background-position: -120% 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .bubble,
  .turn-status {
    animation: none;
  }
  .turn-status {
    background: none;
    color: var(--text-secondary);
  }
  .bubble--btn {
    transition: none;
  }
}
</style>
