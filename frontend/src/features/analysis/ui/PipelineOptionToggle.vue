<template>
  <div class="config-toggle-row">
    <label class="toggle-label" data-e2e="toggle-label">
      <input type="checkbox" v-model="checked" class="toggle-input" />
      <span class="toggle-switch" data-e2e="toggle-switch" />
      <span class="toggle-text">{{ label }}</span>
    </label>
    <span class="config-hint"
      ><span class="config-tooltip">{{ hint }}</span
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
.config-hint {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid var(--border-light);
  font-size: 10px;
  color: var(--text-muted);
  cursor: help;
  flex-shrink: 0;
}

.config-hint:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.config-tooltip {
  display: none;
  position: absolute;
  bottom: calc(100% + 8px);
  right: -8px;
  width: 240px;
  padding: 8px 10px;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: 6px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-secondary);
  box-shadow: var(--shadow-lg);
  z-index: 100;
  pointer-events: none;
}

.config-tooltip::after {
  content: '';
  position: absolute;
  top: 100%;
  right: 12px;
  border: 5px solid transparent;
  border-top-color: var(--border-light);
}

.config-hint:hover .config-tooltip {
  display: block;
}

.config-toggle-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 0;
}

.toggle-label {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  user-select: none;
}

.toggle-input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.toggle-switch {
  position: relative;
  width: 36px;
  height: 20px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 10px;
  transition: all var(--transition);
  flex-shrink: 0;
}

.toggle-switch::after {
  content: '';
  position: absolute;
  top: 2px;
  left: 2px;
  width: 14px;
  height: 14px;
  background: var(--text-muted);
  border-radius: 50%;
  transition: all var(--transition);
}

.toggle-input:checked + .toggle-switch {
  background: var(--accent);
  border-color: var(--accent);
}

.toggle-input:checked + .toggle-switch::after {
  left: 18px;
  background: var(--on-accent);
}

.toggle-text {
  font-size: 13px;
  color: var(--text);
}
</style>
