<template>
  <div
    class="trace-row"
    :class="{ active, explored }"
    data-e2e="trace-row"
    role="button"
    tabindex="0"
    @click="emit('select', step.id)"
    @keydown.enter.prevent="emit('select', step.id)"
    @keydown.space.prevent="emit('select', step.id)"
  >
    <span class="cell-badge">
      <!-- The kind colour sits in the dot and the bar; the word stays in a
           neutral ink so it passes contrast in both themes. -->
      <span class="ui-chip ui-chip--label kind-badge">
        <span class="ui-chip__dot" :style="{ background: colors.fg }" aria-hidden="true" />
        {{ step.kind }}
      </span>
    </span>
    <span class="cell-title">
      <span class="title-text" :title="step.title">{{ step.title }}</span>
      <span class="chips">
        <span
          v-if="step.kind === 'read' && answered"
          class="ui-chip ui-chip--label ui-chip--success"
          >{{ answeredLabel }}</span
        >
        <span v-else-if="step.kind === 'read'" class="ui-chip ui-chip--label">{{
          exploredLabel
        }}</span>
        <span v-if="step.citations.length > 0" class="ui-chip ui-mono chip-ref">{{
          step.citations[0]
        }}</span>
      </span>
    </span>
    <span class="cell-track">
      <span
        class="bar"
        :style="{ left: `${left}%`, width: `max(${width}%, 3px)`, background: colors.fg }"
      />
    </span>
    <span class="cell-meta">{{ meta }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { getKindColor } from '../kindColors'
import { formatDuration } from '../timeline.logic'
import type { ReasoningStep } from '../types'

const props = defineProps<{
  step: ReasoningStep
  left: number
  width: number
  hasTiming: boolean
  active: boolean
  answeredLabel: string
  exploredLabel: string
}>()

const emit = defineEmits<{ select: [stepId: string] }>()

const colors = computed(() => getKindColor(props.step.kind))
const answered = computed(() => props.step.payload?.canAnswer === true)
const explored = computed(() => props.step.kind === 'read' && !answered.value)

const meta = computed(() => {
  const parts: string[] = []
  if (props.hasTiming) parts.push(formatDuration(props.step.durationMs))
  if (props.step.tokenCount > 0) parts.push(`${props.step.tokenCount} tok`)
  return parts.join(' · ')
})
</script>

<style scoped>
.trace-row {
  display: grid;
  grid-template-columns: 84px minmax(220px, 1.45fr) minmax(220px, 1fr) 104px;
  gap: 12px;
  align-items: center;
  min-height: 36px;
  padding: 0 16px;
  border-top: 1px solid var(--border);
  cursor: pointer;
  transition: background-color var(--transition);
}

.trace-row:hover {
  background: var(--bg-elevated);
}

.trace-row:focus-visible {
  outline: none;
  box-shadow: inset var(--focus-ring);
}

/* Selected: the app's amber, with a marker on the leading edge of the row. */
.trace-row.active {
  background: var(--highlight-muted);
  box-shadow: inset 2px 0 0 var(--chunk-highlight);
}

.trace-row.active:focus-visible {
  box-shadow:
    inset 2px 0 0 var(--chunk-highlight),
    inset var(--focus-ring);
}

/* A read that did not answer steps back, without dropping text below 4.5:1. */
.trace-row.explored .title-text {
  color: var(--text-secondary);
}

.trace-row.explored .bar {
  opacity: 0.5;
}

.trace-row.explored:hover .title-text,
.trace-row.explored.active .title-text {
  color: var(--text);
}

.trace-row.explored:hover .bar,
.trace-row.explored.active .bar {
  opacity: 1;
}

.cell-badge {
  display: flex;
}

.cell-title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.title-text {
  overflow: hidden;
  color: var(--text);
  font-size: 12.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chips {
  display: flex;
  flex-shrink: 0;
  gap: 5px;
}

/* A citation is a machine-written anchor: framed, not filled. */
.chip-ref {
  height: 18px;
  border: 1px solid var(--border);
  background: transparent;
  font-size: 10px;
}

.cell-track {
  position: relative;
  height: 6px;
  border-radius: var(--radius-pill);
  background: linear-gradient(
    to right,
    var(--border) 1px,
    transparent 1px 25%,
    var(--border) 25% calc(25% + 1px),
    transparent calc(25% + 1px) 50%,
    var(--border) 50% calc(50% + 1px),
    transparent calc(50% + 1px) 75%,
    var(--border) 75% calc(75% + 1px),
    transparent calc(75% + 1px)
  );
}

.bar {
  position: absolute;
  top: 0;
  min-width: 3px;
  height: 6px;
  border-radius: var(--radius-pill);
  transition: opacity var(--transition);
}

.cell-meta {
  overflow: hidden;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (prefers-reduced-motion: reduce) {
  .trace-row,
  .bar {
    transition: none;
  }
}
</style>
