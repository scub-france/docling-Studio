<template>
  <span
    v-if="variant === 'mini'"
    class="strip strip--mini"
    :class="gapClass"
    aria-hidden="true"
    data-e2e="confidence-strip-mini"
  >
    <i
      v-for="(bar, index) in bars"
      :key="bar.pageNumber"
      :class="`strip-bar--${bar.tone}`"
      :style="{ height: `${bar.percent}%`, animationDelay: delay(index) }"
    />
  </span>
  <div v-else class="sky" :class="{ 'sky--thresholds': thresholds }" data-e2e="confidence-strip">
    <template v-if="thresholds">
      <span class="sky-line" style="bottom: 80%"
        ><em>{{ format(0.8) }}</em></span
      >
      <span class="sky-line" style="bottom: 50%"
        ><em>{{ format(0.5) }}</em></span
      >
    </template>
    <div class="strip strip--sky" :class="gapClass">
      <button
        v-for="(bar, index) in bars"
        :key="bar.pageNumber"
        type="button"
        class="sky-bar"
        :class="{ 'sky-bar--current': bar.pageNumber === current }"
        :aria-label="bar.label"
        :aria-current="bar.pageNumber === current ? 'page' : undefined"
        :title="bar.label"
        :data-page="bar.pageNumber"
        @click="emit('pick', bar.pageNumber)"
      >
        <i
          :class="`strip-bar--${bar.tone}`"
          :style="{ height: `${bar.percent}%`, animationDelay: delay(index) }"
        />
      </button>
    </div>
    <div class="sky-ends" aria-hidden="true">
      <span>{{ t('confidence.pageShort', { n: first }) }}</span>
      <span v-if="current !== null && current !== first && current !== last">{{
        t('confidence.pageShort', { n: current })
      }}</span>
      <span>{{ t('confidence.pageShort', { n: last }) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
/** One bar per page, as tall as its score: the document at a glance. */
import { computed } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import { formatScore, toneOf, type PageConfidence } from '../confidence'

const props = withDefaults(
  defineProps<{
    pages: readonly PageConfidence[]
    /** `mini`: a few pixels in the header chip. `sky`: the full chart, one button per page. */
    variant?: 'mini' | 'sky'
    /** The page in view, ringed in the chart. */
    current?: number | null
    /** Draw the lines of the two grade thresholds behind the bars. */
    thresholds?: boolean
  }>(),
  { variant: 'sky', current: null, thresholds: false },
)
const emit = defineEmits<{ pick: [pageNumber: number] }>()
const { t } = useI18n()

const format = (value: number): string => formatScore(value, appLocale.value)
const bars = computed(() =>
  props.pages.map((page) => ({
    pageNumber: page.pageNumber,
    tone: toneOf(page.grade),
    // A bar never vanishes: the lowest score still shows a stub.
    percent: Math.max(6, Math.round(page.mean * 100)),
    label: t('confidence.pageBar', {
      n: page.pageNumber,
      score: format(page.mean),
      grade: t(`confidence.grade.${page.grade}`),
    }),
  })),
)
const first = computed(() => props.pages[0]?.pageNumber ?? 1)
const last = computed(() => props.pages[props.pages.length - 1]?.pageNumber ?? 1)
/** Long documents: the bars close ranks so they all fit. */
const gapClass = computed(() => {
  const count = props.pages.length
  return count > 120 ? 'strip--flush' : count > 40 ? 'strip--tight' : ''
})
/** The bars rise one after the other, the whole wave in under half a second. */
function delay(index: number): string {
  const step = Math.min(18, 420 / Math.max(1, props.pages.length))
  return `${Math.round(index * step)}ms`
}
</script>

<style scoped>
.strip {
  display: flex;
  align-items: flex-end;
  gap: 2px;
}
.strip--tight {
  gap: 1px;
}
.strip--flush {
  gap: 0;
}
.strip i {
  display: block;
  min-width: 1px;
  flex: 1;
  border-radius: 1px;
  background: var(--conf-ok);
  transform-origin: bottom;
  animation: strip-grow 520ms var(--ease-out) both;
}
.strip i.strip-bar--fair {
  background: var(--conf-hatch);
}
.strip i.strip-bar--poor {
  background: var(--conf-poor);
}
.strip--mini {
  width: 96px;
  height: 18px;
}

.sky {
  position: relative;
}
.strip--sky {
  position: relative;
  z-index: 1;
  height: 56px;
  gap: 3px;
}
.strip--sky.strip--tight {
  gap: 1px;
}
.strip--sky.strip--flush {
  gap: 0;
}
.sky--thresholds .strip--sky {
  height: 104px;
  margin-right: 30px;
}
.sky-bar {
  display: flex;
  min-width: 1px;
  height: 100%;
  flex: 1;
  align-items: flex-end;
  padding: 0;
  border: 0;
  border-radius: 2px 2px 0 0;
  background: transparent;
  cursor: pointer;
}
.sky-bar i {
  width: 100%;
  border-radius: 2px 2px 0 0;
}
.sky-bar:hover i,
.sky-bar:focus-visible i {
  box-shadow: 0 0 0 2px var(--accent);
}
.sky-bar:focus-visible {
  outline: none;
}
.sky-bar--current i {
  box-shadow:
    0 0 0 2px var(--bg-surface),
    0 0 0 4px var(--text);
}
.sky-line {
  position: absolute;
  right: 0;
  left: 0;
  border-top: 1px dashed var(--border-light);
  pointer-events: none;
}
.sky-line em {
  position: absolute;
  top: -7px;
  right: 0;
  padding-left: 5px;
  background: var(--bg-surface);
  color: var(--text-muted);
  font:
    normal 11px/1.3 var(--font-mono),
    monospace;
}
.sky-ends {
  display: flex;
  justify-content: space-between;
  margin-top: 5px;
  color: var(--text-muted);
  font:
    11px/1.3 var(--font-mono),
    monospace;
}
.sky--thresholds .sky-ends {
  margin-right: 30px;
}
@keyframes strip-grow {
  from {
    transform: scaleY(0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .strip i {
    animation: none;
  }
}
</style>
