<template>
  <div class="strip" :class="{ 'strip--running': running }">
    <div class="strip-bars" aria-hidden="true" data-e2e="ask-strip">
      <span
        v-for="(bar, index) in bars"
        :key="index"
        class="bar"
        :class="`bar--${bar.state}`"
        :style="{ height: `${Math.round(bar.height * 100)}%`, '--i': litOrder.get(index) ?? 0 }"
      />
    </div>
    <div class="strip-line">
      <p
        class="strip-status"
        :class="{ shimmer: running }"
        role="status"
        aria-live="polite"
        data-e2e="ask-strip-status"
      >
        <template v-if="summary">
          <strong>{{ summary.read }}</strong
          >{{ summary.rest }}
        </template>
        <template v-else>{{ progress }}</template>
      </p>
      <span v-if="turn.confidence === 'low' && turn.level" class="ui-chip ui-chip--warning">
        {{ t('ask.lowConfidence') }}
      </span>
      <button
        v-if="turn.candidates.length"
        type="button"
        class="strip-toggle"
        :aria-expanded="open"
        data-e2e="ask-candidates-toggle"
        @click="open = !open"
      >
        {{ t('ask.sections') }}
        <svg
          class="strip-chevron"
          :class="{ 'strip-chevron--open': open }"
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.4"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>
    </div>
    <p v-if="turn.unreadableSections > 0" class="strip-note" data-e2e="ask-unreadable">
      {{ t('ask.unreadable', { n: turn.unreadableSections }) }}
    </p>
  </div>
</template>

<script setup lang="ts">
/**
 * The document as a row of bars, one per section: the ones read to answer
 * light up one after the other, and the line under them says what is being
 * read, then how little of the document it took.
 */
import { computed } from 'vue'
import { useI18n } from '@/shared/i18n'
import { stripBars } from '../sectionStrip'
import type { AskTurn } from '../types'

const props = defineProps<{ turn: AskTurn; pageCount: number }>()
/** The list of sections under the strip is open. */
const open = defineModel<boolean>('open', { default: false })
const { t } = useI18n()

const running = computed(() => props.turn.state === 'running')
/** Before the sections are known, the strip already stands: a document about to be read. */
const WAITING_BARS = 24
const bars = computed(() =>
  stripBars({
    sectionCount: props.turn.sectionCount || (running.value ? WAITING_BARS : 0),
    candidates: props.turn.candidates,
    reads: props.turn.reads,
    pageCount: props.pageCount,
  }),
)
/** The rank of each lit bar among the lit ones: they light one after the other. */
const litOrder = computed(() => {
  const order = new Map<number, number>()
  bars.value.forEach((bar, index) => {
    if (bar.state === 'read') order.set(index, order.size)
  })
  return order
})

/** While the turn runs: what it is doing. */
const progress = computed(() => {
  const { turn } = props
  if (!turn.level) return t('ask.status.searching')
  const last = turn.reads[turn.reads.length - 1]
  if (turn.answer) return t('ask.status.writing')
  if (!last) return t('ask.status.opening')
  return turn.round > 1
    ? t('ask.status.readingRound', { title: last.title, round: turn.round })
    : t('ask.status.reading', { title: last.title })
})

/** Once it has ended: how much was read, the count in bold. */
const summary = computed(() => {
  const { turn } = props
  if (running.value) return null
  const count = turn.sources?.sectionsRead ?? turn.reads.length
  const read = count === 1 ? t('ask.status.readOne') : t('ask.status.readMany', { n: count })
  if (turn.stopped) return { read, rest: ` · ${t('ask.status.stopped')}` }
  if (turn.found === false) return { read, rest: ` · ${t('ask.status.nothing')}` }
  if (!turn.sources) return { read, rest: '' }
  return {
    read,
    rest: ` ${t('ask.status.outOf', { total: turn.sources.sectionsTotal, percent: turn.sources.percent })}`,
  }
})
</script>

<style scoped>
.strip {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.strip-bars {
  display: flex;
  height: 30px;
  align-items: flex-end;
  gap: 3px;
}
.bar {
  min-width: 2px;
  flex: 1;
  border-radius: 2px;
  background: var(--border);
  transform-origin: bottom;
  transition: background-color 260ms ease;
}
.bar--candidate {
  background: var(--border-light);
}
/* Read: amber, with a small pop as it lights. */
.bar--read {
  background: var(--ask-read);
  animation: bar-pop 420ms calc(var(--i) * 70ms) var(--ease-out) backwards;
}
.strip-line {
  display: flex;
  min-height: 22px;
  align-items: center;
  gap: 8px;
}
.strip-note {
  margin: 6px 0 0;
  color: var(--warning-text, var(--text-muted));
  font-size: 12px;
  line-height: 1.45;
}
.strip-status {
  min-width: 0;
  flex: 1;
  margin: 0;
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.strip-status strong {
  color: var(--text);
  font-weight: 600;
}
/* While reading, a light runs along the words. */
.shimmer {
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
  animation: shimmer 1.6s linear infinite;
}
.strip-toggle {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  padding: 3px 6px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.strip-toggle:hover {
  background: var(--bg-hover);
  color: var(--text);
}
.strip-toggle:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.strip-chevron {
  transition: transform 180ms var(--ease-out);
}
.strip-chevron--open {
  transform: rotate(180deg);
}
@keyframes bar-pop {
  0% {
    background: var(--border-light);
    transform: scaleY(0.55);
  }
  60% {
    transform: scaleY(1.18);
  }
  100% {
    transform: scaleY(1);
  }
}
@keyframes shimmer {
  from {
    background-position: 100% 0;
  }
  to {
    background-position: -120% 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .bar,
  .strip-chevron {
    transition: none;
  }
  .bar--read {
    animation: none;
  }
  .shimmer {
    background: none;
    color: var(--text-secondary);
    animation: none;
  }
}
</style>
