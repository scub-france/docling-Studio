<template>
  <button
    type="button"
    class="conf-chip conf-vars"
    :class="{ 'conf-chip--open': open }"
    :aria-expanded="open"
    :aria-label="label"
    :title="label"
    data-e2e="confidence-chip"
    @click="emit('toggle')"
  >
    <ConfidenceStrip :pages="confidence.pages" variant="mini" />
    <span class="conf-chip-text"
      >{{ t('confidence.chip') }} <b data-e2e="confidence-chip-score">{{ value }}</b></span
    >
  </button>
</template>

<script setup lang="ts">
/** The one way into the confidence panel: the document's score and its pages, in the header. */
import { computed } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import { formatScore, type DocumentConfidence } from '../confidence'
import ConfidenceStrip from './ConfidenceStrip.vue'
import '../confidence.css'

const props = defineProps<{ confidence: DocumentConfidence; open: boolean }>()
const emit = defineEmits<{ toggle: [] }>()
const { t } = useI18n()

const value = computed(() => formatScore(props.confidence.mean, appLocale.value))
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
  background: var(--bg-surface);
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
/* On a narrower window the title of the page comes first: the chip keeps its
 * score, the pages are in the panel. */
@media (max-width: 1599px) {
  .conf-chip :deep([data-e2e='confidence-strip-mini']) {
    display: none;
  }
}
/* Open: the chip turns over, ink on paper becomes paper on ink. */
.conf-chip--open {
  --conf-ok: var(--bg-surface);
  --conf-hatch: repeating-linear-gradient(
    135deg,
    var(--bg-surface) 0 1.5px,
    var(--text-muted) 1.5px 3px
  );
  border-color: var(--text);
  background: var(--text);
  color: var(--bg-surface);
}
/* Narrow headers keep the bars and the number, and drop the word. */
@media (max-width: 1100px) {
  .conf-chip-text {
    font-size: 0;
  }
  .conf-chip-text b {
    font-size: 12px;
  }
}
</style>
