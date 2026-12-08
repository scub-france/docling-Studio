<template>
  <section class="tracepanel" data-e2e="trace-panel">
    <div class="trace-head">
      <h2 class="ui-section-title trace-head-title">{{ t('trace.title') }}</h2>
      <span v-if="trace" class="ui-chip ui-mono trace-model-chip" data-e2e="trace-model-chip"
        ><span class="trace-model-name" :title="trace.modelId">{{ trace.modelId }}</span></span
      >
      <span v-if="running" class="ui-chip ui-chip--label ui-chip--info">
        <span class="ui-chip__dot pulse-dot" aria-hidden="true" />
        {{ t('trace.running') }}
      </span>
      <div class="spacer" />
      <span v-if="trace && !running" class="ui-mono trace-head-stats" data-e2e="trace-stats">
        {{ t('trace.stats', { n: steps.length, dur: formatDuration(trace.totalDurationMs) }) }}
      </span>
    </div>

    <TraceEmptyState
      v-if="!trace"
      badge="3"
      :title="t('trace.emptyTitle')"
      onboarding
      :doc-loaded="docLoaded"
      :step-load="t('trace.stepLoad')"
      :step-ask="t('trace.stepAsk')"
      :step-inspect="t('trace.stepInspect')"
      data-e2e="trace-empty"
    />

    <template v-else-if="steps.length > 0">
      <div class="trace-axis">
        <span class="axis-spacer" />
        <div class="axis-track">
          <span
            v-for="(tick, i) in ticks"
            :key="i"
            class="axis-tick"
            :style="{ left: timed ? `${i * 25}%` : '0' }"
            >{{ tick }}</span
          >
        </div>
        <span class="axis-spacer-right" />
      </div>

      <div class="trace-rows">
        <TraceRow
          v-for="bar in bars"
          :key="bar.step.id"
          :step="bar.step"
          :left="bar.left"
          :width="bar.width"
          :has-timing="timed"
          :active="bar.step.id === selectedStepId"
          :answered-label="t('trace.answered')"
          :explored-label="t('trace.explored')"
          @select="(id) => emit('select-step', id)"
        />
      </div>

      <div v-if="!timed" class="trace-footnote" data-e2e="trace-footnote">
        <svg class="footnote-icon" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11v5M12 8h.01" />
        </svg>
        {{ t('trace.footnote') }}
      </div>
    </template>

    <div v-else-if="running" class="trace-warming">
      <span class="pulse-dot" />
      {{ t('trace.warming') }}
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { computeAxisTicks, computeBars, formatDuration, hasTiming } from '../timeline.logic'
import type { ReasoningTrace } from '../types'
import TraceEmptyState from './TraceEmptyState.vue'
import TraceRow from './TraceRow.vue'

const props = defineProps<{
  trace: ReasoningTrace | null
  running: boolean
  selectedStepId: string | null
  docLoaded: boolean
}>()

const emit = defineEmits<{ 'select-step': [stepId: string] }>()

const { t } = useI18n()

const steps = computed(() => props.trace?.steps ?? [])
const timed = computed(() => hasTiming(steps.value))
const bars = computed(() => computeBars(steps.value))
const ticks = computed(() =>
  timed.value ? computeAxisTicks(steps.value) : [t('trace.axisStepOrder')],
)
</script>

<style scoped>
/* Built as a full-width strip on the surface colour, under a document stage. */
.tracepanel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  border-top: 1px solid var(--border);
  background: var(--bg-surface);
}

.trace-head {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  min-height: 44px;
  padding: 8px 16px;
}

.trace-head-title {
  flex: none;
}

/* A model id can be long: the chip keeps one line and shows the rest on hover. */
.trace-model-chip {
  min-width: 0;
  max-width: 280px;
}
.trace-model-name {
  overflow: hidden;
  text-overflow: ellipsis;
}

.spacer {
  flex: 1;
}

.trace-head-stats {
  flex: none;
  color: var(--text-secondary);
}

.trace-axis {
  display: grid;
  flex-shrink: 0;
  grid-template-columns: 84px minmax(220px, 1.45fr) minmax(220px, 1fr) 104px;
  gap: 12px;
  padding: 0 16px 4px;
}

.axis-track {
  position: relative;
  grid-column: 3;
  height: 14px;
}

.axis-tick {
  position: absolute;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 10px;
  transform: translateX(-50%);
}

.axis-tick:first-child {
  transform: none;
}

.axis-tick:last-child {
  transform: translateX(-100%);
}

.trace-rows {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.trace-footnote {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 6px;
  padding: 8px 16px 10px;
  border-top: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 11px;
}

.footnote-icon {
  width: 14px;
  height: 14px;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
}

.trace-warming {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px;
  color: var(--text-muted);
  font-size: 12px;
}

.trace-warming .pulse-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--info);
}

.pulse-dot {
  animation: trace-breathe 1.4s ease-in-out infinite;
}

@keyframes trace-breathe {
  50% {
    opacity: 0.35;
  }
}

@media (prefers-reduced-motion: reduce) {
  .pulse-dot {
    animation: none;
  }
}
</style>
