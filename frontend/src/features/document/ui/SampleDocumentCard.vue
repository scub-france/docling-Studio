<template>
  <section
    v-if="sample && canWrite"
    class="sample-card ui-card"
    :aria-label="t('sample.region')"
    data-e2e="sample-card"
  >
    <div class="sample-thumb" aria-hidden="true">
      <img :src="SAMPLE_THUMBNAIL_URL" alt="" width="150" height="194" />
    </div>
    <div class="sample-body">
      <div class="sample-tags">
        <span class="ui-chip ui-chip--info">{{ t('sample.chip') }}</span>
        <span class="ui-mono sample-included">{{ t('sample.included') }}</span>
      </div>
      <h2 class="sample-title" data-e2e="sample-title">{{ sample.title }}</h2>
      <p class="ui-mono sample-facts" data-e2e="sample-facts">
        {{
          t('sample.facts', {
            pages: sample.pageCount,
            tables: sample.tableCount,
            pictures: sample.pictureCount,
          })
        }}
      </p>
      <p class="sample-lead">{{ t('sample.lead') }}</p>
      <p v-if="failed" class="sample-error" role="alert" data-e2e="sample-error">
        {{ t('sample.failed') }}
      </p>
      <div class="sample-actions">
        <button
          type="button"
          class="ui-btn ui-btn--primary"
          :disabled="opening"
          data-e2e="sample-open"
          @click="open"
        >
          <span v-if="opening" class="ui-spinner" aria-hidden="true" />
          {{ opening ? t('sample.opening') : t('sample.open') }}
        </button>
        <button
          type="button"
          class="sample-dismiss"
          :disabled="opening"
          data-e2e="sample-dismiss"
          @click="emit('dismiss')"
        >
          {{ t('sample.dismiss') }}
        </button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useAuthStore } from '@/features/auth'
import { SAMPLE_THUMBNAIL_URL, fetchSampleDocument, openSampleDocument } from '../api'
import { useI18n } from '../../../shared/i18n'
import type { OpenedSample, SampleDocument } from '../../../shared/types'

const emit = defineEmits<{
  opened: [sample: OpenedSample]
  dismiss: []
}>()

const { t } = useI18n()
const authStore = useAuthStore()
const canWrite = computed(() => authStore.can('document:write'))

// Nothing shows until the sample is described: a card without its title
// would only be a button to something unknown.
const sample = ref<SampleDocument | null>(null)
const opening = ref(false)
const failed = ref(false)

async function open(): Promise<void> {
  if (!canWrite.value) return
  opening.value = true
  failed.value = false
  try {
    emit('opened', await openSampleDocument())
  } catch (error) {
    console.error('Failed to open the sample document', error)
    failed.value = true
  } finally {
    opening.value = false
  }
}

onMounted(async () => {
  try {
    sample.value = await fetchSampleDocument()
  } catch (error) {
    console.error('Failed to load the sample document', error)
  }
})
</script>

<style scoped>
.sample-card {
  display: flex;
  gap: 24px;
  padding: 24px;
  box-shadow: var(--shadow-md);
  text-align: left;
}

/* The first page of the paper, laid on the same dotted ground as the scene. */
.sample-thumb {
  flex: none;
  align-self: flex-start;
  padding: 14px;
  border-radius: var(--radius);
  background-color: var(--bg-elevated);
  background-image: radial-gradient(var(--border-light) 1px, transparent 1px);
  background-size: 14px 14px;
}

.sample-thumb img {
  display: block;
  width: 150px;
  height: auto;
  border-radius: 3px;
  background: var(--page-bg);
  box-shadow:
    0 8px 20px -10px rgba(24, 24, 27, 0.35),
    0 0 0 1px rgba(24, 24, 27, 0.06);
}

.sample-body {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 10px;
}

.sample-tags {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sample-included {
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.sample-title {
  margin: 0;
  color: var(--text);
  font-size: 19px;
  font-weight: 600;
  letter-spacing: -0.015em;
  line-height: 1.3;
}

.sample-facts {
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.sample-lead {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.55;
}

.sample-error {
  margin: 0;
  color: var(--error);
  font-size: 13px;
}

.sample-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  margin-top: auto;
  padding-top: 6px;
}

.sample-dismiss {
  padding: 0;
  border: 0;
  background: none;
  color: var(--text-muted);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
}

.sample-dismiss:hover:not(:disabled) {
  color: var(--text);
  text-decoration: underline;
}

.sample-dismiss:focus-visible {
  border-radius: 4px;
  outline: none;
  box-shadow: var(--focus-ring);
}

@media (max-width: 640px) {
  .sample-card {
    flex-direction: column;
  }
}
</style>
