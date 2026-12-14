<template>
  <span v-if="labels.length" class="tag-chips">
    <span
      v-for="label in chips.shown"
      :key="label"
      class="ui-chip tag-chip ui-pop"
      data-e2e="doc-tag-chip"
      :data-tag="label"
    >
      {{ label }}
    </span>
    <span
      v-if="chips.hidden.length"
      class="ui-chip tag-chip"
      :title="chips.hidden.join(', ')"
      data-e2e="doc-tag-more"
    >
      +{{ chips.hidden.length }}
    </span>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { splitChips } from '../tags'

const props = defineProps<{
  /** The labels of the tags a document carries. */
  labels: string[]
}>()

const chips = computed(() => splitChips(props.labels))
</script>

<style scoped>
/* The chips give way before the file name does: they are cut when the row is short. */
.tag-chips {
  display: flex;
  min-width: 0;
  overflow: hidden;
  gap: 6px;
}

.tag-chip {
  height: 20px;
  padding: 0 7px;
  font-family: var(--font-mono);
  font-size: 11px;
}
</style>
