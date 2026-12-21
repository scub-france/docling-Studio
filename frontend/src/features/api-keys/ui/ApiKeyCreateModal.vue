<template>
  <Teleport to="body">
    <div class="api-key-modal-backdrop" data-e2e="api-key-create-modal" @click.self="closeModal">
      <div
        class="api-key-modal ui-pop"
        role="dialog"
        aria-modal="true"
        aria-labelledby="api-key-modal-title"
      >
        <header class="api-key-modal-header">
          <h3 id="api-key-modal-title" class="api-key-modal-title">
            {{ isRevealStep ? t('apiKeys.reveal.title') : t('apiKeys.create.title') }}
          </h3>
          <CloseButton
            class="api-key-modal-close"
            :label="t('apiKeys.close')"
            data-e2e="api-key-modal-close"
            @click="closeModal"
          />
        </header>

        <!-- Step 2: One-time plaintext secret reveal -->
        <div
          v-if="isRevealStep && store.newlyCreatedToken"
          class="api-key-modal-body"
          data-e2e="api-key-secret-reveal"
        >
          <div class="secret-warning" role="alert" data-e2e="api-key-secret-warning">
            <svg
              class="ui-icon ui-icon--16 ui-icon--regular secret-warning-icon"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path
                d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"
              />
              <line x1="12" y1="9" x2="12" y2="13" />
              <line x1="12" y1="17" x2="12.01" y2="17" />
            </svg>
            <div class="secret-warning-copy">
              <strong>{{ t('apiKeys.reveal.warningTitle') }}</strong>
              <p>{{ t('apiKeys.reveal.warningBody') }}</p>
            </div>
          </div>

          <div v-if="store.newlyCreatedKey" class="reveal-summary">
            <span class="reveal-key-name">{{ store.newlyCreatedKey.name }}</span>
            <span
              class="ui-chip"
              :class="{ 'ui-chip--info': Boolean(store.newlyCreatedKey.workspaceId) }"
              data-e2e="api-key-reveal-scope"
            >
              {{ revealScopeLabel }}
            </span>
          </div>

          <div class="field-group">
            <span class="ui-label">{{ t('apiKeys.reveal.tokenLabel') }}</span>
            <div class="secret-box">
              <code class="secret-token ui-mono" data-e2e="api-key-secret-value">{{
                store.newlyCreatedToken
              }}</code>
              <button
                type="button"
                class="ui-btn ui-btn--sm"
                data-e2e="api-key-copy-btn"
                @click="copySecret"
              >
                <svg
                  class="ui-icon ui-icon--14 ui-icon--regular"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                >
                  <rect x="9" y="9" width="13" height="13" rx="2" />
                  <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                </svg>
                {{ copied ? t('apiKeys.reveal.copied') : t('apiKeys.reveal.copy') }}
              </button>
            </div>
            <p v-if="copyFailed" class="field-hint field-hint--error" role="status">
              {{ t('apiKeys.reveal.copyFailed') }}
            </p>
          </div>

          <div class="form-actions">
            <button
              type="button"
              class="ui-btn ui-btn--primary"
              data-e2e="api-key-secret-done-btn"
              @click="closeModal"
            >
              {{ t('apiKeys.reveal.done') }}
            </button>
          </div>
        </div>

        <!-- Step 1: Create API key form -->
        <form v-else class="api-key-modal-body" @submit.prevent="onSubmit">
          <p v-if="errorMessage" class="modal-error" role="alert" data-e2e="api-key-create-error">
            {{ errorMessage }}
          </p>

          <div class="field-group">
            <label class="ui-label" for="api-key-name">{{ t('apiKeys.create.name') }}</label>
            <input
              id="api-key-name"
              v-model="name"
              type="text"
              class="ui-input"
              maxlength="120"
              required
              :placeholder="t('apiKeys.create.namePlaceholder')"
              :disabled="store.creating"
              data-e2e="api-key-name-input"
            />
          </div>

          <div class="field-group">
            <label class="ui-label" for="api-key-workspace">
              {{ t('apiKeys.create.workspace') }}
            </label>
            <select
              id="api-key-workspace"
              v-model="workspaceId"
              class="ui-select"
              :disabled="store.creating"
              data-e2e="api-key-workspace-select"
            >
              <option value="">{{ t('apiKeys.create.workspaceOrgWide') }}</option>
              <option v-for="ws in workspaces" :key="ws.id" :value="ws.id">
                {{
                  ws.visibility === 'restricted'
                    ? `${ws.name} (${t('workspaces.visibility.restricted')})`
                    : ws.name
                }}
              </option>
            </select>
            <p class="field-hint">{{ t('apiKeys.create.workspaceHint') }}</p>
          </div>

          <fieldset class="perm-fieldset" :disabled="store.creating">
            <legend class="ui-label perm-legend">
              <span>{{ t('apiKeys.create.permissions') }}</span>
              <span class="ui-chip" data-e2e="api-key-selected-perm-count">
                {{ t('apiKeys.create.selectedCount', { n: selectedPermissions.length }) }}
              </span>
            </legend>
            <p class="field-hint perm-hint">{{ t('apiKeys.create.permissionsHint') }}</p>

            <div class="perm-groups">
              <div v-for="group in API_KEY_PERMISSION_GROUPS" :key="group.id" class="perm-group">
                <span class="ui-section-title perm-group-title">{{ t(group.labelKey) }}</span>
                <div class="perm-grid">
                  <label
                    v-for="perm in group.permissions"
                    :key="perm"
                    class="perm-option"
                    :class="{ 'perm-option--checked': selectedPermissions.includes(perm) }"
                  >
                    <input
                      type="checkbox"
                      class="perm-checkbox"
                      :value="perm"
                      :checked="selectedPermissions.includes(perm)"
                      :data-e2e="`api-key-perm-${perm}`"
                      @change="togglePermission(perm)"
                    />
                    <span class="perm-option-text">
                      <span class="perm-label">{{ t(`apiKeys.perm.${perm}`) }}</span>
                      <code class="perm-code ui-mono">{{ perm }}</code>
                    </span>
                  </label>
                </div>
              </div>
            </div>
          </fieldset>

          <div class="field-group">
            <label class="ui-label" for="api-key-expires">{{ t('apiKeys.create.expires') }}</label>
            <input
              id="api-key-expires"
              v-model="expiresDate"
              type="date"
              class="ui-input date-input"
              :min="minExpiryDate"
              :disabled="store.creating"
              data-e2e="api-key-expires-input"
            />
            <p class="field-hint">{{ t('apiKeys.create.expiresHint') }}</p>
          </div>

          <div class="form-actions">
            <button
              type="button"
              class="ui-btn"
              :disabled="store.creating"
              data-e2e="api-key-cancel-btn"
              @click="closeModal"
            >
              {{ t('apiKeys.cancel') }}
            </button>
            <button
              type="submit"
              class="ui-btn ui-btn--primary"
              :disabled="store.creating || !canSubmit"
              data-e2e="api-key-submit-btn"
            >
              {{ store.creating ? t('apiKeys.create.creating') : t('apiKeys.create.submit') }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { Workspace } from '@/features/collaboration'
import type { Permission } from '@/shared/auth'
import { useI18n } from '@/shared/i18n'
import { CloseButton } from '@/shared/ui'
import { useApiKeysStore } from '../store'
import { API_KEY_PERMISSION_GROUPS } from '../types'

const props = withDefaults(
  defineProps<{
    workspaces?: Workspace[]
  }>(),
  { workspaces: () => [] },
)

const emit = defineEmits<{
  close: []
}>()

const { t } = useI18n()
const store = useApiKeysStore()

const name = ref('')
const workspaceId = ref('')
const selectedPermissions = ref<Permission[]>([])
const expiresDate = ref('')
const errorMessage = ref<string | null>(null)

const copied = ref(false)
const copyFailed = ref(false)
let copyTimer: ReturnType<typeof setTimeout> | null = null

const isRevealStep = computed(() => Boolean(store.newlyCreatedToken))

const minExpiryDate = computed(() => {
  const tomorrow = new Date(Date.now() + 86_400_000)
  return tomorrow.toISOString().slice(0, 10)
})

const canSubmit = computed(
  () => name.value.trim().length > 0 && selectedPermissions.value.length > 0,
)

const revealScopeLabel = computed(() => {
  const wsId = store.newlyCreatedKey?.workspaceId
  if (!wsId) return t('apiKeys.scope.orgWide')
  return props.workspaces.find((ws) => ws.id === wsId)?.name ?? wsId
})

function togglePermission(perm: Permission): void {
  if (selectedPermissions.value.includes(perm)) {
    selectedPermissions.value = selectedPermissions.value.filter((p) => p !== perm)
  } else {
    selectedPermissions.value = [...selectedPermissions.value, perm]
  }
}

function clearCopyTimer(): void {
  if (copyTimer !== null) {
    clearTimeout(copyTimer)
    copyTimer = null
  }
}

function closeModal(): void {
  clearCopyTimer()
  copied.value = false
  copyFailed.value = false
  store.clearNewlyCreatedToken()
  emit('close')
}

async function copySecret(): Promise<void> {
  const secret = store.newlyCreatedToken
  if (!secret) return
  copyFailed.value = false
  try {
    if (!navigator.clipboard?.writeText) {
      throw new Error('Clipboard API unavailable')
    }
    await navigator.clipboard.writeText(secret)
    copied.value = true
    clearCopyTimer()
    copyTimer = setTimeout(() => {
      copied.value = false
    }, 2000)
  } catch {
    copied.value = false
    copyFailed.value = true
  }
}

async function onSubmit(): Promise<void> {
  const trimmedName = name.value.trim()
  if (!trimmedName || selectedPermissions.value.length === 0 || store.creating) return
  errorMessage.value = null
  const expiresAt = expiresDate.value ? `${expiresDate.value}T23:59:59Z` : null
  try {
    await store.create({
      name: trimmedName,
      permissions: [...selectedPermissions.value],
      workspaceId: workspaceId.value || null,
      expiresAt,
    })
  } catch (e) {
    errorMessage.value = e instanceof Error ? e.message : t('apiKeys.create.error')
  }
}

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') closeModal()
}

