<template>
  <Teleport to="body">
    <div class="table-modal-backdrop" data-e2e="table-modal" @click.self="emit('close')">
      <div class="table-modal ui-pop" role="dialog" aria-modal="true" :aria-label="title">
        <header class="table-modal-header">
          <h3 class="table-modal-title">{{ title }}</h3>
          <button
            type="button"
            class="table-modal-close ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
            :aria-label="t('tableModal.close')"
            data-e2e="table-modal-close"
            @click="emit('close')"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
          </button>
        </header>
        <div class="table-modal-body">
          <MarkdownViewer :content="content" />
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
/**
 * Full-size table viewer (#303 demo polish).
 *
 * The Properties panel is narrow (~360px), so wide extracted tables are
 * cramped even with horizontal scroll. This modal renders the same table
 * markdown via `MarkdownViewer` in a large, centred surface. Closes on
 * backdrop click, the close button, or Escape.
 */
import { onBeforeUnmount, onMounted } from 'vue'
import { useI18n } from '../../../shared/i18n'
import MarkdownViewer from '@/shared/ui/MarkdownViewer.vue'

defineProps<{ content: string; title: string }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') emit('close')
}

onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => document.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
/* The scrim reuses the glass tint: dark in both themes, like every overlay. */
.table-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: color-mix(in srgb, var(--glass-bg) 55%, transparent);
  animation: table-modal-fade 180ms ease-out;
}

@keyframes table-modal-fade {
  from {
    opacity: 0;
  }
}

.table-modal {
  display: flex;
  width: min(960px, 92vw);
  max-height: 88vh;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
}

.table-modal-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  min-height: 52px;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
}

.table-modal-title {
  margin: 0;
  overflow: hidden;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.table-modal-close {
  margin-left: auto;
}

.table-modal-close svg {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
}

.table-modal-body {
  overflow: auto;
  padding: 12px 18px 18px;
}

@media (prefers-reduced-motion: reduce) {
  .table-modal-backdrop {
    animation: none;
  }
}
</style>
