<template>
  <span
    class="twin-score"
    :class="[`twin-score--${score.tone}`, { 'twin-score--open': open }]"
    :title="t('confidence.blockHint', { score: score.label })"
    data-e2e="confidence-row-score"
    :data-tone="score.tone"
  >
    <span class="twin-score-dot" aria-hidden="true" />
    <span v-if="open" class="twin-score-label">{{ t('confidence.scoreLabel') }}</span>
    <span class="twin-score-value">{{ score.label }}</span>
  </span>
</template>

<script setup lang="ts">
/**
 * Docling's layout score of a row's block in Side by side, with the colour
 * code of the page: grey when Docling was sure, amber when less sure, red when
 * low. On the selected row it opens up and says what the number is.
 */
import { useI18n } from '../../../shared/i18n'
import type { SceneBlockScore } from './types'

defineProps<{ score: SceneBlockScore; open: boolean }>()

const { t } = useI18n()
</script>

<style scoped>
.twin-score {
  display: inline-flex;
  flex: none;
  align-items: center;
  align-self: flex-start;
  gap: 5px;
  margin: 1px 0 0 auto;
  padding: 2px 7px;
  border: 1.5px solid transparent;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-muted) 12%, transparent);
  color: var(--text-secondary);
  font:
    600 12px/1.3 var(--font-mono),
    monospace;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  transition:
    background-color 120ms ease,
    border-color 120ms ease;
}
.twin-score-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--text-muted);
}
.twin-score-label {
  font:
    500 12px/1.3 var(--font-sans),
    sans-serif;
}
.twin-score--unsure {
  border: 1.5px dashed var(--warning);
  background: var(--warning-muted);
  color: var(--text);
}
.twin-score--unsure .twin-score-dot {
  background: var(--warning);
}
.twin-score--low {
  border: 1.5px dashed var(--error);
  background: var(--error-muted);
  color: var(--error);
}
.twin-score--low .twin-score-dot {
  background: var(--error);
}
/* On the selected row: larger, with its name, and a full outline. */
.twin-score--open {
  padding: 3px 10px;
  border-style: solid;
  border-color: var(--border);
  background: var(--bg-canvas);
  color: var(--text);
  font-size: 13px;
}
.twin-score--open.twin-score--unsure {
  border-color: var(--warning);
  background: var(--warning-muted);
}
.twin-score--open.twin-score--low {
  border-color: var(--error);
  background: var(--error-muted);
  color: var(--error);
}
</style>
