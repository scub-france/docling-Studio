<template>
  <aside class="ask-drawer" :aria-label="t('ask.tab')">
    <header class="drawer-head">
      <h2 class="ui-section-title">{{ t('ask.tab') }}</h2>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        data-e2e="ask-close"
        :aria-label="t('analysisViewer.closeAsk')"
        @click="emit('close')"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>
    <ConversationPanel
      :turns="reasoning.turns"
      :selected-turn-id="reasoning.selectedTurnId"
      :doc-loaded="docLoaded"
      :running="reasoning.running"
      @select-turn="reasoning.selectTurn"
      @run="(query, model) => reasoning.run(documentId, query, model)"
    />
  </aside>
</template>

<script setup lang="ts">
/**
 * The Ask drawer of the read view: the conversation about the document,
 * beside the scene. It wraps the reasoning feature's own panel unchanged; the
 * trace of the selected turn shows under the scene while the drawer is open.
 */
import { useI18n } from '../../../shared/i18n'
import { ConversationPanel, useReasoningStore } from '../../reasoning'

defineProps<{ documentId: string; docLoaded: boolean }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const reasoning = useReasoningStore()
</script>

<style scoped>
.ask-drawer {
  position: relative;
  z-index: 8;
  display: flex;
  flex: none;
  width: 400px;
  max-width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  border-left: 1px solid var(--border);
  background: var(--bg-surface);
}
/* Narrow screens: the drawer covers the page instead of squeezing it. */
@media (max-width: 960px) {
  .ask-drawer {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    box-shadow: var(--shadow-lg);
  }
}
.drawer-head {
  display: flex;
  height: 48px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: space-between;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
}
.ask-drawer :deep(.convo) {
  flex: 1;
  min-height: 0;
  height: auto;
}
</style>
