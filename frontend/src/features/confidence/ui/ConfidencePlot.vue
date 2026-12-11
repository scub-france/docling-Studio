<template>
  <div class="plot" data-e2e="confidence-plot">
    <div class="plot-zones-head" aria-hidden="true">
      <span v-for="zone in ZONES" :key="zone.key" :style="{ width: zone.width }">{{
        t(`confidence.zone.${zone.key}`)
      }}</span>
    </div>
    <div class="plot-zones" aria-hidden="true">
      <b
        v-for="zone in ZONES"
        :key="zone.key"
        :class="`plot-zone--${zone.key}`"
        :style="{ width: zone.width }"
      />
    </div>
    <div class="plot-mean" aria-hidden="true">
      <i :style="{ left: position(scores.mean) }"
        ><em>{{ t('confidence.meanShort') }}</em></i
      >
    </div>
    <template v-for="(row, index) in rows" :key="row.name">
      <span class="plot-label" :style="{ gridRow: index + 2 }">{{ row.label }}</span>
      <template v-if="row.value !== null">
        <span class="plot-axis" :style="{ gridRow: index + 2 }" aria-hidden="true">
          <i
            class="plot-dot"
            :class="{ 'plot-dot--poor': row.value < 0.5 }"
            :style="{ left: position(row.value), animationDelay: `${index * 90}ms` }"
          />
        </span>
        <span
          class="plot-value"
          :style="{ gridRow: index + 2 }"
          :data-e2e="`confidence-${row.name}`"
          >{{ format(row.value) }}</span
        >
      </template>
      <span v-else class="plot-none" :style="{ gridRow: index + 2 }">{{
        t('confidence.notMeasured')
      }}</span>
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * The criteria as dots on one axis, the grades as bands behind them: the
 * chart is its own key.
 */
import { computed } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import { CRITERIA, formatScore, type ConfidenceScores } from '../confidence'

const props = defineProps<{ scores: ConfidenceScores }>()
const { t } = useI18n()

/** The axis starts at 0.30: scores below are rare, and the room goes to where they differ. */
const AXIS_FROM = 0.3
const span = (from: number, to: number): string =>
  `${(((to - from) / (1 - AXIS_FROM)) * 100).toFixed(1)}%`
const ZONES = [
  { key: 'poor', width: span(AXIS_FROM, 0.5) },
  { key: 'fair', width: span(0.5, 0.8) },
  { key: 'good', width: span(0.8, 1) },
] as const

const format = (value: number): string => formatScore(value, appLocale.value)
function position(value: number): string {
  return span(AXIS_FROM, Math.max(AXIS_FROM, value))
}
const rows = computed(() =>
  CRITERIA.map((name) => ({
    name,
    label: t(`confidence.criterion.${name}`),
    value: props.scores[name],
  })),
)
</script>

<style scoped>
.plot {
  display: grid;
  grid-template-columns: 96px 1fr 38px;
  align-items: center;
  padding-bottom: 14px;
  font-size: 13px;
}
.plot-zones-head {
  display: flex;
  grid-row: 1;
  grid-column: 2;
  padding-bottom: 6px;
  color: var(--text-muted);
  font:
    600 11px/1 var(--font-mono),
    monospace;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.plot-zones-head span {
  overflow: hidden;
  white-space: nowrap;
}
.plot-zones {
  display: flex;
  grid-row: 2 / span 4;
  grid-column: 2;
  align-self: stretch;
  overflow: hidden;
  border-radius: 4px;
}
.plot-zones b {
  display: block;
  height: 100%;
  box-shadow: inset -1px 0 0 var(--bg-surface);
}
.plot-zone--poor {
  background: var(--error-muted);
}
.plot-zone--fair {
  background: var(--bg-elevated);
}
.plot-zone--good {
  background: var(--bg-hover);
}
.plot-mean {
  position: relative;
  z-index: 1;
  grid-row: 2 / span 4;
  grid-column: 2;
  align-self: stretch;
  pointer-events: none;
}
.plot-mean i {
  position: absolute;
  top: -4px;
  bottom: -4px;
  border-left: 1.5px solid var(--text);
  animation: plot-slide 700ms var(--ease-out) both;
}
.plot-mean em {
  position: absolute;
  bottom: -15px;
  left: -12px;
  color: var(--text);
  font:
    normal 11px/1 var(--font-mono),
    monospace;
}
.plot-label {
  display: flex;
  height: 30px;
  grid-column: 1;
  align-items: center;
  font-weight: 500;
}
.plot-axis {
  position: relative;
  z-index: 1;
  height: 30px;
  grid-column: 2;
}
.plot-axis::before {
  position: absolute;
  top: 50%;
  right: 0;
  left: 0;
  border-top: 1px solid var(--border-light);
  content: '';
  opacity: 0.6;
}
.plot-dot {
  position: absolute;
  top: 50%;
  width: 11px;
  height: 11px;
  margin: -5.5px 0 0 -5.5px;
  border-radius: 50%;
  background: var(--conf-ok);
  box-shadow: 0 0 0 2.5px var(--bg-surface);
  animation: plot-slide 700ms var(--ease-out) both;
}
.plot-dot--poor {
  background: var(--conf-poor);
}
.plot-value {
  grid-column: 3;
  font:
    500 12px/1 var(--font-mono),
    monospace;
  text-align: right;
}
.plot-none {
  position: relative;
  z-index: 1;
  display: flex;
  height: 30px;
  grid-column: 2 / 4;
  align-items: center;
  padding-left: 8px;
  color: var(--text-muted);
  font-size: 12px;
}
@keyframes plot-slide {
  from {
    left: 0;
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .plot-mean i,
  .plot-dot {
    animation: none;
  }
}
</style>
