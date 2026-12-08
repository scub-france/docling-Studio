<template>
  <div
    class="turn"
    :class="{ selected }"
    data-e2e="ask-turn-card"
    role="button"
    tabindex="0"
    @click="emit('select', turn.id)"
    @keydown.enter.prevent="emit('select', turn.id)"
  >
    <div class="turn-q">{{ turn.question }}</div>
    <div v-if="turn.status === 'running'" class="turn-a turn-a-running">
      {{ readingPlaceholder }}
    </div>
    <div v-else-if="answer" class="turn-a" :class="{ clamp: !selected }">{{ answer }}</div>
    <div class="turn-meta">
      <span class="turn-dot" :class="turn.status" />
      <span class="turn-time">{{ turn.time }}</span>
      <span v-if="stats" class="turn-stats">{{ stats }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { formatDuration } from '../timeline.logic'
import type { ConversationTurn } from '../types'

const props = defineProps<{
  turn: ConversationTurn
  selected: boolean
}>()

const emit = defineEmits<{ select: [turnId: string] }>()

const { t } = useI18n()

const readingPlaceholder = computed(() => t('ask.readingPlaceholder'))
const answer = computed(() => props.turn.trace?.answer ?? props.turn.errorMessage ?? '')
const stats = computed(() => {
  const trace = props.turn.trace
  if (!trace || props.turn.status === 'running') return ''
  return t('ask.turnStats', {
    n: trace.steps.length,
    dur: formatDuration(trace.totalDurationMs),
    model: trace.modelId,
  })
})
</script>

<style scoped>
/* A quiet card: hairline and surface at rest, amber once selected (the
   selection colour of the app), so the chosen turn reads like a chosen block. */
.turn {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  cursor: pointer;
  transition:
    border-color var(--transition),
    background-color var(--transition),
    box-shadow var(--transition);
}

.turn:hover {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}

.turn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.turn.selected {
  border-color: var(--chunk-highlight);
  background: var(--highlight-muted);
  box-shadow: 0 0 0 3px var(--highlight-ring);
}

.turn.selected:focus-visible {
  box-shadow: var(--focus-ring);
}

.turn-q {
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.45;
}

.turn-a {
  margin-top: 6px;
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.55;
  white-space: pre-wrap;
}

.turn-a.clamp {
  display: -webkit-box;
  -webkit-line-clamp: 4;
  line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.turn-a-running {
  color: var(--text-muted);
  font-style: italic;
}

.turn-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  margin-top: 10px;
}

.turn-dot {
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: 50%;
}

.turn-dot.converged {
  background: var(--success);
}

.turn-dot.error {
  background: var(--error);
}

.turn-dot.running {
  background: var(--info);
  animation: turn-breathe 1.4s ease-in-out infinite;
}

.turn-time,
.turn-stats {
  font-family: var(--font-mono);
  font-size: 10.5px;
}

.turn-time {
  flex: none;
  color: var(--text-muted);
}

.turn-stats {
  overflow: hidden;
  color: var(--text-secondary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

@keyframes turn-breathe {
  50% {
    opacity: 0.35;
  }
}

@media (prefers-reduced-motion: reduce) {
  .turn {
    transition: none;
  }
  .turn-dot.running {
    animation: none;
  }
}
</style>
