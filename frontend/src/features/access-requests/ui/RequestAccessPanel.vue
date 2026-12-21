<template>
  <div v-if="status && status.access === 'none'" class="request-access" data-e2e="request-access">
    <p
      v-if="latest && latest.status === 'pending'"
      class="request-access-status"
      role="status"
      data-e2e="request-access-pending"
    >
      {{ t('accessRequest.pendingStatus', { date: formatDate(latest.createdAt) }) }}
    </p>
    <template v-else-if="status.canRequest">
      <p
        v-if="latest && latest.status === 'denied'"
        class="request-access-status request-access-status--denied"
        data-e2e="request-access-denied"
      >
        {{ t('accessRequest.deniedStatus') }}
      </p>
      <label class="request-access-label" :for="messageId">
        {{ t('accessRequest.messageLabel') }}
      </label>
      <textarea
        :id="messageId"
        v-model="message"
        class="ui-textarea request-access-message"
        rows="3"
        :maxlength="MESSAGE_MAX"
        :placeholder="t('accessRequest.messagePlaceholder')"
        data-e2e="request-access-message"
      />
      <button
        type="button"
        class="ui-btn ui-btn--primary"
        data-e2e="request-access-btn"
        :disabled="submitting"
        @click="submit"
      >
        {{ submitting ? t('accessRequest.sending') : t('accessRequest.request') }}
      </button>
    </template>
    <p v-if="error" class="request-access-error" role="alert" data-e2e="request-access-error">
      {{ error }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from '@/shared/i18n'
import { createAccessRequest, fetchDocumentAccessStatus } from '../api'
import { useAccessRequestStore } from '../store'
import type { AccessRequest, DocumentAccessStatus } from '../types'

const MESSAGE_MAX = 1000

const props = defineProps<{ documentId: string }>()
const emit = defineEmits<{ status: [DocumentAccessStatus | null] }>()

const { t } = useI18n()
const store = useAccessRequestStore()

const status = ref<DocumentAccessStatus | null>(null)
const message = ref('')
const submitting = ref(false)
const error = ref<string | null>(null)
const messageId = computed(() => `request-access-message-${props.documentId}`)
const latest = computed<AccessRequest | null>(() => status.value?.request ?? null)

function formatDate(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleDateString()
}

async function load(): Promise<void> {
  error.value = null
  const requestedId = props.documentId
  try {
    const next = await fetchDocumentAccessStatus(requestedId)
    if (requestedId !== props.documentId) return
    status.value = next
  } catch {
    // 404: unknown id or another organization — stay a plain "not found".
    if (requestedId !== props.documentId) return
    status.value = null
  }
  emit('status', status.value)
}

async function submit(): Promise<void> {
  if (!status.value) return
  submitting.value = true
  error.value = null
  try {
    const created = await createAccessRequest(props.documentId, message.value)
    status.value = { ...status.value, canRequest: false, request: created }
    store.rememberMine(created)
    message.value = ''
  } catch (e) {
    const msg = (e as Error).message || ''
    error.value = msg.startsWith('429')
      ? t('accessRequest.rateLimited')
      : msg.startsWith('409')
        ? t('accessRequest.alreadyPending')
        : t('accessRequest.error')
  } finally {
    submitting.value = false
  }
}

onMounted(load)
watch(
  () => props.documentId,
  () => {
    status.value = null
    message.value = ''
    void load()
  },
)
</script>

<style scoped>
.request-access {
  display: flex;
  width: 100%;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  text-align: left;
}

.request-access-label {
  color: var(--text-secondary);
  font-size: 12px;
}

.request-access-message {
  width: 100%;
  resize: vertical;
}

.request-access-status {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
  text-align: center;
}

.request-access-status--denied {
  color: var(--text-muted);
}

.request-access-error {
  margin: 0;
  color: var(--error);
  font-size: 12px;
}
</style>
