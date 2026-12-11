<template>
  <div class="config-toggle-row">
    <label class="toggle-label" data-e2e="toggle-label">
      <input type="checkbox" v-model="checked" class="toggle-input" />
      <span class="toggle-switch" data-e2e="toggle-switch" />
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

/* Visually hidden but still focusable: the switch below draws its state. */
.toggle-input {
  position: absolute;
  width: 0;
  height: 0;
  opacity: 0;
}

/* Off: a neutral track. On: the accent, the knob slides right. The knob is
   white in both themes, like the ink of the status fills. */
.toggle-switch {
  position: relative;
  flex-shrink: 0;
  width: 30px;
  height: 18px;
  border-radius: var(--radius-pill);
  background: var(--text-faint);
  transition:
    background-color 160ms var(--ease-out),
    box-shadow var(--transition);
}

.toggle-switch::after {
  content: '';
  position: absolute;
  top: 2px;
  left: 2px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--on-accent);
  box-shadow: var(--shadow-sm);
  transition: transform 160ms var(--ease-out);
}

.toggle-input:checked + .toggle-switch {
  background: var(--accent);
}

.toggle-input:checked + .toggle-switch::after {
  transform: translateX(12px);
}

.toggle-input:focus-visible + .toggle-switch {
  box-shadow: var(--focus-ring);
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
  .toggle-switch,
  .toggle-switch::after,
  .config-hint,
  .config-tooltip {
    transition: none;
  }
}
</style>
