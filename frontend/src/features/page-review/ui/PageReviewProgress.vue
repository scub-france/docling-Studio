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
    :style="{ '--fill': `${ratio}%` }"
  >
    <svg
      v-if="reviews.complete"
      class="ui-icon ui-icon--14 ui-icon--bold"
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <path d="m5 12.5 4.5 4.5L19 7.5" />
    </svg>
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
/* A pill, as the "Verified" one it becomes: its green fills from the left as
 * pages are verified, and is whole once they all are. */
.review-progress {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
  height: 30px;
  box-sizing: border-box;
  padding: 0 10px;
  border-radius: var(--radius-pill);
  background: linear-gradient(
    to right,
    var(--success-muted) 0 var(--fill, 0%),
    var(--bg-elevated) var(--fill, 0%)
  );
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.review-text {
  font-family: var(--font-mono);
  font-size: 12px;
}

.review-progress--complete {
  background: var(--success-muted);
  color: var(--success);
}
</style>
