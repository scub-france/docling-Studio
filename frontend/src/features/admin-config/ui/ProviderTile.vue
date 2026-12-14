<template>
  <button
    type="button"
    role="tab"
    class="tile"
    :class="{ 'tile--shown': shown, 'tile--in-use': inUse }"
    :aria-selected="shown"
    aria-controls="reasoning-provider-panel"
    :tabindex="shown ? 0 : -1"
    :data-e2e="`reasoning-config-provider-${id}`"
    :data-in-use="inUse"
    @click="emit('show')"
  >
    <span class="tile-logo" aria-hidden="true">
      <img v-if="logo" :src="logo" alt="" />
      <!-- A server of one's own has no logo: a plug. -->
      <svg v-else viewBox="0 0 24 24" class="tile-plug">
        <path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4" />
      </svg>
    </span>
    <span class="tile-name">{{ name }}</span>
    <!-- The one Ask uses, said in words; a grey dot for one whose key is ready. -->
    <span v-if="inUse" class="tile-badge" :data-e2e="`reasoning-connector-status-${id}`">
      {{ inUseLabel }}
    </span>
    <span
      v-else-if="readyLabel"
      class="tile-dot"
      :title="readyLabel"
      :data-e2e="`reasoning-connector-status-${id}`"
    >
      <span class="sr-only">{{ readyLabel }}</span>
    </span>
  </button>
</template>

<script setup lang="ts">
/**
 * One provider in the grid of Settings > Ask (#468): its logo and its name.
 * Clicking it shows what it needs, below the grid; it does not change what
 * Ask uses. The one Ask uses wears a badge that says so.
 */
import type { AskProvider } from '../types'

defineProps<{
  id: AskProvider
  name: string
  logo: string | null
  /** Its settings are the ones shown below the grid. */
  shown: boolean
  /** Ask answers with it. */
  inUse: boolean
  inUseLabel: string
  /** Said when it is ready to be used (a key saved), null otherwise. */
  readyLabel: string | null
}>()
const emit = defineEmits<{ show: [] }>()
</script>

<style scoped>
.tile {
  position: relative;
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 16px 8px 12px;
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

.tile:hover {
  border-color: var(--border-light);
  background: var(--bg-elevated);
}

.tile:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

/* Shown below: outlined. In use: green, whether shown or not. */
.tile--shown,
.tile--shown:hover {
  border-color: var(--text-muted);
  background: var(--bg-elevated);
}

.tile--in-use,
.tile--in-use:hover {
  border-color: var(--success);
  box-shadow: inset 0 0 0 1px var(--success);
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
  background: var(--logo-tile);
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
  stroke: var(--logo-tile-ink);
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

.tile-badge {
  position: absolute;
  top: 6px;
  right: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--success);
  color: var(--on-accent);
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
}

.tile-dot {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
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
