<template>
  <span class="status">
    <span
      class="ui-chip ui-chip--label"
      :class="TONE[analysis.status]"
      :data-e2e="hook"
      :data-status="analysis.status"
      :title="analysis.errorMessage ?? undefined"
    >
      <span class="ui-chip__dot" :class="{ 'dot-active': running }" aria-hidden="true" />
      {{ label }}
    </span>
    <span
      v-if="percent !== null"
      class="ui-progress status-progress"
      role="progressbar"
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-valuenow="percent"
      :style="{ '--value': percent }"
    />
  </span>
</template>

<script setup lang="ts">
/** The state of one analysis: a chip, and its share of pages done while a
 * batched run reports one. */
import { computed } from 'vue'

import { computeAnalysisProgress } from '@/features/analysis'
import { useI18n } from '@/shared/i18n'
import type { AnalysisStatus, AnalysisSummary } from '@/shared/types'
import { isRunning } from '../store'

const props = withDefaults(defineProps<{ analysis: AnalysisSummary; hook?: string }>(), {
  hook: 'analysis-status',
})

// One tone per state: queued waits (warning), running works (info).
const TONE: Readonly<Record<AnalysisStatus, string>> = {
  PENDING: 'ui-chip--warning',
  RUNNING: 'ui-chip--info',
  COMPLETED: 'ui-chip--success',
  FAILED: 'ui-chip--error',
}

const { t } = useI18n()
const running = computed(() => isRunning(props.analysis))
const percent = computed(() => {
  if (props.analysis.status !== 'RUNNING') return null
  const progress = computeAnalysisProgress(props.analysis, Date.now())
  return progress.kind === 'pages' ? progress.percent : null
})
const label = computed(() => {
  const name = t(`library.status.${props.analysis.status}`)
  return percent.value === null
    ? name
    : `${name} · ${t('analyses.statusPercent', { percent: percent.value })}`
})
</script>

<style scoped>
.status {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.status-progress {
  width: 48px;
}

.dot-active {
  animation: status-pulse 1.4s ease-in-out infinite;
}

@keyframes status-pulse {
  50% {
    opacity: 0.35;
  }
}

@media (prefers-reduced-motion: reduce) {
  .dot-active {
    animation: none;
  }
}
</style>
