<template>
  <details class="sub">
    <summary class="sub-summary">
      <span class="sub-label">{{ label }}</span>
      <span v-if="meta" class="sub-meta">{{ meta }}</span>
      <svg class="ui-icon ui-icon--regular sub-chevron" viewBox="0 0 24 24" aria-hidden="true">
        <path d="m9 18 6-6-6-6" />
      </svg>
    </summary>
    <slot />
  </details>
</template>

<script setup lang="ts">
/**
 * One foldable part of the MCP server section: its label, an optional
 * one-line summary, the chevron; the slot is what unfolds.
 */
defineProps<{
  label: string
  /** Shown after the label, folded or not. */
  meta?: string
}>()
</script>

<style scoped>
.sub {
  border-top: 1px solid var(--border);
}

.sub-summary {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 52px;
  box-sizing: border-box;
  padding: 0 16px 0 20px;
  list-style: none;
  cursor: pointer;
  transition: background-color var(--transition);
}

.sub-summary::-webkit-details-marker {
  display: none;
}

.sub-summary:hover {
  background: var(--bg-elevated);
}

.sub-summary:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.sub-label {
  flex: 1;
  min-width: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 500;
}

.sub-meta {
  color: var(--text-muted);
  font-size: 13px;
}

.sub-chevron {
  flex-shrink: 0;
  color: var(--text-muted);
  transition: transform 180ms var(--ease-out);
}

.sub[open] .sub-chevron {
  transform: rotate(90deg);
}

@media (prefers-reduced-motion: reduce) {
  .sub-summary,
  .sub-chevron {
    transition: none;
  }
}
</style>
