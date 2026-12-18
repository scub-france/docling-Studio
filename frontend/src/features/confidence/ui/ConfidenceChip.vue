<template>
  <button
    type="button"
    class="conf-chip"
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
/** The chip fills up to the score, as a gauge behind its own text. */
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
.conf-chip {
  display: inline-flex;
  height: 34px;
  flex: none;
  align-items: center;
  gap: 10px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  /* A gauge: the tint runs up to the score, paper after it. The tint is the
   * colour of the border, in either theme, pale enough for the text to read
   * on both sides of the edge. */
  --chip-paper: var(--bg-surface);
  --chip-tint: var(--border);
  background: linear-gradient(
    to right,
    var(--chip-tint) 0 var(--fill, 0%),
    var(--chip-paper) var(--fill, 0%)
  );
  color: var(--text);
  font:
    12px/1 var(--font-mono),
    monospace;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background var(--transition),
    border-color var(--transition),
    color var(--transition);
}
.conf-chip:hover {
  border-color: var(--border-light);
}
.conf-chip:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.conf-chip b {
  font-weight: 600;
}
/* A fair score fills fainter, a poor one in the colour of errors. */
.conf-chip--fair {
  --chip-tint: color-mix(in srgb, var(--border) 55%, var(--chip-paper));
}
.conf-chip--poor {
  --chip-tint: color-mix(in srgb, var(--error) 16%, var(--chip-paper));
}
/* Open: the chip turns over, ink on paper becomes paper on ink. */
.conf-chip--open {
  --chip-paper: var(--text);
  --chip-tint: color-mix(in srgb, var(--bg-surface) 24%, var(--chip-paper));
  border-color: var(--chip-tint);
  color: var(--bg-surface);
}
.conf-chip--open.conf-chip--fair {
  --chip-tint: color-mix(in srgb, var(--bg-surface) 14%, var(--chip-paper));
}
.conf-chip--open.conf-chip--poor {
  --chip-tint: color-mix(in srgb, var(--error) 45%, var(--chip-paper));
}
/* Narrow headers keep the number and drop the word. */
@media (max-width: 1100px) {
  .conf-chip-text {
    font-size: 0;
  }
  .conf-chip-text b {
    font-size: 12px;
  }
}
</style>
