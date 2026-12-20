<template>
  <button
    type="button"
    class="review-toggle"
    :class="`review-toggle--${mark}`"
    data-e2e="analysis-page-review"
    :data-page-number="pageNumber"
    :data-review="mark"
    :aria-pressed="mark === 'verified'"
    :aria-label="`${t('analysisEditor.pageN', { n: pageNumber })} — ${label}`"
    :title="unsaved ? t('pageReview.saveFirst') : hint"
    :disabled="!canWriteReview || unsaved || reviews.busy.has(pageNumber)"
    @click="onToggle"
  >
    <svg class="ui-icon ui-icon--13" viewBox="0 0 24 24" aria-hidden="true">
      <circle v-if="mark === 'todo'" cx="12" cy="12" r="8.5" />
      <path v-else-if="mark === 'verified'" d="m5 12.5 4.5 4.5L19 7.5" />
      <path v-else d="M12 7.5v5.5M12 16.5h.01" />
    </svg>
    <span>{{ label }}</span>
  </button>
</template>

<script setup lang="ts">
/**
 * The verified mark of one page (#459), and the button that sets it: verify
 * a page that is not or that changed since, unverify one that is.
 */
import { computed } from 'vue'

import { useAuthStore } from '@/features/auth'
import { useI18n } from '../../../shared/i18n'
import { reviewMarkOf, type ScenePageReviews } from './types'

const props = withDefaults(
  defineProps<{ reviews: ScenePageReviews; pageNumber: number; canEdit?: boolean }>(),
  { canEdit: undefined },
)
const emit = defineEmits<{ toggle: [] }>()

const { t } = useI18n()
const authStore = useAuthStore()
const canWriteReview = computed(() => props.canEdit ?? authStore.can('document:write'))
const mark = computed(() => reviewMarkOf(props.reviews, props.pageNumber))
const unsaved = computed(() => props.reviews.unsaved.has(props.pageNumber))
const label = computed(() => t(`pageReview.mark.${mark.value}`))
const verifiedByName = computed(() => {
  const name = props.reviews.verifiedBy?.get(props.pageNumber)?.verifiedByName?.trim()
  return name || null
})
const hint = computed(() => {
  const base = t(`pageReview.hint.${mark.value}`)
  return mark.value === 'verified' && verifiedByName.value
    ? `${base} · ${verifiedByName.value}`
    : base
})

function onToggle(): void {
  if (!canWriteReview.value) return
  emit('toggle')
}
</script>

<style scoped>
.review-toggle {
  display: inline-flex;
  height: 26px;
  box-sizing: border-box;
  flex: none;
  align-items: center;
  gap: 5px;
  padding: 0 10px 0 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  transition:
    border-color var(--transition),
    background-color var(--transition),
    color var(--transition);
}

.review-toggle:hover:not(:disabled) {
  border-color: var(--border-light);
  color: var(--text);
}

.review-toggle:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.review-toggle:disabled {
  cursor: default;
  opacity: 0.6;
}

.review-toggle--verified,
.review-toggle--verified:hover:not(:disabled) {
  border-color: transparent;
  background: var(--success-muted);
  color: var(--success);
}

.review-toggle--modified,
.review-toggle--modified:hover:not(:disabled) {
  border-color: transparent;
  background: var(--warning-muted);
  color: var(--warning);
}

@media (prefers-reduced-motion: reduce) {
  .review-toggle {
    transition: none;
  }
}
</style>
