<template>
  <div class="acc-row">
    <div class="acc-row-text">
      <slot name="label">
        <label v-if="labelFor" :for="labelFor" class="acc-row-label">{{ label }}</label>
        <span v-else-if="label" class="acc-row-label">{{ label }}</span>
      </slot>
      <span v-if="hint || $slots.hint" class="acc-row-hint">
        <slot name="hint">{{ hint }}</slot>
      </span>
    </div>
    <div v-if="$slots.default" class="acc-row-control">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * One line of a settings section: what it is on the left (a label and a
 * short hint), the control on the right, every row the same height so the
 * controls line up. Wraps under the label when narrow.
 */
defineProps<{
  label?: string
  /** The id of the input the label names, so a click on it focuses the input. */
  labelFor?: string
  hint?: string
}>()
</script>

<style scoped>
.acc-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 24px;
  min-height: 58px;
  box-sizing: border-box;
  padding: 12px 20px;
}

.acc-row:not(:first-child) {
  border-top: 1px solid var(--border);
}

.acc-row-text {
  display: flex;
  flex: 1 1 260px;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.acc-row-label {
  color: var(--text);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 20px;
}

.acc-row-hint {
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 18px;
}

.acc-row-control {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}
</style>
