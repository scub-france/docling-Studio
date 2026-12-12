<template>
  <button
    type="button"
    role="radio"
    class="tile"
    :class="{ 'tile--selected': selected }"
    :aria-checked="selected"
    :tabindex="selected ? 0 : -1"
    :disabled="disabled"
    :data-e2e="`reasoning-config-provider-${id}`"
    @click="emit('select')"
  >
    <span class="tile-logo" aria-hidden="true">
      <img v-if="logo" :src="logo" alt="" />
      <!-- A server of one's own has no logo: a plug. -->
      <svg v-else viewBox="0 0 24 24" class="tile-plug">
        <path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4" />
      </svg>
    </span>
    <span class="tile-name">{{ name }}</span>
    <span
      v-if="status"
      class="tile-dot"
      :class="`tile-dot--${status.tone}`"
      :title="status.label"
      :data-e2e="`reasoning-connector-status-${id}`"
    >
      <span class="sr-only">{{ status.label }}</span>
    </span>
  </button>
</template>

<script setup lang="ts">
/**
 * One provider in the grid Ask's answer model is chosen from (#468): its
 * logo and its name. A dot says, without words, the one in use (green) or
 * one whose key is ready (grey); its label is read out and shown on hover.
 */
import type { AskProvider } from '../types'

defineProps<{
  id: AskProvider
  name: string
  logo: string | null
  selected: boolean
  disabled?: boolean
  status?: { label: string; tone: 'on' | 'quiet' } | null
}>()
const emit = defineEmits<{ select: [] }>()
</script>

<style scoped>
.tile {
  position: relative;
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 14px 8px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
  background: var(--bg-surface);
  color: var(--text);
  cursor: pointer;
  font: inherit;
  transition:
    border-color var(--transition),
    background var(--transition),
    box-shadow var(--transition);
}

.tile:hover:not(:disabled) {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}

.tile:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.tile:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.tile--selected,
.tile--selected:hover:not(:disabled) {
  border-color: var(--accent);
  background: var(--bg-elevated);
  box-shadow: inset 0 0 0 1px var(--accent);
}

/* The logos are drawn for a light ground: a white chip keeps them true in
   either theme. */
.tile-logo {
  display: flex;
  width: 36px;
  height: 36px;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: #fff;
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08);
}

.tile-logo img {
  width: 22px;
  height: 22px;
}

.tile-plug {
  width: 20px;
  height: 20px;
  fill: none;
  stroke: #3f3f46;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.tile-name {
  overflow: hidden;
  max-width: 100%;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.25;
  text-align: center;
}

.tile-dot {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.tile-dot--on {
  background: var(--success);
  box-shadow: 0 0 0 3px var(--success-muted, rgba(34, 197, 94, 0.18));
}

.tile-dot--quiet {
  background: var(--text-muted);
}

.sr-only {
  position: absolute;
  overflow: hidden;
  width: 1px;
  height: 1px;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
</style>