onMounted(() => {
  store.clearNewlyCreatedToken()
  document.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  clearCopyTimer()
  document.removeEventListener('keydown', onKeydown)
  store.clearNewlyCreatedToken()
})
</script>

<style scoped>
.api-key-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--veil);
}

.api-key-modal {
  display: flex;
  width: min(580px, 94vw);
  max-height: 88vh;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
}

.api-key-modal-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  min-height: 52px;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
}

.api-key-modal-title {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.api-key-modal-close {
  margin-left: auto;
}

.api-key-modal-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  overflow-y: auto;
  padding: 18px;
}

.modal-error {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 12px;
}

.field-group {
  display: flex;
  flex-direction: column;
}

.field-hint {
  margin: 6px 0 0;
  color: var(--text-muted);
  font-size: 12px;
}

.field-hint--error {
  color: var(--error);
}

.date-input {
  max-width: 220px;
}

.perm-fieldset {
  margin: 0;
  padding: 0;
  border: 0;
}

.perm-legend {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 0;
}

.perm-hint {
  margin-top: 4px;
  margin-bottom: 10px;
}

.perm-groups {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.perm-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.perm-group-title {
  font-size: 10px;
}

.perm-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
  gap: 6px;
}

.perm-option {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
  cursor: pointer;
  transition:
    border-color var(--transition),
    background-color var(--transition);
}

.perm-option:hover {
  border-color: var(--border-light);
}

.perm-option--checked {
  border-color: var(--accent);
  background: var(--accent-muted);
}

.perm-checkbox {
  margin-top: 2px;
  flex: none;
  accent-color: var(--accent);
  cursor: pointer;
}

.perm-option-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.perm-label {
  color: var(--text);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}

.perm-code {
  color: var(--text-muted);
  font-size: 11px;
}

.secret-warning {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid color-mix(in srgb, var(--warning) 35%, transparent);
  border-radius: var(--radius);
  background: var(--warning-muted);
  color: color-mix(in srgb, var(--warning) 85%, var(--text));
  font-size: 13px;
}

.secret-warning-icon {
  margin-top: 1px;
  flex: none;
}

.secret-warning-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.secret-warning-copy strong {
  font-weight: 600;
}

.secret-warning-copy p {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
}

.reveal-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.reveal-key-name {
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.secret-box {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.secret-token {
  flex: 1;
  min-width: 0;
  color: var(--text);
  font-size: 13px;
  word-break: break-all;
  user-select: all;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}

@media (max-width: 520px) {
  .secret-box {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
