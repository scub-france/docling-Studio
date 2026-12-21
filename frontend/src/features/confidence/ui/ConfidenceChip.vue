<template>
  <button
    type="button"
    class="ui-btn conf-chip"
    :class="[`conf-chip--${tone}`, { 'conf-chip--open': open }]"
    :style="{ '--fill': `${fill}%` }"
    :aria-expanded="open"
    :aria-label="label"
    :title="label"
    data-e2e="confidence-chip"
    @click="emit('toggle')"
  >
    <span class="conf-chip-text"
      >{{ t('confidence.chip') }} <b data-e2e="confidence-chip-score">{{ value }}</b></span
    >
  </button>
</template>

<script setup lang="ts">
/** The one way into the confidence panel: the document's score, in the header. */
import { computed } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import { formatScore, toneOf, type DocumentConfidence } from '../confidence'

const props = defineProps<{ confidence: DocumentConfidence; open: boolean }>()
const emit = defineEmits<{ toggle: [] }>()
const { t } = useI18n()

const value = computed(() => formatScore(props.confidence.mean, appLocale.value))
/** The bar along the bottom of the button runs up to the score. */
const fill = computed(() => Math.round(Math.min(1, Math.max(0, props.confidence.mean)) * 1000) / 10)
const tone = computed(() => toneOf(props.confidence.grade))
const label = computed(() =>
  t('confidence.chipHint', {
    score: value.value,
    grade: t(`confidence.grade.${props.confidence.grade}`),
  }),
)
</script>

<style scoped>
/* A button like the others; only a thin bar along its bottom edge runs up to
 * the score, in the colour of its grade. */
.conf-chip {
  position: relative;
  overflow: hidden;
  --chip-bar: var(--success);
}
.conf-chip::after {
  content: '';
  position: absolute;
  bottom: 0;
  left: 0;
  width: var(--fill, 0%);
  height: 3px;
  background: var(--chip-bar);
  transition: width var(--transition);
}
.conf-chip b {
  font-family: var(--font-mono);
  font-weight: 600;
}
.conf-chip--fair {
  --chip-bar: var(--warning);
}
.conf-chip--poor {
  --chip-bar: var(--error);
}
/* Open, as Ask when its panel is shown. */
.conf-chip--open {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}
/* Narrow headers keep the number and drop the word. */
@media (max-width: 1100px) {
  .conf-chip-text {
    font-size: 0;
  }
  .conf-chip-text b {
    font-size: 13px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .conf-chip::after {
    transition: none;
  }
}
</style>
