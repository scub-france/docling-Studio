<template>
  <span class="status">
    <span
      class="ui-chip ui-chip--label"
      :class="[TONE[state], { 'chip--dot': dotOnly }]"
      :data-e2e="hook"
      :data-status="state"
      :role="dotOnly ? 'img' : undefined"
      :aria-label="dotOnly ? label : undefined"
      :title="analysis?.errorMessage ?? (dotOnly ? label : undefined)"
    >
      <span
        v-if="state !== 'NONE'"
        class="ui-chip__dot"
        :class="{ 'dot-active': running }"
        aria-hidden="true"
      />
      <template v-if="!dotOnly">{{ label }}</template>
    </span>
  </span>
</template>

<script setup lang="ts">
/** The state of one analysis: a chip, with its share of pages done in the
 * label while a batched run reports one. Given a bare status instead (a
 * document's, from getDocumentStatus), it says that status: "Analysed" or
 * "Not analysed". With dotOnly, the chip is its dot alone. */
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
    /** Only the dot: the label becomes the tooltip and the accessible name. */
    dotOnly?: boolean
    /** The words of the label, in place of the status. */
    labelKey?: string
  }>(),
  {
    analysis: null,
    status: 'NONE',
    hook: 'analysis-status',
    dotOnly: false,
    labelKey: undefined,
  },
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
  const name = t(props.labelKey ?? `library.status.${state.value}`)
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

.chip--dot {
  width: 20px;
  justify-content: center;
  padding: 0;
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
