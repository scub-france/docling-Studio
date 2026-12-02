<template>
  <div class="auth-callback" data-e2e="auth-callback-page">
    <div class="auth-callback__card">
      <template v-if="loading">
        <div
          class="auth-callback__status"
          role="status"
          aria-live="polite"
          data-e2e="auth-callback-loading"
        >
          <span class="auth-callback__spinner" aria-hidden="true" />
          <h1 class="auth-callback__title">{{ t('auth.callback.loadingTitle') }}</h1>
          <p class="auth-callback__subtitle">{{ t('auth.callback.loadingSubtitle') }}</p>
        </div>
      </template>

      <template v-else-if="errorMessage">
        <div class="auth-callback__error" role="alert" data-e2e="auth-callback-error">
          <h1 class="auth-callback__title auth-callback__title--error">
            {{ t('auth.callback.errorTitle') }}
          </h1>
          <p class="auth-callback__subtitle">{{ errorMessage }}</p>
          <RouterLink
            :to="{ name: ROUTES.HOME }"
            class="auth-callback__back"
            data-e2e="auth-callback-home"
          >
            {{ t('auth.callback.backHome') }}
          </RouterLink>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { markIdentitySynced } from '@/app/router'
import { useAuthStore } from '@/features/auth'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'

const authStore = useAuthStore()
const flagStore = useFeatureFlagStore()
const router = useRouter()
const { t } = useI18n()

const loading = ref(true)
const errorMessage = ref<string | null>(null)

onMounted(async () => {
  try {
    const returnTo = await authStore.handleCallback()
    await flagStore.setIdentityContext(authStore.principal)
    markIdentitySynced(flagStore, authStore.principal)
    await router.replace(returnTo || '/')
  } catch (err) {
    errorMessage.value =
      authStore.error || (err instanceof Error ? err.message : t('auth.callback.errorFallback'))
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.auth-callback {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - var(--topbar-height, 48px));
  padding: 2rem;
}

.auth-callback__card {
  max-width: 28rem;
  width: 100%;
  text-align: center;
  padding: 2.5rem 2rem;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg, 12px);
}

.auth-callback__spinner {
  display: inline-block;
  width: 1.75rem;
  height: 1.75rem;
  margin-bottom: 1rem;
  border: 2px solid var(--border-light);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: auth-callback-spin 0.8s linear infinite;
}

@keyframes auth-callback-spin {
  to {
    transform: rotate(360deg);
  }
}

.auth-callback__title {
  margin: 0 0 0.5rem;
  font-size: 1.25rem;
  font-weight: 600;
  color: var(--text);
}

.auth-callback__title--error {
  color: var(--error);
}

.auth-callback__subtitle {
  margin: 0;
  font-size: 0.9375rem;
  color: var(--text-secondary);
  line-height: 1.5;
}

.auth-callback__back {
  display: inline-block;
  margin-top: 1.5rem;
  padding: 0.5rem 1rem;
  background: transparent;
  color: var(--accent);
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm, 6px);
  font-size: 0.875rem;
  text-decoration: none;
  transition:
    background-color var(--transition, 150ms ease),
    color var(--transition, 150ms ease);
}

.auth-callback__back:hover {
  background: var(--accent);
  color: var(--on-accent);
}
</style>
