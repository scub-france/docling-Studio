<template>
  <section
    v-if="canManage"
    class="api-keys-section ui-card"
    aria-labelledby="api-keys-heading"
    data-e2e="api-keys-section"
  >
    <header class="section-header">
      <div class="section-title-group">
        <h2 id="api-keys-heading" class="section-title">{{ t('apiKeys.title') }}</h2>
        <span class="ui-chip" data-e2e="api-keys-active-count">
          {{ t('apiKeys.activeCount', { n: store.activeCount }) }}
        </span>
      </div>

      <div class="section-controls">
        <label class="revoked-toggle">
          <input
            type="checkbox"
            class="ui-switch-input"
            :checked="store.includeRevoked"
            :disabled="store.loading"
            data-e2e="api-keys-include-revoked"
            @change="onToggleIncludeRevoked"
          />
          <span class="ui-switch ui-switch--compact" aria-hidden="true" />
          <span class="revoked-toggle-label">{{ t('apiKeys.showRevoked') }}</span>
        </label>

        <button
          type="button"
          class="ui-btn ui-btn--sm"
          data-e2e="api-keys-create-btn"
          @click="openCreateModal"
        >
          <svg class="ui-icon ui-icon--13 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
            <line x1="12" y1="5" x2="12" y2="19" />
            <line x1="5" y1="12" x2="19" y2="12" />
          </svg>
          {{ t('apiKeys.createBtn') }}
        </button>
      </div>
    </header>

    <div class="section-body">
      <p class="section-intro">{{ t('apiKeys.subtitle') }}</p>

      <p
        v-if="authStore.isSingleUser"
        class="notice"
        role="note"
        data-e2e="api-keys-single-user-notice"
      >
        {{ t('apiKeys.singleUserNotice') }}
      </p>

      <div
        v-if="store.loadError || store.actionError"
        class="notice error"
        role="alert"
        data-e2e="api-keys-error"
      >
        {{ store.loadError || store.actionError }}
      </div>

      <p
        v-if="store.loading && !store.keys.length"
        class="state-note"
        role="status"
        data-e2e="api-keys-loading"
      >
        <span class="ui-spinner" aria-hidden="true" />
        {{ t('apiKeys.loading') }}
      </p>

      <div v-else-if="!store.keys.length" class="empty-state" data-e2e="api-keys-empty">
        <p class="empty-title">{{ t('apiKeys.emptyTitle') }}</p>
        <p class="empty-hint">{{ t('apiKeys.emptyHint') }}</p>
      </div>

      <ul v-else class="keys-list" data-e2e="api-keys-list">
        <li
          v-for="key in store.keys"
          :key="key.id"
          class="key-row"
          :class="{ 'key-row--inactive': getStatus(key) !== 'active' }"
          data-e2e="api-key-row"
          :data-key-id="key.id"
        >
          <div class="key-main">
            <div class="key-head">
              <span class="key-name" data-e2e="api-key-name">{{ key.name }}</span>
              <code class="key-prefix ui-mono" data-e2e="api-key-prefix">{{ key.keyPrefix }}…</code>
              <span
                class="ui-chip"
                :class="statusChipClass(key)"
                :data-status="getStatus(key)"
                data-e2e="api-key-status"
              >
                <span v-if="getStatus(key) === 'active'" class="ui-chip__dot" aria-hidden="true" />
                {{ statusLabel(key) }}
              </span>
              <span
                class="ui-chip"
                :class="{ 'ui-chip--info': Boolean(key.workspaceId) }"
                data-e2e="api-key-scope"
              >
                {{ formatScope(key.workspaceId) }}
              </span>
            </div>

            <div class="key-permissions" data-e2e="api-key-permissions">
              <span
                v-for="perm in key.allowedPermissions"
                :key="perm"
                class="ui-chip ui-chip--label perm-badge"
                data-e2e="api-key-permission-badge"
              >
                {{ perm }}
              </span>
            </div>

            <div class="key-meta">
              <span data-e2e="api-key-created">
                {{ t('apiKeys.createdAt', { date: formatDate(key.createdAt) }) }}
              </span>
              <span aria-hidden="true">·</span>
              <span data-e2e="api-key-expires">
                {{
                  key.expiresAt
                    ? t('apiKeys.expiresAt', { date: formatDate(key.expiresAt) })
                    : t('apiKeys.noExpiry')
                }}
              </span>
              <template v-if="key.revokedAt">
                <span aria-hidden="true">·</span>
                <span data-e2e="api-key-revoked">
                  {{ t('apiKeys.revokedAt', { date: formatDate(key.revokedAt) }) }}
                </span>
              </template>
            </div>
          </div>

          <div v-if="!key.revokedAt" class="key-actions">
            <div
              v-if="confirmingRevokeId === key.id"
              class="revoke-confirm"
              role="group"
              :aria-label="t('apiKeys.revokeConfirmAria', { name: key.name })"
              data-e2e="api-key-revoke-confirm-box"
            >
              <span class="revoke-confirm-text">{{ t('apiKeys.revokeConfirmPrompt') }}</span>
              <button
                type="button"
                class="ui-btn ui-btn--danger ui-btn--sm"
                :disabled="store.revokingId === key.id"
                data-e2e="api-key-revoke-confirm"
                @click="confirmRevoke(key.id)"
              >
                {{
                  store.revokingId === key.id
                    ? t('apiKeys.revoking')
                    : t('apiKeys.revokeConfirmBtn')
                }}
              </button>
              <button
                type="button"
                class="ui-btn ui-btn--ghost ui-btn--sm"
                :disabled="store.revokingId === key.id"
                data-e2e="api-key-revoke-cancel"
                @click="confirmingRevokeId = null"
              >
                {{ t('apiKeys.cancel') }}
              </button>
            </div>

            <button
              v-else
              type="button"
              class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--sm"
              :disabled="store.revokingId === key.id"
              :aria-label="t('apiKeys.revokeAria', { name: key.name })"
              data-e2e="api-key-revoke-btn"
              @click="confirmingRevokeId = key.id"
            >
              {{ t('apiKeys.revoke') }}
            </button>
          </div>
        </li>
      </ul>
    </div>

    <ApiKeyCreateModal
      v-if="showCreateModal"
      :workspaces="collabStore.workspaces"
      @close="closeCreateModal"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useCollaborationStore } from '@/features/collaboration'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import { useApiKeysStore } from '../store'
