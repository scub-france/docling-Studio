<template>
  <div class="config-toggle-row">
    <label class="toggle-label" data-e2e="toggle-label">
      <input type="checkbox" v-model="checked" class="ui-switch-input" />
      <span class="ui-switch ui-switch--compact" data-e2e="toggle-switch" />
      <span class="toggle-text">{{ label }}</span>
    </label>
    <!-- Focusable so the help also opens from the keyboard. -->
    <span class="config-hint" tabindex="0" role="note" :aria-label="hint"
      ><span class="config-tooltip" aria-hidden="true">{{ hint }}</span
      >?</span
    >
  </div>
</template>

<script setup lang="ts">
// One pipeline option switch of the Studio config panel. The `data-e2e` names
// are fixed: the Karate suite selects every switch by them, whichever option.
// Optional because `PipelineOptions` leaves the flags unset until chosen.
const checked = defineModel<boolean>()

defineProps<{
  /** Option name, already translated. */
  label: string
  /** Tooltip text, already translated. */
  hint: string
}>()
</script>

<style scoped>
.config-toggle-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 36px;
}

.toggle-label {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  user-select: none;
}

.toggle-text {
  color: var(--text);
  font-size: 13px;
}

.config-hint {
  position: relative;
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border: 1px solid var(--border-light);
  border-radius: 50%;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  cursor: help;
  transition:
    border-color var(--transition),
    color var(--transition);
}

.config-hint:hover,
.config-hint:focus-visible {
  border-color: var(--accent);
  color: var(--accent-text);
}

.config-hint:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.config-tooltip {
  position: absolute;
  bottom: calc(100% + 8px);
  right: -6px;
  z-index: 100;
  width: 240px;
  padding: 9px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 12px;
  font-weight: 400;
  line-height: 1.5;
  opacity: 0;
  visibility: hidden;
  transform: translateY(3px);
  pointer-events: none;
  transition:
    opacity 150ms var(--ease-out),
    transform 150ms var(--ease-out),
    visibility 150ms;
}

.config-hint:hover .config-tooltip,
.config-hint:focus-visible .config-tooltip {
  opacity: 1;
  visibility: visible;
  transform: none;
}

@media (prefers-reduced-motion: reduce) {
  .config-hint,
  .config-tooltip {
    transition: none;
  }
}
</style>
