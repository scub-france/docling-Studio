<template>
  <aside
    class="legend ui-glass"
    role="note"
    :aria-label="t('analysisEditor.legend.title')"
    data-e2e="analysis-reading-legend"
  >
    <header class="legend-head">
      <h2>{{ t('analysisEditor.legend.title') }}</h2>
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--icon"
        data-e2e="analysis-reading-legend-close"
        :aria-label="t('analysisEditor.legend.close')"
        @click="emit('close')"
      >
        <svg
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>
    <ul class="legend-kinds">
      <li>
        <span class="mark mark--head" aria-hidden="true">1</span
        >{{ t('analysisEditor.legend.heading') }}
      </li>
      <li><span class="mark" aria-hidden="true">2</span>{{ t('analysisEditor.legend.text') }}</li>
      <li>
        <span class="mark mark--table" aria-hidden="true">3</span
        >{{ t('analysisEditor.legend.table') }}
      </li>
    </ul>
    <dl class="legend-lines">
      <dt><span class="mark mark--dot" aria-hidden="true" /></dt>
      <dd>{{ t('analysisEditor.legend.dot') }}</dd>
      <dt>
        <svg width="34" height="12" aria-hidden="true"><path class="line" d="M2 6H32" /></svg>
      </dt>
      <dd>{{ t('analysisEditor.legend.forward') }}</dd>
      <dt>
        <svg width="34" height="12" aria-hidden="true">
          <path class="line line--jump" d="M2 6H32" />
        </svg>
      </dt>
      <dd>{{ t('analysisEditor.legend.jump') }}</dd>
      <dt>
        <svg width="34" height="12" aria-hidden="true">
          <path class="line line--back" d="M10 6H32" />
          <path class="arrow" d="M2 6l8 -4.5v9z" />
        </svg>
      </dt>
      <dd>
        {{ t('analysisEditor.legend.back') }}
        <span class="legend-fix">{{ t('analysisEditor.legend.backFix') }}</span>
      </dd>
    </dl>
  </aside>
</template>

<script setup lang="ts">
/**
 * The key to the reading line, opened on demand from the dock: what the
 * shapes of the stations say, and above all what a red step means, drawn with
 * the marks themselves. It floats above the dock, never over a block the
 * reader chose, and closes with its cross or the dock button.
 */
import { useI18n } from '../../../shared/i18n'

const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
</script>

<style scoped>
/* The marks are those of the page: the same amber, red and dark ink in both
 * themes (see ReadingLine.vue). */
.legend {
  width: min(380px, calc(100% - 24px));
  box-sizing: border-box;
  padding: 10px 14px 14px;
  border-radius: var(--radius-lg);
  color: var(--glass-text);
  font-size: 12.5px;
  line-height: 1.45;
  animation: legend-in 160ms var(--ease-out);
}
@keyframes legend-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
.legend-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}
.legend-head h2 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
}
.legend-kinds {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin: 0 0 10px;
  padding: 0;
  list-style: none;
}
.legend-kinds li {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}
.mark {
  display: inline-flex;
  width: 18px;
  height: 18px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  border: 1.5px solid var(--chunk-highlight);
  border-radius: 50%;
  background: #ffffff;
  color: #92400e;
  font:
    600 9px/1 var(--font-mono),
    monospace;
}
.mark--head {
  border-color: #ffffff;
  background: #18181b;
  color: #ffffff;
}
.mark--table {
  border-radius: 6px;
}
.mark--dot {
  width: 9px;
  height: 9px;
}
.legend-lines {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  gap: 8px 12px;
  align-items: start;
  margin: 0;
}
.legend-lines dt {
  display: flex;
  height: 18px;
  align-items: center;
  justify-content: center;
}
.legend-lines dd {
  margin: 0;
  color: var(--glass-text);
}
.legend-fix {
  display: block;
  color: var(--glass-muted);
}
.line {
  fill: none;
  stroke: var(--chunk-highlight);
  stroke-width: 2.5;
  stroke-linecap: round;
}
.line--jump {
  stroke-width: 1.5;
  stroke-dasharray: 0.1 5;
}
.line--back {
  stroke: #ef4444;
  stroke-dasharray: 0.1 7;
}
.arrow {
  fill: #ef4444;
}
@media (prefers-reduced-motion: reduce) {
  .legend {
    animation: none;
  }
}
</style>
