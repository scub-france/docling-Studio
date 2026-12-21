<template>
  <div ref="root" class="access-inbox" data-e2e="access-requests-inbox">
    <button
      type="button"
      class="ui-btn ui-btn--ghost ui-btn--icon access-inbox-toggle"
      data-e2e="access-requests-toggle"
      :aria-label="toggleLabel"
      :title="toggleLabel"
      :aria-expanded="open"
      aria-haspopup="dialog"
      @click="toggle"
    >
      <svg class="ui-icon ui-icon--thin access-inbox-icon" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M4 13h4l2 3h4l2-3h4" />
        <path
          d="M5.5 6.5 4 13v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5l-1.5-6.5A2 2 0 0 0 16.6 5H7.4a2 2 0 0 0-1.9 1.5z"
        />
      </svg>
      <span
        v-if="store.pendingCount > 0"
        class="access-inbox-badge"
        data-e2e="access-requests-badge"
        aria-hidden="true"
      >
        {{ store.pendingCount > 99 ? '99+' : store.pendingCount }}
      </span>
    </button>

    <div
      v-if="open"
      class="access-inbox-panel"
      role="dialog"
      :aria-label="t('accessRequest.inboxTitle')"
      data-e2e="access-requests-panel"
      @keydown.esc="open = false"
    >
      <section>
        <h3 class="access-inbox-heading">{{ t('accessRequest.inboxTitle') }}</h3>
        <p
          v-if="store.inbox.length === 0"
          class="access-inbox-empty"
          data-e2e="access-requests-empty"
        >
          {{ t('accessRequest.inboxEmpty') }}
        </p>
        <ul v-else class="access-inbox-list">
          <li
            v-for="req in store.inbox"
            :key="req.id"
            class="access-inbox-item"
            data-e2e="access-request-item"
          >
            <div class="access-inbox-who">
              <strong>{{ requesterLabel(req) }}</strong>
              <span class="access-inbox-muted">{{ t('accessRequest.wantsAccessTo') }}</span>
              <RouterLink
                :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: req.documentId } }"
                class="access-inbox-doc"
                @click="open = false"
              >
                {{ req.documentFilename || req.documentId }}
              </RouterLink>
            </div>
            <p v-if="req.message" class="access-inbox-message">“{{ req.message }}”</p>
            <div class="access-inbox-actions">
              <select
                v-model="roles[req.id]"
                class="ui-select access-inbox-role"
                :aria-label="t('accessRequest.roleLabel')"
                data-e2e="access-request-role"
              >
                <option value="viewer">{{ t('accessRequest.roleViewer') }}</option>
                <option value="editor">{{ t('accessRequest.roleEditor') }}</option>
              </select>
              <input
                v-model="expiries[req.id]"
                type="date"
                class="ui-input access-inbox-expiry"
                :min="minExpiryDate"
                :aria-label="t('share.expires')"
                :title="t('share.expiresHint')"
                data-e2e="access-request-expiry"
              />
              <button
                type="button"
                class="ui-btn ui-btn--primary ui-btn--sm"
                data-e2e="access-request-approve"
                :disabled="Boolean(store.deciding[req.id])"
                @click="approve(req.id)"
              >
                {{ t('accessRequest.approve') }}
              </button>
              <button
                type="button"
                class="ui-btn ui-btn--ghost ui-btn--sm"
                data-e2e="access-request-deny"
                :disabled="Boolean(store.deciding[req.id])"
                @click="store.deny(req.id)"
              >
                {{ t('accessRequest.deny') }}
              </button>
            </div>
          </li>
        </ul>
        <p v-if="store.error" class="access-inbox-error" role="alert">
          {{ t('accessRequest.decisionError') }}
        </p>
      </section>

      <section v-if="recentMine.length > 0" class="access-inbox-mine">
        <h3 class="access-inbox-heading">{{ t('accessRequest.myRequests') }}</h3>
        <ul class="access-inbox-list">
          <li
            v-for="req in recentMine"
            :key="req.id"
            class="access-inbox-status"
            data-e2e="access-request-mine"
          >
            <RouterLink
              :to="{ name: ROUTES.DOC_WORKSPACE, params: { id: req.documentId } }"
              class="access-inbox-doc"
              @click="open = false"
            >
              {{ req.documentFilename || t('accessRequest.untitledDocument') }}
            </RouterLink>
            <span class="access-inbox-status-meta">
              <time
                v-if="req.status === 'approved' && req.grantedExpiresAt"
                class="access-inbox-muted"
                :datetime="req.grantedExpiresAt"
                data-e2e="access-request-mine-expiry"
              >
                {{ t('share.expiresAt', { date: formatDate(req.grantedExpiresAt) }) }}
              </time>
              <span :class="['access-inbox-pill', `access-inbox-pill--${req.status}`]">
                {{ t(`accessRequest.status.${req.status}`) }}
              </span>
            </span>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { useAccessRequestStore } from '../store'