import { getApiKeyStatus, type ApiKeyMetadata, type ApiKeyStatus } from '../types'
import ApiKeyCreateModal from './ApiKeyCreateModal.vue'

const { t } = useI18n()
const authStore = useAuthStore()
const collabStore = useCollaborationStore()
const store = useApiKeysStore()

const showCreateModal = ref(false)
const confirmingRevokeId = ref<string | null>(null)

const canManage = computed(() => authStore.can('org:manage'))

async function loadData(): Promise<void> {
  await Promise.all([store.load(), collabStore.loadWorkspaces()])
}

watch(
  () => [canManage.value, authStore.principal?.orgId ?? null, authStore.principal?.userId ?? null],
  ([allowed], prev) => {
    confirmingRevokeId.value = null
    if (!allowed) {
      showCreateModal.value = false
      store.reset()
      return
    }
    const orgOrUserChanged =
      !prev || prev[0] !== allowed || prev[1] !== (authStore.principal?.orgId ?? null)
    if (orgOrUserChanged) {
      void loadData()
    }
  },
  { immediate: true },
)

function openCreateModal(): void {
  store.actionError = null
  store.clearNewlyCreatedToken()
  showCreateModal.value = true
}

function closeCreateModal(): void {
  showCreateModal.value = false
  store.clearNewlyCreatedToken()
}

function onToggleIncludeRevoked(event: Event): void {
  const checked = (event.target as HTMLInputElement).checked
  confirmingRevokeId.value = null
  void store.setIncludeRevoked(checked)
}

async function confirmRevoke(tokenId: string): Promise<void> {
  try {
    await store.revoke(tokenId)
    confirmingRevokeId.value = null
  } catch {
    // Error message is exposed through `store.actionError`.
  }
}

function getStatus(key: ApiKeyMetadata): ApiKeyStatus {
  return getApiKeyStatus(key)
}

function statusChipClass(key: ApiKeyMetadata): string {
  const status = getStatus(key)
  if (status === 'active') return 'ui-chip--success'
  if (status === 'revoked') return 'ui-chip--error'
  return 'ui-chip--warning'
}

function statusLabel(key: ApiKeyMetadata): string {
  const status = getStatus(key)
  if (status === 'active') return t('apiKeys.status.active')
  if (status === 'revoked') return t('apiKeys.status.revoked')
  return t('apiKeys.status.expired')
}

function formatScope(workspaceId: string | null): string {
  if (!workspaceId) return t('apiKeys.scope.orgWide')
  return collabStore.workspaceById.get(workspaceId)?.name ?? workspaceId
}

function formatDate(iso: string): string {
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return iso
  try {
    return new Intl.DateTimeFormat(appLocale.value, { dateStyle: 'medium' }).format(parsed)
  } catch {
    return parsed.toISOString().slice(0, 10)
  }
}

onBeforeUnmount(() => {
  store.clearNewlyCreatedToken()
})
</script>

<style scoped>
.api-keys-section {
  overflow: hidden;
}

.section-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  min-height: 52px;
  padding: 10px 16px 10px 20px;
  border-bottom: 1px solid var(--border);
}

.section-title-group {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.section-title {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
  letter-spacing: -0.006em;
}

.section-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.revoked-toggle {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  user-select: none;
}

.revoked-toggle-label {
  white-space: nowrap;
}

.section-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 20px 20px;
}

.section-intro {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.5;
}

.notice {
  padding: 9px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 13px;
}

.notice.error {
  border-color: transparent;
  background: var(--error-muted);
  color: var(--error);
}

.state-note {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 8px 0;
  color: var(--text-muted);
  font-size: 13px;
}

.empty-state {
  padding: 20px 16px;
  border: 1px dashed var(--border-light);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  text-align: center;
}

.empty-title {
  margin: 0;
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
}

.empty-hint {
  margin: 4px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.keys-list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  list-style: none;
  overflow: hidden;
}

.key-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.key-row:last-child {
  border-bottom: 0;
}

.key-row--inactive {
  background: var(--bg-elevated);
}

.key-row--inactive .key-name {
  color: var(--text-secondary);
}

.key-main {
  display: flex;
  flex: 1 1 320px;
  min-width: 0;
  flex-direction: column;
  gap: 8px;
}

.key-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.key-name {
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.key-prefix {
  padding: 2px 7px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
}

.key-permissions {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.perm-badge {
  text-transform: none;
  letter-spacing: 0.01em;
}

.key-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  color: var(--text-muted);
  font-size: 12px;
}

.key-actions {
  display: flex;
  flex: none;
  align-items: center;
}

.revoke-confirm {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.revoke-confirm-text {
  color: var(--error);
  font-size: 12px;
  font-weight: 500;
}
</style>
