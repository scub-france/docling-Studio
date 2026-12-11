<template>
  <div
    v-if="reviews.available"
    class="review-progress"
    :class="{ 'review-progress--complete': reviews.complete }"
    role="status"
    data-e2e="analysis-verified-count"
    :data-verified="reviews.verifiedCount"
    :data-total="reviews.pageCount"
    :title="t('pageReview.progressHint')"
  >
    <svg v-if="reviews.complete" class="review-check" viewBox="0 0 24 24" aria-hidden="true">
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
    <span v-else class="ui-progress review-bar" :style="{ '--value': ratio }" aria-hidden="true" />
    <span class="review-text">
      {{
        reviews.complete
          ? t('pageReview.complete')
          : t('pageReview.progress', { n: reviews.verifiedCount, total: reviews.pageCount })
      }}
    </span>
  </div>
</template>

<script setup lang="ts">
/** How far the verification of the analysis on screen has got (#459). */
import { computed } from 'vue'

import { useI18n } from '@/shared/i18n'
import { usePageReviewStore } from '../store'

const { t } = useI18n()
const reviews = usePageReviewStore()
const ratio = computed(() =>
  reviews.pageCount ? Math.round((reviews.verifiedCount / reviews.pageCount) * 100) : 0,
)
</script>

<style scoped>
.review-progress {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 8px;
  height: 30px;
  padding: 0 4px;
  color: var(--text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.review-bar {
  width: 56px;
}

.review-text {
  font-family: var(--font-mono);
  font-size: 12px;
}

.review-progress--complete {
  padding: 0 10px;
  border-radius: var(--radius-pill);
  background: var(--success-muted);
  color: var(--success);
  font-weight: 600;
}

.review-check {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
