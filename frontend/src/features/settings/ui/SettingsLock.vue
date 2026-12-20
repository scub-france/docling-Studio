<template>
  <section
    v-if="showTokenLock"
    class="lock"
    :class="{ 'lock--open': unlocked }"
    data-e2e="settings-lock"
    :data-unlocked="unlocked"
  >
    <svg class="ui-icon ui-icon--thin lock-icon" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path v-if="unlocked" d="M8 11V8a4 4 0 0 1 7.5-2" />
      <path v-else d="M8 11V8a4 4 0 0 1 8 0v3" />
    </svg>
    <div class="lock-text">
      <strong>{{ unlocked ? t('settings.lock.unlocked') : t('settings.lock.title') }}</strong>
      <span>{{ unlocked ? t('settings.lock.unlockedHint') : t('settings.lock.hint') }}</span>
    </div>
    <form v-if="!unlocked" class="lock-form" @submit.prevent="unlock">
      <input
        v-model="token"
        class="ui-input lock-input"
        type="password"
        autocomplete="current-password"
        spellcheck="false"
        :placeholder="t('settings.lock.placeholder')"
        :aria-label="t('settings.lock.placeholder')"
        :aria-invalid="refused"
        data-e2e="settings-lock-token"
      />
      <button
        type="submit"
        class="ui-btn"
        :disabled="checking || !token.trim()"
        data-e2e="settings-lock-unlock"
      >
        {{ checking ? t('settings.lock.checking') : t('settings.lock.unlock') }}
      </button>
    </form>
    <button
      v-else
      type="button"
      class="ui-btn ui-btn--ghost ui-btn--sm"
      data-e2e="settings-lock-relock"
      @click="relock"
    >
      {{ t('settings.lock.relock') }}
    </button>
    <p v-if="refused" class="lock-error" role="alert" data-e2e="settings-lock-refused">
      {{ t('settings.lock.refused') }}
    </p>
  </section>
  <section
    v-else-if="showOidcReadOnlyNotice"
    class="lock"
    role="status"
    data-e2e="settings-oidc-readonly"
  >
    <svg class="ui-icon ui-icon--thin lock-icon" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
    </svg>
    <div class="lock-text">
      <strong>{{ t('settings.lock.oidcReadOnlyTitle') }}</strong>
      <span>{{ t('settings.lock.oidcReadOnlyHint') }}</span>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * Settings behind the admin token (#466). Shown only when the server has
 * one in disabled auth mode: the values stay read-only until this browser
 * session brings it. Under OIDC / fake-oidc, settings editability is driven
 * by the principal's `settings:manage` capability instead of an admin token.
 */
import { computed, onMounted, ref } from 'vue'
import { useAdminConfigStore } from '@/features/admin-config'
import { useAuthStore } from '@/features/auth'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { useMcpConfigStore } from '@/features/mcp-config'
import { forgetAdminToken, readAdminToken, rememberAdminToken } from '@/shared/api/adminToken'
import { useI18n } from '@/shared/i18n'
import { unlockSettings } from '../api'

const authStore = useAuthStore()
const flags = useFeatureFlagStore()
const { t } = useI18n()

const showTokenLock = computed(() => authStore.mode === 'disabled' && flags.settingsProtected)
const showOidcReadOnlyNotice = computed(
  () => authStore.mode !== 'disabled' && !authStore.can('settings:manage'),
)

const token = ref('')
const unlocked = ref(false)
const checking = ref(false)
const refused = ref(false)

/** The sections read their values again, now with or without the token. */
function reloadSections(): void {
  const askModel = useAdminConfigStore()
  const mcp = useMcpConfigStore()
  if (askModel.view) void askModel.load()
  if (mcp.view) void mcp.load()
}

async function check(candidate: string): Promise<boolean> {
  try {
    await unlockSettings(candidate)
    return true
  } catch {
    return false
  }
}

async function unlock(): Promise<void> {
  const candidate = token.value.trim()
  if (!candidate) return
  checking.value = true
  refused.value = false
  const accepted = await check(candidate)
  checking.value = false
  token.value = ''
  if (!accepted) {
    refused.value = true
    return
  }
  rememberAdminToken(candidate)
  unlocked.value = true
  reloadSections()
}

function relock(): void {
  forgetAdminToken()
  unlocked.value = false
  reloadSections()
}

// A token kept from earlier in the session is checked again: the server's
// may have changed since. Skipped in OIDC modes where roles govern access.
onMounted(async () => {
  if (authStore.mode !== 'disabled') return
  const kept = readAdminToken()
  if (!kept) return
  if (await check(kept)) unlocked.value = true
  else forgetAdminToken()
})
</script>

<style scoped>
.lock {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 6px 12px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
}

.lock--open {
  background: var(--bg-elevated);
}

.lock-icon {
  width: 18px;
  height: 18px;
  stroke: var(--text-secondary);
}

.lock-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.lock-text strong {
  font-size: 14px;
  font-weight: 600;
}

.lock-text span {
  color: var(--text-muted);
  font-size: 13px;
  line-height: 1.45;
}

.lock-form {
  display: flex;
  gap: 8px;
}

.lock-input {
  width: 220px;
  font-family: var(--font-mono);
  font-size: 13px;
}

.lock-error {
  grid-column: 2 / -1;
  margin: 0;
  color: var(--error);
  font-size: 13px;
}

@media (max-width: 720px) {
  .lock {
    grid-template-columns: auto 1fr;
  }

  .lock-form,
  .lock > .ui-btn {
    grid-column: 1 / -1;
  }

  .lock-input {
    flex: 1;
    width: auto;
  }
}
</style>
