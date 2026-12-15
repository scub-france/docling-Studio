<template>
  <div
    class="tag-popover ui-menu ui-pop"
    data-e2e="tag-popover"
    @keydown.esc.prevent="emit('close')"
    @keydown.enter.prevent="pickFirst"
  >
    <label class="ui-search tag-search">
      <span class="ui-sr-only">{{ t('tags.name') }}</span>
      <input
        ref="input"
        v-model="typed"
        type="text"
        autocomplete="off"
        :maxlength="TAG_MAX_LENGTH"
        :placeholder="t('tags.name')"
        data-e2e="tag-popover-input"
      />
    </label>
    <p v-if="!options.length" class="tag-empty">{{ t('tags.empty') }}</p>
    <ul v-else class="tag-list" :aria-label="t('tags.list')">
      <li v-for="option in options" :key="option.label" class="tag-row">
        <button
          type="button"
          class="ui-menu__item tag-option"
          data-e2e="tag-popover-option"
          :data-tag="option.label"
          @click="emit('tag', option.label)"
        >
          <span class="tag-label">
            {{ option.count === null ? t('tags.create', { name: option.label }) : option.label }}
          </span>
          <span v-if="option.count !== null" class="ui-mono tag-count">{{ option.count }}</span>
        </button>
        <button
          v-if="carried.includes(option.label)"
          type="button"
          class="ui-btn ui-btn--ghost ui-btn--sm"
          :aria-label="t('tags.removeFrom', { name: option.label })"
          data-e2e="tag-popover-remove"
          :data-tag="option.label"
          @click="emit('untag', option.label)"
        >
          {{ t('tags.remove') }}
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useI18n } from '@/shared/i18n'
import { listTagOptions, TAG_MAX_LENGTH, type TagCount } from '../tags'

const props = defineProps<{
  /** Every tag of the library. */
  tags: TagCount[]
  /** The labels the selected documents carry: those can be taken off. */
  carried: string[]
}>()

const emit = defineEmits<{ tag: [label: string]; untag: [label: string]; close: [] }>()

const { t } = useI18n()
const typed = ref('')
const input = ref<HTMLInputElement | null>(null)
const options = computed(() => listTagOptions(props.tags, typed.value))

/** Enter takes the first row: the typed text as a new tag, or the tag found. */
function pickFirst(): void {
  const first = options.value[0]
  if (first) emit('tag', first.label)
}

onMounted(() => input.value?.focus())
</script>

<style scoped>
/* Opens above the bulk bar, which sits at the bottom of the page. */
.tag-popover {
  position: absolute;
  bottom: calc(100% + 8px);
  left: 50%;
  width: 264px;
  color: var(--text);
  transform: translateX(-50%);
}

.tag-search {
  font-family: var(--font-mono);
}

.tag-list {
  max-height: 232px;
  margin: 5px 0 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.tag-row {
  display: flex;
  align-items: center;
  gap: 2px;
}

.tag-option {
  min-width: 0;
  flex: 1;
}

.tag-label {
  overflow: hidden;
  flex: 1;
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tag-count {
  color: var(--text-muted);
  font-size: 12px;
}

.tag-empty {
  margin: 0;
  padding: 10px 10px 6px;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
