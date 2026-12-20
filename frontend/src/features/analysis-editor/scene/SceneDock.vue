<template>
  <div class="dock ui-glass" role="toolbar" :aria-label="t('analysisEditor.viewControls')">
    <template v-if="hasStructure">
      <button
        type="button"
        class="ui-glass__btn dock-structure"
        :class="{ 'dock-icon--on': structureOpen }"
        data-e2e="analysis-structure-toggle"
        :aria-pressed="structureOpen"
        :aria-label="t('analysisEditor.structure.show')"
        :title="t('analysisEditor.structure.show')"
        @click="structureOpen = !structureOpen"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 6h10M8 12h12M8 18h8M4 12h.01M4 18h.01" />
        </svg>
        <span class="dock-label">{{ t('analysisEditor.structure') }}</span>
      </button>
      <span class="ui-glass__sep" aria-hidden="true" />
    </template>
    <div ref="viewGroup" class="dock-views" role="group" :aria-label="t('analysisEditor.viewMode')">
      <span
        class="dock-indicator"
        :class="{ 'dock-indicator--ready': indicator.width > 0 }"
        :style="{ left: `${indicator.left}px`, width: `${indicator.width}px` }"
        aria-hidden="true"
      />
      <button
        v-for="option in VIEWS"
        :key="option.id"
        type="button"
        class="dock-view"
        :class="{ 'dock-view--solid': view === option.id && !indicator.width }"
        :data-view="option.id"
        :aria-pressed="view === option.id"
        :aria-label="t(option.label)"
        :title="t(option.label)"
        :data-e2e="`analysis-view-${option.id}`"
        @click="view = option.id"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <path :d="option.icon" />
        </svg>
        <span class="dock-label">{{ t(option.label) }}</span>
      </button>
    </div>
    <template v-if="view !== 'overview' && pageCount > 0">
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--icon dock-icon"
        data-e2e="page-prev"
        :disabled="pageIndex <= 0"
        :aria-label="t('workspace.pagePrev')"
        @click="emit('step', -1)"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M15 6l-6 6 6 6" />
        </svg>
      </button>
      <span class="dock-value dock-value--page" data-e2e="analysis-editor-page-number">{{
        t('analysisEditor.pageCount', { n: pageIndex + 1, total: pageCount })
      }}</span>
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--icon dock-icon"
        data-e2e="page-next"
        :disabled="pageIndex >= pageCount - 1"
        :aria-label="t('workspace.pageNext')"
        @click="emit('step', 1)"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M9 6l6 6-6 6" />
        </svg>
      </button>
      <!-- The verified mark of the page in view (#459). -->
      <button
        v-if="reviewMark"
        type="button"
        class="ui-glass__btn dock-review"
        :class="`dock-review--${reviewMark}`"
        data-e2e="analysis-page-review-toggle"
        :data-review="reviewMark"
        :aria-pressed="reviewMark === 'verified'"
        :aria-label="t(`pageReview.hint.${reviewMark}`)"
        :title="reviewTitle"
        :disabled="!canWriteReview || reviewUnsaved || reviewBusy"
        @click="canWriteReview && emit('toggle-review')"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <circle v-if="reviewMark === 'todo'" cx="12" cy="12" r="8.5" />
          <path v-else-if="reviewMark === 'verified'" d="m5 12.5 4.5 4.5L19 7.5" />
          <path v-else d="M12 7.5v5.5M12 16.5h.01" />
        </svg>
        <span class="dock-label">{{ t(`pageReview.mark.${reviewMark}`) }}</span>
      </button>
    </template>
    <template v-if="view === 'page' && pageCount > 0">
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--icon dock-icon"
        :disabled="zoom === stepZoom(zoom, -1)"
        :aria-label="t('analysisEditor.zoomOut')"
        @click="emit('zoom', stepZoom(zoom, -1))"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M5 12h14" />
        </svg>
      </button>
      <span class="dock-value">{{ zoom }}%</span>
      <button
        type="button"
        class="ui-glass__btn ui-glass__btn--icon dock-icon"
        :disabled="zoom === stepZoom(zoom, 1)"
        :aria-label="t('analysisEditor.zoomIn')"
        @click="emit('zoom', stepZoom(zoom, 1))"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
      </button>
    </template>
    <span class="ui-glass__sep" aria-hidden="true" />
    <button
      type="button"
      role="switch"
      class="ui-glass__btn dock-switch"
      :aria-checked="readingLine"
      :aria-label="t('analysisEditor.readingLine')"
      :title="t('analysisEditor.readingLine')"
      data-e2e="analysis-editor-reading-order-toggle"
      @click="readingLine = !readingLine"
    >
      <span class="switch-track" aria-hidden="true"><span class="switch-knob" /></span>
      <span class="dock-switch-label">{{ t('analysisEditor.readingLine') }}</span>
    </button>
    <button
      v-if="readingLine"
      type="button"
      class="ui-glass__btn ui-glass__btn--icon dock-icon dock-help"
      :class="{ 'dock-icon--on': legendOpen }"
      data-e2e="analysis-reading-legend-toggle"
      :aria-pressed="legendOpen"
      :aria-label="t('analysisEditor.legend')"
      :title="t('analysisEditor.legend')"
      @click="legendOpen = !legendOpen"
    >
      <svg class="ui-icon ui-icon--15 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M9.6 9.3a2.5 2.5 0 1 1 3.6 2.3c-.8.4-1.2 1-1.2 1.9" />
        <path d="M12 17h.01" />
      </svg>
    </button>
    <button
      v-if="view !== 'overview'"
      type="button"
      role="switch"
      class="ui-glass__btn dock-switch"
      :aria-checked="showBlocks"
      :aria-label="t('analysisEditor.showBlocksHint')"
      :title="t('analysisEditor.showBlocksHint')"
      data-e2e="analysis-show-blocks-toggle"
      @click="showBlocks = !showBlocks"
    >
      <span class="switch-track" aria-hidden="true"><span class="switch-knob" /></span>
      <span class="dock-switch-label">{{ t('analysisEditor.showBlocks') }}</span>
    </button>
  </div>
</template>

<script setup lang="ts">
/**
 * The dock of the scene, bottom centre: the three views (a white indicator
 * slides under the active one), the page counter with the verified mark of
 * the page in view, the zoom (Page only), the
 * reading-line switch with the button that opens its key, and the switch that
 * outlines every block (the Overview always tints them). When the document has a structure to show, a button at
 * the left end opens it. Nothing else.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useI18n } from '../../../shared/i18n'
import { appLocale } from '../../../shared/appConfig'
import { stepZoom } from '../editorView'
import type { PageReviewMark, SceneView } from './types'

const props = withDefaults(
  defineProps<{
    pageIndex: number
    pageCount: number
    zoom: number
    /** A structure drawer can open beside the scene. */
    hasStructure: boolean
    /** The verified mark of the page in view; null when pages cannot be verified. */
    reviewMark?: PageReviewMark | null
    /** The page in view holds unsaved edits: it is verified once saved. */
    reviewUnsaved?: boolean
    reviewBusy?: boolean
    /** Human-readable verifier name of the page in view, when provided. */
    reviewVerifiedByName?: string | null
    /** Per-document edit capability override for page review toggle. */
    canEdit?: boolean
  }>(),
  {
    reviewMark: null,
    reviewUnsaved: false,
    reviewBusy: false,
    reviewVerifiedByName: null,
    canEdit: undefined,
  },
)
const emit = defineEmits<{
  step: [delta: 1 | -1]
  zoom: [zoom: number]
  /** Verify, or unverify, the page in view. */
  'toggle-review': []
}>()
const view = defineModel<SceneView>('view', { required: true })
const readingLine = defineModel<boolean>('readingLine', { required: true })
const showBlocks = defineModel<boolean>('showBlocks', { required: true })
const structureOpen = defineModel<boolean>('structureOpen', { required: true })
/** The key to the reading line is open above the dock. */
const legendOpen = defineModel<boolean>('legendOpen', { required: true })

