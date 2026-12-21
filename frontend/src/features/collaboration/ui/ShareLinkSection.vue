<template>
  <section class="modal-section modal-section--divider" data-e2e="share-links-section">
    <h4 class="ui-section-title">{{ t('shareLink.title') }}</h4>
    <p class="field-hint share-link-hint">{{ t('shareLink.hint') }}</p>

    <p v-if="errorMessage" class="modal-error" role="alert" data-e2e="share-link-error">
      {{ errorMessage }}
    </p>

    <div class="share-link-create-row">
      <input
        v-model="expiryDate"
        type="date"
        class="ui-input share-link-expiry-input"
        :min="minExpiryDate"
        :disabled="busy"
        :aria-label="t('share.expires')"
        :title="t('share.expires')"
        data-e2e="share-link-expiry-input"
      />
      <button
        type="button"
        class="ui-btn ui-btn--primary"
        :disabled="busy"
        data-e2e="share-link-create-btn"
        @click="onCreate"
      >
        {{ t('shareLink.create') }}
      </button>
    </div>

    <div v-if="revealedUrl" class="share-link-reveal" data-e2e="share-link-reveal">
      <p class="field-hint share-link-once">{{ t('shareLink.copyOnce') }}</p>
      <div class="share-link-reveal-row">
        <input
          class="ui-input share-link-url"
          type="text"
          readonly
          :value="revealedUrl"
          :aria-label="t('shareLink.url')"
          data-e2e="share-link-url"
          @focus="($event.target as HTMLInputElement).select()"
        />
        <button type="button" class="ui-btn" data-e2e="share-link-copy-btn" @click="onCopy">
          {{ copied ? t('shareLink.copied') : t('shareLink.copy') }}
        </button>
        <button
          type="button"
          class="ui-btn ui-btn--ghost"
          data-e2e="share-link-done-btn"
          @click="dismissReveal"
        >
          {{ t('shareLink.done') }}
        </button>
      </div>
    </div>

    <p v-if="loading" class="muted-note">{{ t('collab.loading') }}</p>
    <p v-else-if="!links.length" class="muted-note" data-e2e="share-links-empty">
      {{ t('shareLink.empty') }}
    </p>
    <ul v-else class="share-list" data-e2e="share-links-list">
      <li
        v-for="link in links"
        :key="link.id"
        class="share-row"
        :class="{ 'share-row--inactive': !link.active }"
        data-e2e="share-link-row"
        :data-link-id="link.id"
      >
        <div class="share-identity">
          <span class="share-name">{{
            t('shareLink.createdOn', { date: formatDate(link.createdAt) })
          }}</span>
          <span
            v-if="link.revoked"
            class="ui-chip ui-chip--label share-link-status"
            data-e2e="share-link-revoked"
          >
            {{ t('shareLink.revoked') }}
          </span>
          <span
            v-else-if="link.expired"
            class="ui-chip ui-chip--label share-link-status"
            data-e2e="share-link-expired"
          >
            {{ t('share.expired') }}
          </span>
          <time
            v-else-if="link.expiresAt"
            class="share-expiry"
            :datetime="link.expiresAt"
            data-e2e="share-link-expires"
          >
            {{ t('share.expiresAt', { date: formatDate(link.expiresAt) }) }}
          </time>
          <span v-else class="share-expiry">{{ t('shareLink.noExpiry') }}</span>
        </div>
        <div class="share-controls">
          <button
            v-if="link.active"
            type="button"
            class="ui-btn ui-btn--ghost ui-btn--delete ui-btn--sm"
            :disabled="busy"
            data-e2e="share-link-revoke-btn"
            @click="onRevoke(link.id)"
          >
            {{ t('share.revoke') }}
          </button>
        </div>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import * as api from '../api'
import type { CreateShareLinkInput, ShareLink } from '../types'

const props = defineProps<{
  docId: string
}>()

const { t } = useI18n()

const links = ref<ShareLink[]>([])
const loading = ref(false)
const busy = ref(false)
const errorMessage = ref<string | null>(null)
/** `YYYY-MM-DD` from the date picker; empty = the link never expires. */
const expiryDate = ref('')
/** The full URL of the link just created. Shown once: the server keeps only a hash. */
const revealedUrl = ref<string | null>(null)
const copied = ref(false)

function localDateString(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

const minExpiryDate = computed(() => localDateString(new Date()))

/** End of the picked day in local time, as a UTC ISO instant. */
function expiryToIso(value: string): string | null {
  if (!value) return null
  const endOfDay = new Date(`${value}T23:59:59.999`)
  return Number.isNaN(endOfDay.getTime()) ? null : endOfDay.toISOString()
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

async function load(): Promise<void> {
  loading.value = true
  try {
    links.value = await api.fetchShareLinks(props.docId)
  } catch (e) {
    errorMessage.value = (e as Error).message || t('shareLink.error')
  } finally {
    loading.value = false
  }
}

async function onCreate(): Promise<void> {
  if (busy.value) return
  busy.value = true
  errorMessage.value = null
  try {
    const payload: CreateShareLinkInput = {}
    const expiresAt = expiryToIso(expiryDate.value)
    if (expiresAt) payload.expiresAt = expiresAt
    const created = await api.createShareLink(props.docId, payload)
    if (created.token) revealedUrl.value = api.shareLinkUrl(created.token)
    copied.value = false
    // Keep the token out of the list: it is only ever shown in the reveal box.
    links.value = [{ ...created, token: null }, ...links.value]
    expiryDate.value = ''
  } catch (e) {
    errorMessage.value = (e as Error).message || t('shareLink.error')
  } finally {
    busy.value = false
  }
}

async function onCopy(): Promise<void> {
  if (!revealedUrl.value) return
  try {
    await navigator.clipboard.writeText(revealedUrl.value)
    copied.value = true
  } catch {
    errorMessage.value = t('shareLink.copyError')
  }
}

function dismissReveal(): void {
  revealedUrl.value = null
  copied.value = false
}

async function onRevoke(linkId: string): Promise<void> {
  if (busy.value) return
  busy.value = true
  errorMessage.value = null
  try {
    await api.revokeShareLink(props.docId, linkId)
    const now = new Date().toISOString()
    links.value = links.value.map((l) =>
      l.id === linkId ? { ...l, revoked: true, active: false, revokedAt: now } : l,
    )
  } catch (e) {
    errorMessage.value = (e as Error).message || t('shareLink.error')
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<style scoped>
.modal-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.modal-section--divider {
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

.field-hint {
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.share-link-hint {
  margin-top: -6px;
}

.modal-error {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 12px;
}

.share-link-create-row,
.share-link-reveal-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.share-link-expiry-input {
  width: auto;
  flex: 0 0 auto;
}

.share-link-reveal {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.share-link-url {
  min-width: 0;
  flex: 1 1 220px;
  font-family: var(--font-mono, monospace);
  font-size: 12px;
}

.muted-note {
  margin: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.share-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.share-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elevated);
}

.share-identity {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.share-name {
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}

.share-row--inactive .share-name {
  color: var(--text-muted);
  text-decoration: line-through;
}

.share-expiry {
  color: var(--text-muted);
  font-size: 12px;
}

.share-link-status {
  color: var(--error);
}

.share-controls {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}
</style>
