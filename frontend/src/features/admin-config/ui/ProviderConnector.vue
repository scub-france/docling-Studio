<template>
  <section
    class="connector"
    :class="{ 'connector--open': open }"
    :data-e2e="`reasoning-connector-${provider}`"
  >
    <button
      type="button"
      class="connector-head"
      :aria-expanded="open"
      :aria-controls="`connector-body-${provider}`"
      :disabled="disabled"
      :data-e2e="`reasoning-config-provider-${provider}`"
      @click="emit('choose')"
    >
      <span class="connector-mark" :class="`connector-mark--${provider}`" aria-hidden="true">
        <!-- A model on this machine: a computer. -->
        <svg v-if="provider === 'ollama'" viewBox="0 0 24 24">
          <rect x="3.5" y="4.5" width="17" height="11.5" rx="2" />
          <path d="M8.5 20h7M12 16v4" />
        </svg>
        <template v-else>{{ provider === 'anthropic' ? 'C' : 'O' }}</template>
      </span>
      <span class="connector-text">
        <span class="connector-name">{{ name }}</span>
        <span class="connector-desc">{{ description }}</span>
      </span>
      <span
        v-if="status"
        class="ui-chip connector-status"
        :class="{ 'ui-chip--success': status.tone === 'on' }"
        :data-e2e="`reasoning-connector-status-${provider}`"
      >
        <span v-if="status.tone === 'on'" class="ui-chip__dot" aria-hidden="true" />
        {{ status.label }}
      </span>
      <svg class="connector-chevron" viewBox="0 0 24 24" aria-hidden="true">
        <path d="m9 6 6 6-6 6" />
      </svg>
    </button>
    <div v-if="open" :id="`connector-body-${provider}`" class="connector-body">
      <slot />
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * One way to have Ask's answers written, as a row of Settings: its mark, its
 * name, what it does with the document, and its state. Choosing it unfolds
 * what it needs: only the chosen one is open.
 *
 * The marks are Studio's own (a computer, a letter), not the logos of the
 * providers.
 */
import type { AskProvider } from '../types'

defineProps<{
  provider: AskProvider
  name: string
  description: string
  open: boolean
  disabled?: boolean
  status?: { label: string; tone: 'on' | 'quiet' } | null
}>()
const emit = defineEmits<{ choose: [] }>()
</script>

<style scoped>
.connector {
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
  background: var(--bg-surface);
  transition:
    border-color var(--transition),
    box-shadow var(--transition);
}

.connector--open {
  border-color: var(--border-light);
  box-shadow: 0 1px 0 rgba(0, 0, 0, 0.02);
}

.connector-head {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 0;
  border-radius: inherit;
  background: none;
  color: var(--text);
  cursor: pointer;
  font: inherit;
  text-align: left;
}

.connector-head:hover:not(:disabled) {
  background: var(--bg-elevated);
}

.connector--open .connector-head:hover:not(:disabled) {
  background: none;
}

.connector-head:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.connector-head:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.connector-mark {
  display: flex;
  width: 34px;
  height: 34px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  color: #fff;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.connector-mark svg {
  width: 18px;
  height: 18px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.connector-mark--ollama {
  background: var(--bg-elevated);
  color: var(--text-secondary);
  box-shadow: inset 0 0 0 1px var(--border);
}

.connector-mark--anthropic {
  background: #c96442;
}

.connector-mark--openai {
  background: #18181b;
  box-shadow: inset 0 0 0 1px var(--border-light);
}

.connector-text {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 1px;
}

.connector-name {
  font-size: 14px;
  font-weight: 600;
}

.connector-desc {
  color: var(--text-muted);
  font-size: 12.5px;
  line-height: 1.4;
}

.connector-status {
  flex: none;
}

.connector-chevron {
  width: 15px;
  height: 15px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition: transform 180ms var(--ease-out);
}

.connector--open .connector-chevron {
  transform: rotate(90deg);
}

.connector-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 4px 14px 16px 60px;
}

@media (max-width: 640px) {
  .connector-body {
    padding-left: 14px;
  }
}
</style>
