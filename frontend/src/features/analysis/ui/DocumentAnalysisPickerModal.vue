<template>
  <div
    v-if="open"
    class="picker-backdrop"
    data-e2e="analysis-picker-backdrop"
    @click.self="emit('close')"
  >
    <div
      class="picker-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="analysis-picker-title"
      data-e2e="analysis-picker-modal"
    >
      <header class="picker-header">
        <div class="picker-heading">
          <h2 id="analysis-picker-title" class="picker-title">
            {{ t('docs.selectAnalysisTitle', { name: filename }) }}
          </h2>
          <p class="picker-subtitle">{{ t('docs.selectAnalysisSubtitle') }}</p>
        </div>
        <button
          type="button"
          class="picker-close"
          :title="t('docs.closeModal')"
          :aria-label="t('docs.closeModal')"
          data-e2e="analysis-picker-close"
          @click="emit('close')"
        >
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M5 5l10 10M15 5L5 15" stroke-linecap="round" />
          </svg>
        </button>
      </header>

      <ul class="picker-list" data-e2e="analysis-picker-list">
        <li v-for="analysis in analyses" :key="analysis.id">
          <button
            type="button"
            class="picker-option"
            :class="{ active: analysis.id === currentAnalysisId }"
            data-e2e="analysis-picker-option"
            :data-analysis-id="analysis.id"
            @click="emit('select', analysis.id)"
          >
            <div class="option-main">
              <div class="option-date-row">
                <span class="option-date">{{ formatDate(analysis.createdAt) }}</span>
                <span v-if="analysis.id === currentAnalysisId" class="option-current">{{
                  t('analyses.currentAnalysisBadge')
                }}</span>
              </div>
              <span class="option-id">{{ shortenId(analysis.id) }}</span>
            </div>
            <div class="option-right">
              <span
                class="option-status"
                :class="`option-status--${analysis.status.toLowerCase()}`"
                :title="analysis.errorMessage ?? undefined"
              >
                {{ getStatusLabel(analysis) }}
              </span>
              <span class="option-arrow" aria-hidden="true">→</span>
            </div>
          </button>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'
import type { AnalysisSummary } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import {
  formatAnalysisDate as formatDate,
  formatAnalysisStatusLabel,
  shortenAnalysisText,
} from '../library'

const props = defineProps<{
  open: boolean
  filename: string
  analyses: AnalysisSummary[]
  currentAnalysisId?: string
}>()

const emit = defineEmits<{
  (e: 'select', analysisId: string): void
  (e: 'close'): void
}>()

const { t } = useI18n()

function shortenId(id: string): string {
  return shortenAnalysisText(id, 10)
}

function getStatusLabel(analysis: AnalysisSummary): string {
  return formatAnalysisStatusLabel(analysis, Date.now(), (percent) =>
    t('analyses.statusPercent', { percent }),
  )
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') {
    emit('close')
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      window.addEventListener('keydown', onKeydown)
    } else {
      window.removeEventListener('keydown', onKeydown)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<style scoped>
.picker-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(9, 9, 11, 0.72);
  backdrop-filter: blur(4px);
}

.picker-dialog {
  width: 100%;
  max-width: 520px;
  max-height: min(80vh, 560px);
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
  overflow: hidden;
}

.picker-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid var(--border);
}

.picker-heading {
  min-width: 0;
}

.picker-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker-subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--text-secondary);
}

.picker-close {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  cursor: pointer;
}

.picker-close:hover {
  border-color: var(--accent);
  color: var(--text);
}

.picker-close svg {
  width: 15px;
  height: 15px;
}

.picker-list {
  list-style: none;
  margin: 0;
  padding: 12px 16px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
}

.picker-option {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text);
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--transition),
    background var(--transition);
}

.picker-option:hover,
.picker-option.active {
  border-color: var(--accent);
  background: var(--bg-hover);
}

.option-main {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.option-date-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.option-current {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--accent);
}

.option-date {
  font-size: 13px;
  font-weight: 500;
  color: var(--text);
}

.option-id {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  color: var(--text-secondary);
}

.option-right {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.option-status {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--border);
  color: var(--text-secondary);
  background: var(--bg-surface);
}

.option-status--completed {
  color: var(--success);
  border-color: color-mix(in srgb, var(--success) 45%, var(--border));
}

.option-status--running,
.option-status--pending {
  color: var(--info);
  border-color: color-mix(in srgb, var(--info) 45%, var(--border));
}

.option-status--failed {
  color: var(--error);
  border-color: color-mix(in srgb, var(--error) 45%, var(--border));
}

.option-arrow {
  font-size: 14px;
  color: var(--accent);
}
</style>
