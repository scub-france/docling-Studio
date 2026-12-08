<template>
  <div class="composer">
    <!-- One framed field: the question on top, the model and Run under it. -->
    <div class="composer-field">
      <textarea
        v-model="query"
        class="composer-input"
        rows="2"
        :placeholder="t('ask.placeholder')"
        :aria-label="t('ask.placeholder')"
        data-e2e="ask-composer-input"
        @keydown.enter.exact.prevent="submit"
      />
      <div class="composer-row">
        <input
          v-model="model"
          class="composer-model"
          :placeholder="t('ask.modelPlaceholder')"
          :aria-label="t('ask.modelPlaceholder')"
          data-e2e="ask-composer-model"
        />
        <button
          type="button"
          class="ui-btn ui-btn--primary ui-btn--sm"
          :disabled="!!reason"
          :title="reason || t('ask.run')"
          data-e2e="ask-run-btn"
          @click="submit"
        >
          {{ t('ask.run') }}
          <svg class="run-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </button>
      </div>
    </div>
    <div v-if="reason" class="composer-reason" data-e2e="ask-run-reason">{{ reason }}</div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from '../../../shared/i18n'

const props = defineProps<{
  docLoaded: boolean
  running: boolean
}>()

const emit = defineEmits<{ run: [query: string, model: string | undefined] }>()

const { t } = useI18n()

const query = ref('')
const model = ref('')

// Disabled-reason precedence (handoff-binding): document not ready → run in
// progress → blank query. Exactly one reason is shown; null means enabled.
const reason = computed<string | null>(() => {
  if (!props.docLoaded) return t('ask.reasonNoDoc')
  if (props.running) return t('ask.reasonRunning')
  if (!query.value.trim()) return t('ask.reasonEmpty')
  return null
})

function submit(): void {
  if (reason.value) return
  emit('run', query.value.trim(), model.value.trim() || undefined)
  query.value = ''
}
</script>

<style scoped>
.composer {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px 14px;
  border-top: 1px solid var(--border);
  background: var(--bg-surface);
}

/* The frame lights up as soon as either field inside it has the focus. */
.composer-field {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  transition:
    border-color var(--transition),
    box-shadow var(--transition);
}
.composer-field:hover {
  border-color: var(--text-faint);
}
.composer-field:focus-within {
  border-color: var(--accent);
  box-shadow: var(--focus-ring);
}

.composer-input {
  width: 100%;
  min-height: 52px;
  padding: 10px 12px 4px;
  border: 0;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  line-height: 1.5;
  resize: none;
}
.composer-input:focus {
  outline: none;
}
.composer-input::placeholder,
.composer-model::placeholder {
  color: var(--text-muted);
}

.composer-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 6px 6px 8px;
}

.composer-model {
  flex: 1;
  min-width: 0;
  height: 28px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 11px;
  transition: border-color var(--transition);
}
.composer-model:hover {
  border-color: var(--border-light);
}
.composer-model:focus {
  border-color: var(--accent);
  outline: none;
}

.run-icon {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.composer-reason {
  padding: 0 4px;
  color: var(--text-muted);
  font-size: 11.5px;
}

@media (prefers-reduced-motion: reduce) {
  .composer-field,
  .composer-model {
    transition: none;
  }
}
</style>
