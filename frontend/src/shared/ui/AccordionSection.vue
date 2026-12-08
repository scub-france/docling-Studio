<template>
  <section class="acc-section ui-card">
    <h2 class="acc-heading">
      <button
        type="button"
        class="acc-toggle"
        :aria-expanded="open"
        :aria-controls="bodyId"
        :data-e2e="`settings-group-${id}-toggle`"
        @click="accordion?.toggle(id)"
      >
        <span class="acc-title">{{ title }}</span>
        <span v-if="!open && summary" class="acc-summary">{{ summary }}</span>
        <slot name="status" />
        <svg
          class="acc-chevron"
          :class="{ open }"
          aria-hidden="true"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="m9 18 6-6-6-6" />
        </svg>
      </button>
    </h2>
    <div v-show="open" :id="bodyId" class="acc-body" :data-e2e="`settings-group-${id}`">
      <slot />
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, inject, onBeforeUnmount, onMounted } from 'vue'
import { ACCORDION_KEY } from './accordion'

/**
 * One foldable section of an accordion. Its open state comes from the
 * accordion its page provides; outside one it is simply always open.
 * The body stays in the page when folded, so a form keeps its edits.
 *
 * The header reads: title, then the one-line summary while folded, then
 * the `status` slot (a pill, shown either way), then the chevron.
 */
const props = defineProps<{
  /** Stable id: the key the fold is remembered under. */
  id: string
  title: string
  /** One line shown in the header while the section is folded. */
  summary?: string
}>()

const accordion = inject(ACCORDION_KEY, null)
const open = computed(() => accordion?.isOpen(props.id) ?? true)
const bodyId = computed(() => `acc-body-${props.id}`)

onMounted(() => accordion?.register(props.id))
onBeforeUnmount(() => accordion?.unregister(props.id))
</script>

<style scoped>
/* The card itself is `.ui-card`; the header and the body share its corners. */
.acc-section {
  overflow: hidden;
}

.acc-heading {
  margin: 0;
}

.acc-toggle {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  height: 52px;
  padding: 0 16px 0 20px;
  border: 0;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: -0.006em;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--transition);
}

.acc-toggle:hover {
  background: var(--bg-elevated);
}

/* Inset: the card clips anything drawn outside its corners. */
.acc-toggle:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 2px var(--accent);
}

.acc-title {
  flex: 1;
  min-width: 0;
}

.acc-summary {
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12.5px;
  font-weight: 400;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.acc-chevron {
  flex-shrink: 0;
  color: var(--text-muted);
  transition: transform 180ms var(--ease-out);
}

.acc-chevron.open {
  transform: rotate(90deg);
}

.acc-body {
  border-top: 1px solid var(--border);
}

@media (prefers-reduced-motion: reduce) {
  .acc-toggle,
  .acc-chevron {
    transition: none;
  }
}
</style>
