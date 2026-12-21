<template>
  <div
    v-if="ingestionEnabled && ingestionStore.available"
    class="opensearch-status"
    data-e2e="opensearch-status"
    :title="
      ingestionStore.opensearchConnected
        ? t('ingestion.opensearchConnected')
        : t('ingestion.opensearchDisconnected')
    "
  >
    <span
      class="status-dot"
      :class="ingestionStore.opensearchConnected ? 'connected' : 'disconnected'"
    />
    <span class="status-label ui-mono">OpenSearch</span>
  </div>
</template>

<script setup lang="ts">
/**
 * Whether the search index answers, when ingestion is on. Display only: the
 * app polls the status once, whichever navigation shows it.
 */
import { computed } from 'vue'
import { useFeatureFlagStore } from '../../features/feature-flags/store'
import { useIngestionStore } from '../../features/ingestion/store'
import { useI18n } from '../i18n'

const featureStore = useFeatureFlagStore()
const ingestionStore = useIngestionStore()
const ingestionEnabled = computed(() => featureStore.isEnabled('ingestion'))
const { t } = useI18n()
</script>

<style scoped>
.opensearch-status {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
  cursor: default;
}

.status-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.status-dot.connected {
  background: var(--success);
}

.status-dot.disconnected {
  background: var(--error);
}

.status-label {
  color: var(--text-muted);
}
</style>
