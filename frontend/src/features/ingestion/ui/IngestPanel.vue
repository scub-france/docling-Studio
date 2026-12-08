<template>
  <div class="ingest-panel" data-e2e="ingest-panel">
    <!-- Unavailable state -->
    <div v-if="!ingestionStore.available" class="ui-empty ingest-empty">
      <span class="ui-empty__icon" aria-hidden="true">
        <svg
          class="empty-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7.5v5M12 16h.01" />
        </svg>
      </span>
      <p>{{ t('ingestion.unavailable') }}</p>
    </div>

    <!-- Ready to ingest -->
    <template v-else>
      <!-- Summary -->
      <div class="ui-card ingest-summary">
        <div class="summary-row">
          <span class="summary-label">{{ t('ingestion.document') }}</span>
          <span class="summary-value" :title="documentName">{{ documentName }}</span>
        </div>
        <div class="summary-row">
          <span class="summary-label">{{ t('ingestion.chunkCount') }}</span>
          <span class="summary-value summary-mono">{{ chunkCount }}</span>
        </div>
      </div>

      <!-- Stepper -->
      <div v-if="ingestionStore.currentStep" class="ingestion-stepper">
        <div
          class="step"
          :class="{
            active: ingestionStore.currentStep === 'embedding',
            done:
              ingestionStore.currentStep === 'indexing' || ingestionStore.currentStep === 'done',
          }"
        >
          <span class="step-dot" />
          <span class="step-label">{{ t('ingestion.stepEmbedding') }}</span>
        </div>
        <div
          class="step-line"
          :class="{
            done:
              ingestionStore.currentStep === 'indexing' || ingestionStore.currentStep === 'done',
          }"
        />
        <div
          class="step"
          :class="{
            active: ingestionStore.currentStep === 'indexing',
            done: ingestionStore.currentStep === 'done',
          }"
        >
          <span class="step-dot" />
          <span class="step-label">{{ t('ingestion.stepIndexing') }}</span>
        </div>
        <div class="step-line" :class="{ done: ingestionStore.currentStep === 'done' }" />
        <div
          class="step"
          :class="{
            active: ingestionStore.currentStep === 'done',
            done: ingestionStore.currentStep === 'done',
          }"
        >
          <span class="step-dot" />
          <span class="step-label">{{ t('ingestion.stepDone') }}</span>
        </div>
      </div>

      <!-- Error -->
      <div v-if="ingestionStore.error" class="ingest-banner ingest-error" role="alert">
        {{ ingestionStore.error }}
      </div>

      <!-- Success -->
      <div v-if="ingestionStore.currentStep === 'done'" class="ingest-banner ingest-success">
        <svg
          class="success-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="m8.5 12 2.5 2.5 4.5-5" />
        </svg>
        <span>{{ t('ingestion.successMessage') }}</span>
      </div>

      <!-- Action: the one orange button of the Ingest screen -->
      <button
        type="button"
        class="ui-btn ui-btn--primary ingest-btn"
        data-e2e="ingest-btn"
        :disabled="ingestionStore.ingesting || !analysisId"
        @click="runIngestion"
      >
        <span v-if="ingestionStore.ingesting" class="spinner-inline" aria-hidden="true" />
        <svg
          v-else
          class="btn-icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3" />
        </svg>
        {{ ingestionStore.ingesting ? t('ingestion.ingesting') : t('ingestion.ingest') }}
      </button>
    </template>
  </div>
</template>

<script setup lang="ts">
import { useIngestionStore } from '../store'
import { useI18n } from '../../../shared/i18n'

const props = defineProps<{
  analysisId: string | null
  documentName: string
  chunkCount: number
}>()

const ingestionStore = useIngestionStore()
const { t } = useI18n()

async function runIngestion() {
  if (!props.analysisId) return
  await ingestionStore.ingest(props.analysisId)
}
</script>

<style scoped>
.ingest-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  height: 100%;
  padding: 20px;
}

.ingest-empty {
  flex: 1;
  justify-content: center;
}

.empty-icon {
  width: 20px;
  height: 20px;
}

/* Summary */
.ingest-summary {
  display: flex;
  flex-direction: column;
  padding: 4px 14px;
}

.summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 40px;
}

.summary-row + .summary-row {
  border-top: 1px solid var(--border);
}

.summary-label {
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 500;
}

.summary-value {
  min-width: 0;
  overflow: hidden;
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.summary-mono {
  font-family: var(--font-mono);
  font-size: 12px;
}

/* Stepper: state words in mono, the running step breathes. */
.ingestion-stepper {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 8px 0;
}

.step {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 8px;
}

.step-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--border-light);
  transition: background-color 200ms var(--ease-out);
}

.step.active .step-dot {
  background: var(--accent);
  animation: step-breathe 1.6s ease-in-out infinite;
}

.step.done .step-dot {
  background: var(--success);
  animation: none;
}

.step-label {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 500;
}

.step.active .step-label {
  color: var(--accent-text);
}

.step.done .step-label {
  color: var(--success);
}

.step-line {
  width: 32px;
  height: 1px;
  background: var(--border-light);
  transition: background-color 200ms var(--ease-out);
}

.step-line.done {
  background: var(--success);
}

@keyframes step-breathe {
  50% {
    transform: scale(1.3);
    opacity: 0.7;
  }
}

/* Banners: the status tint, its colour as text. */
.ingest-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius);
  font-size: 13px;
  line-height: 1.5;
}

.ingest-error {
  background: var(--error-muted);
  color: var(--error);
}

.ingest-success {
  background: var(--success-muted);
  color: var(--success);
  font-weight: 500;
}

.success-icon {
  flex-shrink: 0;
  width: 16px;
  height: 16px;
}

.ingest-btn {
  width: 100%;
}

.btn-icon {
  width: 15px;
  height: 15px;
}

/* Spinner in the button's own ink. */
.spinner-inline {
  width: 13px;
  height: 13px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@media (prefers-reduced-motion: reduce) {
  .step-dot,
  .step-line {
    transition: none;
  }
  .step.active .step-dot {
    animation: none;
  }
}
</style>
