<template>
  <!-- Floats over the list while rows are selected: tags (#485), deletion and
       batch analysis (#354). -->
  <Transition name="bulk">
    <div
      v-if="count"
      ref="bar"
      class="bulk-bar ui-glass"
      role="region"
      :aria-label="t('docs.selectedCount', { n: count })"
      data-e2e="docs-bulk-bar"
    >
      <span class="bulk-count">{{ t('docs.selectedCount', { n: count }) }}</span>
      <span class="ui-glass__sep" aria-hidden="true" />
      <button
        type="button"
        class="ui-glass__btn"
        :disabled="busy"
        data-e2e="docs-clear-selection"
        @click="emit('clear')"
      >
        {{ t('docs.clearSelection') }}
      </button>
      <button
        ref="tagButton"
        type="button"
        class="ui-glass__btn"
        :class="{ 'bulk-open': tagging }"
        :disabled="busy"
        aria-haspopup="true"
        :aria-expanded="tagging"
        data-e2e="docs-tag-btn"
        @click="tagging = !tagging"
      >
        <svg class="ui-icon ui-icon--14" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 4h7l9 9-7 7-9-9z" />
          <circle cx="8.5" cy="8.5" r="1.2" />
        </svg>
        {{ t('tags.action') }}
      </button>
      <button
        type="button"
        class="ui-glass__btn bulk-delete"
        :disabled="busy"
        data-e2e="docs-delete-selected"
        @click="emit('delete')"
      >
        {{ deleting ? t('docs.deleting') : t('docs.deleteSelected') }}
      </button>
      <button
        type="button"
        class="ui-glass__btn bulk-go"
        :disabled="busy"
        data-e2e="docs-analyze-selected"
        @click="emit('analyze')"
      >
        {{ launching ? t('docs.analyzeStarting') : t('docs.analyzeSelected') }}
      </button>
      <TagPopover
        v-if="tagging"
        :tags="tags"
        :carried="carried"
        @tag="(label) => choose('tag', label)"
        @untag="(label) => choose('untag', label)"
        @close="closeTags"
      />
    </div>
  </Transition>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useI18n } from '@/shared/i18n'
import type { TagCount } from '../tags'
import TagPopover from './TagPopover.vue'

const props = defineProps<{
  /** How many documents are selected; the bar shows while there are some. */
  count: number
  /** The analyses of the selection are being started. */
  launching: boolean
  /** The selection is being deleted. */
  deleting: boolean
  /** Every tag of the library, offered to the selection. */
  tags: TagCount[]
  /** The labels the selected documents carry. */
  carried: string[]
}>()

const emit = defineEmits<{
  clear: []
  delete: []
  analyze: []
  tag: [label: string]
  untag: [label: string]
}>()

const { t } = useI18n()
const busy = computed(() => props.launching || props.deleting)

// The tag popover: open from its button, closed by a choice, Escape, a
// click elsewhere, or the end of the selection.
const tagging = ref(false)
const bar = ref<HTMLElement | null>(null)
const tagButton = ref<HTMLButtonElement | null>(null)

function choose(change: 'tag' | 'untag', label: string): void {
  tagging.value = false
  if (change === 'tag') emit('tag', label)
  else emit('untag', label)
}

function closeTags(): void {
  tagging.value = false
  tagButton.value?.focus()
}

function closeOnOutsidePress(event: PointerEvent): void {
  if (tagging.value && !bar.value?.contains(event.target as Node)) tagging.value = false
}

watch(
  () => props.count,
  (count) => {
    if (!count) tagging.value = false
  },
)
onMounted(() => document.addEventListener('pointerdown', closeOnOutsidePress))
onBeforeUnmount(() => document.removeEventListener('pointerdown', closeOnOutsidePress))
</script>

<style scoped>
/* The floating bar and its one bright action. */
.bulk-bar {
  position: absolute;
  bottom: 22px;
  left: 50%;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 5px 5px 14px;
  border-radius: var(--radius-lg);
  transform: translateX(-50%);
}

.bulk-count {
  color: var(--glass-text);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.bulk-go,
.bulk-go:hover:not(:disabled) {
  background: var(--glass-on);
  color: var(--glass-on-text);
  font-weight: 600;
}

.bulk-go:hover:not(:disabled) {
  opacity: 0.9;
}

.bulk-open {
  background: var(--glass-hover);
}

.bulk-delete:hover:not(:disabled),
.bulk-delete:focus-visible {
  background: var(--error);
  color: var(--on-accent);
}

.bulk-go:disabled {
  background: var(--glass-hover);
  color: var(--glass-text);
}

.bulk-enter-active,
.bulk-leave-active {
  transition:
    opacity 200ms var(--ease-out),
    transform 200ms var(--ease-out);
}

.bulk-enter-from,
.bulk-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px);
}

@media (prefers-reduced-motion: reduce) {
  .bulk-enter-active,
  .bulk-leave-active {
    transition: none;
  }
}
</style>