import type { AccessRequest, AccessRequestRole } from '../types'

const REFRESH_MS = 60_000

const { t } = useI18n()
const store = useAccessRequestStore()
const open = ref(false)
const root = ref<HTMLElement | null>(null)
const roles = reactive<Record<string, AccessRequestRole>>({})
/** `YYYY-MM-DD` per request from the date picker; empty = the grant never expires. */
const expiries = reactive<Record<string, string>>({})
let timer: ReturnType<typeof setInterval> | null = null

const recentMine = computed(() => store.mine.slice(0, 5))
const toggleLabel = computed(() =>
  store.pendingCount > 0
    ? t('accessRequest.inboxWithCount', { n: store.pendingCount })
    : t('accessRequest.inboxTitle'),
)

watch(
  () => store.inbox,
  (list) => {
    for (const req of list) if (!roles[req.id]) roles[req.id] = 'viewer'
  },
  { immediate: true },
)

function localDateString(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

const minExpiryDate = computed(() => localDateString(new Date()))

/** End of the picked day in local time as a UTC ISO instant (same rule as the share dialog). */
function expiryToIso(value: string | undefined): string | null {
  if (!value) return null
  const endOfDay = new Date(`${value}T23:59:59.999`)
  return Number.isNaN(endOfDay.getTime()) ? null : endOfDay.toISOString()
}

function formatDate(iso: string): string {
  const parsed = new Date(iso)
  return Number.isNaN(parsed.getTime()) ? iso : parsed.toLocaleDateString()
}

async function approve(requestId: string): Promise<void> {
  const updated = await store.approve(
    requestId,
    roles[requestId] ?? 'viewer',
    expiryToIso(expiries[requestId]),
  )
  if (updated) delete expiries[requestId]
}

function requesterLabel(req: AccessRequest): string {
  return req.requesterDisplayName || req.requesterEmail || req.requesterUserId
}

function toggle(): void {
  open.value = !open.value
  if (open.value) void store.refresh()
}

function onDocumentClick(event: MouseEvent): void {
  if (open.value && root.value && !root.value.contains(event.target as Node)) {
    open.value = false
  }
}

onMounted(() => {
  void store.refresh()
  timer = setInterval(() => void store.refresh(), REFRESH_MS)
  document.addEventListener('click', onDocumentClick)
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
  document.removeEventListener('click', onDocumentClick)
})
</script>

<style scoped>
.access-inbox {
  position: relative;
}

.access-inbox-toggle {
  position: relative;
}

.access-inbox-icon {
  width: 18px;
  height: 18px;
}

.access-inbox-badge {
  position: absolute;
  top: 2px;
  right: 2px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: var(--radius-pill);
  background: var(--accent);
  color: #fff;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
}

.access-inbox-panel {
  position: absolute;
  z-index: 50;
  top: calc(100% + 6px);
  right: 0;
  display: flex;
  width: 340px;
  max-height: 70vh;
  flex-direction: column;
  gap: 14px;
  padding: 14px;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
}

.access-inbox-heading {
  margin: 0 0 8px;
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
}

.access-inbox-empty,
.access-inbox-muted {
  color: var(--text-muted);
  font-size: 12px;
}

.access-inbox-empty {
  margin: 0;
}

.access-inbox-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.access-inbox-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
}

.access-inbox-item:last-child {
  padding-bottom: 0;
  border-bottom: none;
}

.access-inbox-who {
  color: var(--text);
  font-size: 13px;
  line-height: 1.45;
}

.access-inbox-who > * + * {
  margin-left: 4px;
}

.access-inbox-doc {
  color: var(--accent);
  font-size: 13px;
  text-decoration: none;
  word-break: break-word;
}

.access-inbox-message {
  margin: 0;
  color: var(--text-secondary);
  font-size: 12px;
  font-style: italic;
}

.access-inbox-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.access-inbox-expiry {
  width: auto;
  font-size: 12px;
}

.access-inbox-status-meta {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 6px;
}

.access-inbox-role {
  width: auto;
  font-size: 12px;
}

.access-inbox-error {
  margin: 8px 0 0;
  color: var(--error);
  font-size: 12px;
}

.access-inbox-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.access-inbox-pill {
  flex-shrink: 0;
  padding: 1px 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  color: var(--text-secondary);
  font-size: 11px;
}

.access-inbox-pill--approved {
  border-color: var(--accent);
  color: var(--accent);
}

.access-inbox-pill--denied {
  color: var(--text-muted);
}
</style>
