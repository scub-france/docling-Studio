<template>
  <div
    class="info-bar ui-glass"
    role="group"
    :aria-label="t('analysisViewer.selectedBlock')"
    data-e2e="analysis-info-bar"
  >
    <span class="bar-title">
      <span
        class="type-dot"
        :style="{ background: overviewTint(element.type) }"
        aria-hidden="true"
      />
      {{ typeLabel(element) }}
    </span>
    <template v-if="facts">
      <span class="ui-glass__sep" aria-hidden="true" />
      <span class="bar-facts" data-e2e="analysis-info-facts">{{ facts }}</span>
    </template>
    <template v-if="canViewTable">
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-info-view-table"
        @click="emit('view-table')"
      >
        <svg v-bind="icon" aria-hidden="true">
          <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" />
        </svg>
        <span>{{ t('analysisEditor.viewTable') }}</span>
      </button>
    </template>
    <template v-if="canEdit">
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn"
        data-e2e="analysis-info-edit"
        @click="emit('edit')"
      >
        <svg v-bind="icon" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z" /></svg>
        <span>{{ t('analysisViewer.edit') }}</span>
      </button>
    </template>
    <button
      type="button"
      class="ui-glass__btn ui-glass__btn--icon"
      :class="{ 'bar-on': panelOpen }"
      data-e2e="analysis-info-details"
      :aria-label="t('analysisEditor.details')"
      :title="t('analysisEditor.details')"
      :aria-expanded="panelOpen"
      @click="emit('details')"
    >
      <svg v-bind="icon" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5" />
        <path d="M12 8h.01" />
      </svg>
    </button>
    <button
      type="button"
      class="ui-glass__btn ui-glass__btn--icon"
      data-e2e="analysis-info-close"
      :aria-label="t('analysisViewer.close')"
      :title="t('analysisViewer.close')"
      @click="emit('clear')"
    >
      <svg v-bind="icon" aria-hidden="true">
        <path d="M6 6l12 12" />
        <path d="M18 6L6 18" />
      </svg>
    </button>
  </div>
</template>

<script setup lang="ts">
/**
 * The info bar of the selected block in the read view, dark glass over the
 * page: what the block is, where it sits in the reading order, its page and
 * its size in points, then what can be done with it: View table for a table,
 * Edit (opens the editor on this block, its text ready to type) for a block
 * the editor can change, and Close. The read view itself changes nothing.
 */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { useElementLabels } from '../scene/elementLabels'
import { overviewTint } from '../scene/sceneModel'
import type { SceneBarProps, SceneElement } from '../scene/types'

const props = defineProps<{
  element: SceneElement
  rank: SceneBarProps['rank']
  pageNumber: SceneBarProps['pageNumber']
  size: SceneBarProps['size']
  /** The editor is available and can change this block. */
  canEdit: boolean
  /** The block is a table with content: it can open at full size. */
  canViewTable: boolean
  /** The block panel is open beside the scene. */
  panelOpen: boolean
}>()

const emit = defineEmits<{ edit: []; 'view-table': []; details: []; clear: [] }>()

const { t } = useI18n()
const { typeLabel } = useElementLabels()

const icon = {
  width: 15,
  height: 15,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  'stroke-width': 2,
  'stroke-linecap': 'round',
  'stroke-linejoin': 'round',
} as const

/** "n° 4 · p. 2 · 312 × 48 pt": only the facts the block has (no box, no rank). */
const facts = computed(() =>
  [
    props.rank !== undefined ? t('analysisViewer.rank', { n: props.rank }) : null,
    props.pageNumber !== null ? t('analysisViewer.page', { n: props.pageNumber }) : null,
    props.size ? t('analysisViewer.size', { w: props.size.width, h: props.size.height }) : null,
  ]
    .filter(Boolean)
    .join(' · '),
)
</script>

<style scoped>
.info-bar {
  display: inline-flex;
  height: 42px;
  box-sizing: border-box;
  align-items: center;
  gap: 2px;
  padding: 0 6px;
  border-radius: var(--radius-lg);
  font-family: var(--font-sans);
  white-space: nowrap;
  animation: bar-in 160ms var(--ease-out);
}
@keyframes bar-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
}
.bar-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 0 8px;
  font-size: 13px;
  font-weight: 600;
}
.bar-on {
  background: var(--glass-hover);
  color: var(--glass-text);
}
.type-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
}
.bar-facts {
  padding: 0 8px;
  color: var(--glass-muted);
  font:
    11px var(--font-mono),
    monospace;
}
@media (prefers-reduced-motion: reduce) {
  .info-bar {
    animation: none;
  }
}
</style>
