<template>
  <div class="image-gallery">
    <div v-if="images.length === 0" class="ui-empty gallery-empty">
      {{ t('results.noImages') }}
    </div>
    <div v-else class="gallery-grid">
      <div v-for="(img, idx) in images" :key="idx" class="ui-card gallery-card">
        <div class="card-header">
          <!-- Same dot colour as the picture boxes on the page overlay. -->
          <span class="ui-chip ui-chip--label card-type">
            <span class="ui-chip__dot" :style="{ background: ELEMENT_COLORS.picture }" />
            Picture
          </span>
          <span class="card-page">{{ t('results.page') }} {{ img.page }}</span>
        </div>
        <div class="card-content" v-if="img.content">
          {{ img.content.substring(0, 100) }}
        </div>
        <div class="card-bbox">
          <span class="bbox-label">bbox</span>
          <span>{{ img.bbox.map((v) => Math.round(v)).join(', ') }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import type { Page, PageElement } from '../../../shared/types'
import { ELEMENT_COLORS } from '@/shared/elementColors'

const { t } = useI18n()

const props = defineProps({
  pages: { type: Array as () => Page[], default: () => [] },
})

const images = computed(() => {
  const result: (PageElement & { page: number })[] = []
  for (const page of props.pages) {
    for (const el of page.elements || []) {
      if (el.type === 'picture') {
        result.push({ ...el, page: page.page_number })
      }
    }
  }
  return result
})
</script>

<style scoped>
.image-gallery {
  display: flex;
  flex-direction: column;
}

.gallery-empty {
  padding: 40px 16px;
}

.gallery-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 10px;
}

.gallery-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-type {
  color: var(--text-secondary);
}

.card-page,
.card-bbox {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

.card-content {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.bbox-label {
  margin-right: 6px;
}
</style>
