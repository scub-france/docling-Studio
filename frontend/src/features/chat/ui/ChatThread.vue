<template>
  <div class="thread">
    <div v-if="!turns.length" class="invitation" data-e2e="chat-invitation">
      <h2 class="inv-title">
        {{ t('chat.invitation.title1') }}<br />{{ t('chat.invitation.title2Before')
        }}<mark class="inv-pen">{{ t('chat.invitation.title2Marked') }}</mark
        >{{ t('chat.invitation.title2After') }}
      </h2>
      <p class="inv-text">{{ t('chat.invitation.text') }}</p>
    </div>

    <template v-for="(turn, index) in turns" :key="turn.id">
      <p
        v-if="index > 0 && changed(turns[index - 1].perimeter, turn.perimeter)"
        class="divider"
        data-e2e="chat-perimeter-divider"
      >
        <span>
          {{ t('chat.divider.changed') }}
          <b>{{ sayTurn(turns[index - 1]) }}</b> → <b>{{ sayTurn(turn) }}</b
          >.
        </span>
      </p>
      <ChatTurn
        :turn="turn"
        :shown="turn.id === shownId"
        :selectable="turns.length > 1"
        :focus="focus?.turnId === turn.id ? focus.n : null"
        :busy="busy"
        :margin="margin?.turnId === turn.id ? margin : null"
        :unfolded="unfolded"
        :rechecking="rechecking === turn.id"
        @cite="(n) => emit('cite', turn.id, n)"
        @point="(n) => emit('point', n === null ? null : { turnId: turn.id, n })"
        @check="emit('check', turn.id)"
        @margin="(mode) => emit('margin', turn.id, mode)"
        @unfold="(n) => emit('unfold', turn.id, n)"
        @retry="emit('retry', turn.id)"
        @show="emit('show', turn.id)"
        @recheck="emit('recheck', turn.id)"
      />
    </template>

    <!-- The perimeter was changed after the last turn: what is above searched elsewhere. -->
    <p v-if="pending" class="divider" data-pending="true" data-e2e="chat-perimeter-divider">
      <span>
        {{ t('chat.divider.changed') }}
        <b>{{ sayTurn(pending) }}</b> →
        <b>{{ say(perimeter.perimeter.kind, perimeter.label, perimeter.size) }}</b
        >. {{ t('chat.divider.next') }}
      </span>
    </p>
  </div>
</template>

<script setup lang="ts">
/**
 * The turns of a conversation, oldest first. Where the perimeter changed
 * between two turns, a line says so and names both: what is above was
 * searched in one, what is below in the other.
 */
import { computed } from 'vue'
import { useI18n } from '@/shared/i18n'
import { sameSaid } from '../perimeter'
import { useChatWords } from '../words'
import type {
  CitationAt,
  ChatTurn as Turn,
  MarginMode,
  MarginState,
  PerimeterChoice,
  PerimeterSnapshot,
} from '../types'
import ChatTurn from './ChatTurn.vue'

const props = defineProps<{
  turns: Turn[]
  /** What the next question is asked over. */
  perimeter: PerimeterChoice
  /** The turn whose result the rail shows. */
  shownId: string | null
  /** The citation lit: pointed at, or picked. */
  focus: CitationAt | null
  /** A turn runs: nothing can be asked again yet. */
  busy: boolean
  /** The margin of the one turn that has it open. */
  margin: MarginState | null
  /** A page is unfolded in the place of the margin. */
  unfolded: boolean
  /** The turn whose passages are being looked for again, if any. */
  rechecking: string | null
}>()
const emit = defineEmits<{
  cite: [turnId: string, n: number]
  point: [at: CitationAt | null]
  check: [turnId: string]
  margin: [turnId: string, mode: MarginMode]
  unfold: [turnId: string, n: number]
  retry: [turnId: string]
  show: [turnId: string]
  recheck: [turnId: string]
}>()
const { t } = useI18n()
const { say } = useChatWords()

const changed = (before: PerimeterSnapshot, after: PerimeterSnapshot): boolean =>
  !sameSaid(before, after)
const sayTurn = (turn: Turn): string =>
  say(turn.perimeter.kind, turn.perimeter.label, turn.perimeter.size)

/** The last turn, when the next question will be asked over another perimeter than it was. */
const pending = computed(() => {
  const last = props.turns[props.turns.length - 1]
  const next = { kind: props.perimeter.perimeter.kind, label: props.perimeter.label }
  return last && last.status !== 'running' && !sameSaid(last.perimeter, next) ? last : null
})
</script>

<style scoped>
.thread {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 26px;
}
.invitation {
  max-width: 540px;
  margin: auto 0;
  animation: thread-rise 420ms var(--ease-out) both;
}
.inv-title {
  margin: 0;
  color: var(--text);
  font:
    600 27px/1.2 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
  letter-spacing: -0.01em;
}
.inv-pen {
  padding: 0 0.18em;
  border-radius: 0.5em 0.25em 0.45em 0.3em;
  background: var(--highlighter);
  color: var(--highlighter-ink);
}
.inv-text {
  max-width: 44ch;
  margin: 12px 0 0;
  color: var(--text-secondary);
  font-size: 14px;
  line-height: 1.55;
}
/* A perimeter change, written in the thread. */
.divider {
  display: flex;
  max-width: 680px;
  align-items: center;
  gap: 12px;
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.45;
  animation: thread-rise 380ms var(--ease-out);
}
.divider::before,
.divider::after {
  min-width: 16px;
  height: 1px;
  flex: 1;
  background: var(--border-light);
  content: '';
}
.divider span {
  max-width: 62ch;
  text-align: center;
}
.divider b {
  color: var(--text);
  font-weight: 600;
}
@keyframes thread-rise {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .invitation,
  .divider {
    animation: none;
  }
}
</style>
