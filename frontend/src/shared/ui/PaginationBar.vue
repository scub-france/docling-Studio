<template>
  <div v-if="pageCount > 1" class="pagination-bar">
    <div class="pagination-nav">
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--sm ui-btn--icon"
        :aria-label="t('pagination.previous')"
        :title="t('pagination.previous')"
        :disabled="page <= 1"
        @click="$emit('update:page', page - 1)"
      >
        <ChevronRightIcon class="pagination-icon pagination-icon--back" />
      </button>

      <span class="pagination-info ui-mono">
        {{ t('pagination.pageOf', { current: String(page), total: String(pageCount) }) }}
      </span>

      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--sm ui-btn--icon"
        :aria-label="t('pagination.next')"
        :title="t('pagination.next')"
        :disabled="page >= pageCount"
        @click="$emit('update:page', page + 1)"
      >
        <ChevronRightIcon class="pagination-icon" />
      </button>
    </div>

    <select
      :value="pageSize"
      class="ui-select pagination-select"
      :aria-label="t('pagination.perPage')"
      @change="$emit('update:pageSize', Number(($event.target as HTMLSelectElement).value))"
    >
      <option v-for="size in pageSizeOptions" :key="size" :value="size">
        {{ size }} {{ t('pagination.perPage') }}
      </option>
    </select>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from '../i18n'
import { ChevronRightIcon } from './icons'

defineProps<{
  page: number
  pageCount: number
  pageSize: number
}>()

defineEmits<{
  'update:page': [value: number]
  'update:pageSize': [value: number]
}>()

const { t } = useI18n()
const pageSizeOptions = [5, 10, 20, 50]
</script>

<style scoped>
.pagination-bar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-top: 1px solid var(--border);
}

.pagination-nav {
  display: flex;
  align-items: center;
  gap: 2px;
}

.pagination-icon {
  width: 14px;
  height: 14px;
}

/* One chevron drawn, turned for "previous". */
.pagination-icon--back {
  transform: scaleX(-1);
}

.pagination-info {
  padding: 0 6px;
  color: var(--text-muted);
  white-space: nowrap;
}

/* The shared field, at the height of the small buttons beside it. */
.pagination-select {
  width: auto;
  height: 28px;
  padding: 0 8px;
  border-radius: var(--radius-sm);
  font-size: 12px;
}
</style>
