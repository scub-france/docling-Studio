<template>
  <span class="status">
    <span
      class="ui-chip ui-chip--label"
      :class="TONE[state]"
      :data-e2e="hook"
      :data-status="state"
      :title="analysis?.errorMessage ?? undefined"
    >
      <span
        v-if="state !== 'NONE'"
        class="ui-chip__dot"
        :class="{ 'dot-active': running }"
        aria-hidden="true"
      />
      {{ label }}
    </span>
  </span>
</template>

<script setup lang="ts">
/** The state of one analysis: a chip, with its share of pages done in the
 * label while a batched run reports one. Given a bare status instead (a
 * document's, from getDocumentStatus), it says that status: "Analysed" or
 * "Not analysed". */
import { computed } from 'vue'

import { computeAnalysisProgress } from '@/features/analysis'
import { useI18n } from '@/shared/i18n'
import type { AnalysisStatus, AnalysisSummary } from '@/shared/types'
import { isRunning } from '../store'

const props = withDefaults(
  defineProps<{
    analysis?: AnalysisSummary | null
    status?: AnalysisStatus | 'NONE'
    hook?: string
  }>(),
  { analysis: null, status: 'NONE', hook: 'analysis-status' },
)

// One tone per state: queued waits (warning), running works (info).
const TONE: Readonly<Record<AnalysisStatus | 'NONE', string>> = {
  NONE: '',
  PENDING: 'ui-chip--warning',
  RUNNING: 'ui-chip--info',
  COMPLETED: 'ui-chip--success',
  FAILED: 'ui-chip--error',
}

const { t } = useI18n()
const state = computed(() => props.analysis?.status ?? props.status)
const running = computed(() => props.analysis !== null && isRunning(props.analysis))
const percent = computed(() => {
  if (props.analysis?.status !== 'RUNNING') return null
  const progress = computeAnalysisProgress(props.analysis, Date.now())
  return progress.kind === 'pages' ? progress.percent : null
})
const label = computed(() => {
  const name = t(`library.status.${state.value}`)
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