const { t } = useI18n()
const authStore = useAuthStore()
const canWriteReview = computed(() => props.canEdit ?? authStore.can('document:write'))
const reviewTitle = computed(() => {
  if (!props.reviewMark) return undefined
  if (props.reviewUnsaved) return t('pageReview.saveFirst')
  const base = t(`pageReview.hint.${props.reviewMark}`)
  const name = props.reviewVerifiedByName?.trim()
  return props.reviewMark === 'verified' && name ? `${base} · ${name}` : base
})
const VIEWS: readonly { id: SceneView; label: string; icon: string }[] = [
  {
    id: 'overview',
    label: 'analysisEditor.viewOverview',
    icon: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  },
  {
    id: 'page',
    label: 'analysisEditor.viewPage',
    icon: 'M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM9 8h6M9 12h6M9 16h3',
  },
  { id: 'twin', label: 'analysisEditor.viewTwin', icon: 'M4 4h6v16H4zM14 4h6v16h-6zM10 12h4' },
]
// The indicator follows the active view button, measured once laid out: the
// labels change width with the language and the font.
const viewGroup = ref<HTMLElement | null>(null)
const indicator = reactive({ left: 0, width: 0 })
function place(): void {
  const button = viewGroup.value?.querySelector<HTMLElement>(`[data-view="${view.value}"]`)
  indicator.left = button?.offsetLeft ?? 0
  indicator.width = button?.offsetWidth ?? 0
}
watch([view, appLocale], () => void nextTick(place))
let observer: ResizeObserver | null = null
onMounted(() => {
  place()
  void document.fonts?.ready.then(place)
  if (viewGroup.value && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(place)
    observer.observe(viewGroup.value)
  }
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<style scoped>
.dock {
  position: absolute;
  bottom: 22px;
  left: 50%;
  z-index: 6;
  display: flex;
  max-width: calc(100% - 24px);
  box-sizing: border-box;
  align-items: center;
  gap: 2px;
  padding: 5px;
  overflow-x: auto;
  border-radius: var(--radius-xl);
  transform: translateX(-50%);
  white-space: nowrap;
  animation: dock-in 280ms var(--ease-out);
}
.dock-views {
  position: relative;
  display: flex;
  flex: none;
  gap: 2px;
}
.dock-indicator {
  position: absolute;
  top: 0;
  height: 34px;
  border-radius: 11px;
  background: var(--glass-on);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.35);
  opacity: 0;
  transition:
    left 280ms var(--ease-out),
    width 280ms var(--ease-out);
}
.dock-indicator--ready {
  opacity: 1;
}
.dock-view {
  position: relative;
  display: inline-flex;
  height: 34px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 0 13px;
  border: 0;
  border-radius: 11px;
  background: transparent;
  color: color-mix(in srgb, var(--glass-text) 60%, var(--glass-muted));
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  transition: color 200ms ease;
}
.dock-view:hover:not([aria-pressed='true']) {
  color: var(--glass-text);
}
.dock-view[aria-pressed='true'] {
  color: var(--glass-on-text);
  font-weight: 600;
}
/* Before the indicator is measured, the active view carries its own fill. */
.dock-view--solid {
  background: var(--glass-on);
}
.dock-view:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.dock-icon {
  width: 34px;
  height: 34px;
  border-radius: 11px;
  color: var(--glass-text);
}
.dock-icon--on {
  background: var(--glass-hover);
}
/* The verified mark of the page in view: a word while the stage has room. */
.dock-review {
  height: 34px;
  gap: 6px;
  padding: 0 11px;
  border-radius: 11px;
}
.dock-review--verified,
.dock-review--verified:hover:not(:disabled) {
  background: color-mix(in srgb, var(--success) 26%, transparent);
  color: var(--glass-success);
}
.dock-review--modified,
.dock-review--modified:hover:not(:disabled) {
  background: color-mix(in srgb, var(--warning) 28%, transparent);
  color: var(--glass-warning);
}
/* Structure says its name while the stage has room: an icon alone hid it. */
.dock-structure {
  height: 34px;
  gap: 7px;
  padding: 0 11px;
  border-radius: 11px;
  color: var(--glass-text);
  font-size: 13px;
  font-weight: 500;
}
.dock-help {
  width: 28px;
  margin-left: -4px;
  color: var(--glass-muted);
}
.dock-help:hover,
.dock-help[aria-pressed='true'] {
  color: var(--glass-text);
}
.dock-value {
  min-width: 44px;
  color: var(--glass-text);
  font: 12px var(--font-mono);
  text-align: center;
}
.dock-value--page {
  min-width: 56px;
}
.dock-switch {
  height: 34px;
  gap: 9px;
  padding: 0 12px 0 10px;
  border-radius: 11px;
}
.dock-switch[aria-checked='false'] {
  color: color-mix(in srgb, var(--glass-text) 60%, var(--glass-muted));
}
.switch-track {
  position: relative;
  width: 28px;
  height: 16px;
  flex: none;
  border-radius: 8px;
  background: var(--glass-faint);
  transition: background-color 160ms ease;
}
.dock-switch[aria-checked='true'] .switch-track {
  background: var(--accent);
}
.switch-knob {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: var(--glass-on);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.35);
  transition: left 160ms ease;
}
.dock-switch[aria-checked='true'] .switch-knob {
  left: 14px;
}
/* The dock follows the width of the stage, not of the window: a drawer open
 * beside the scene narrows it. First the views keep their icons only, then
 * the switches lose their words (their names stay as tooltips). */
@container scene (max-width: 1000px) {
  .dock-label {
    display: none;
  }
  .dock-view,
  .dock-structure,
  .dock-review {
    width: 40px;
    padding: 0;
  }
  .dock-structure {
    justify-content: center;
  }
}
@container scene (max-width: 720px) {
  .dock-switch-label {
    display: none;
  }
  .dock-switch {
    padding: 0 8px;
  }
}
@keyframes dock-in {
  from {
    opacity: 0;
    transform: translate(-50%, 8px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .dock {
    animation: none;
  }
  .dock-indicator,
  .dock-view,
  .switch-track,
  .switch-knob {
    transition: none;
  }
}
</style>
