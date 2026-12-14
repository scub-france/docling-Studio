<template>
  <div class="invitation" data-e2e="ask-invitation">
    <span class="invitation-tile" aria-hidden="true">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
        <path
          d="M12 2.5l1.9 5.6a3 3 0 0 0 1.9 1.9l5.7 2-5.7 1.9a3 3 0 0 0-1.9 1.9L12 21.5l-1.9-5.7a3 3 0 0 0-1.9-1.9L2.5 12l5.7-2a3 3 0 0 0 1.9-1.9z"
        />
      </svg>
    </span>
    <h3 class="invitation-title">
      {{ t('ask.invitation.title1') }}<br />
      {{ t('ask.invitation.title2Before')
      }}<mark class="invitation-pen">{{ t('ask.invitation.title2Marked') }}</mark
      >{{ t('ask.invitation.title2After') }}
    </h3>
    <p class="invitation-text">
      {{ level === 'answer' ? t('ask.invitation.textAnswer') : t('ask.invitation.textFind') }}
    </p>
    <template v-if="starters.length">
      <p class="invitation-label">{{ t('ask.invitation.starters') }}</p>
      <ul class="invitation-starters">
        <li v-for="starter in starters" :key="starter">
          <button
            type="button"
            class="starter"
            :disabled="disabled"
            data-e2e="ask-starter"
            @click="emit('ask', starter)"
          >
            <span class="starter-text">{{ starter }}</span>
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
          </button>
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * What the panel says before the first question: what Ask does here, and a
 * few questions this document can answer, one click away.
 */
import { useI18n } from '@/shared/i18n'
import type { AskLevel } from '../types'

defineProps<{ level: AskLevel; starters: readonly string[]; disabled: boolean }>()
const emit = defineEmits<{ ask: [question: string] }>()
const { t } = useI18n()
</script>

<style scoped>
.invitation {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  margin: auto 0;
  padding: 18px 6px 8px;
  animation: invitation-in 420ms var(--ease-out) both;
}
.invitation-tile {
  display: inline-flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border-radius: 14px;
  /* Ink and highlighter, the same in both themes. */
  background: var(--on-bright);
  box-shadow: var(--shadow-md);
  color: var(--highlighter);
}
.invitation-title {
  margin: 18px 0 0;
  color: var(--text);
  font:
    600 27px/1.2 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
  letter-spacing: -0.01em;
}
/* One word passed over with the highlighter: what Ask does, shown at once. */
.invitation-pen {
  padding: 0 0.18em;
  border-radius: 0.5em 0.25em 0.45em 0.3em;
  background-color: transparent;
  background-image: linear-gradient(
    100deg,
    transparent 0.8%,
    var(--highlighter) 2.6%,
    color-mix(in srgb, var(--highlighter) 72%, transparent) 6%,
    color-mix(in srgb, var(--highlighter) 63%, transparent) 92%,
    var(--highlighter) 96.5%,
    transparent 99%
  );
  background-repeat: no-repeat;
  background-size: 100% 100%;
  color: var(--highlighter-ink);
  animation: pen-sweep 700ms 260ms var(--ease-out) both;
}
.invitation-text {
  max-width: 34ch;
  margin: 12px 0 0;
  color: var(--text-secondary);
  font-size: 14px;
  line-height: 1.55;
}
.invitation-label {
  margin: 26px 0 8px;
  color: var(--text-muted);
  font:
    600 11px/1 var(--font-mono),
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.invitation-starters {
  display: flex;
  width: 100%;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.starter {
  display: flex;
  width: 100%;
  box-sizing: border-box;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  color: var(--text);
  font: inherit;
  font-size: 14px;
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--transition),
    background-color var(--transition),
    transform 140ms var(--ease-out);
}
.starter > svg {
  flex: none;
  color: var(--text-faint);
  transition:
    color var(--transition),
    transform 140ms var(--ease-out);
}
.starter:hover:not(:disabled) {
  border-color: var(--border-light);
  background: var(--bg-elevated);
  transform: translateX(2px);
}
.starter:hover:not(:disabled) > svg {
  color: var(--accent);
  transform: translateX(2px);
}
.starter:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.starter:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.starter-text {
  min-width: 0;
  overflow-wrap: anywhere;
}
@keyframes invitation-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
}
@keyframes pen-sweep {
  from {
    background-size: 0% 100%;
  }
}
@media (prefers-reduced-motion: reduce) {
  .invitation,
  .invitation-pen {
    animation: none;
  }
  .starter,
  .starter > svg {
    transition: none;
  }
  .starter:hover:not(:disabled),
  .starter:hover:not(:disabled) > svg {
    transform: none;
  }
}
</style>
