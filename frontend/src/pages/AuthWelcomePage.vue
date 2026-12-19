<template>
  <section class="welcome-page" data-e2e="auth-welcome-page">
    <div class="welcome-inner">
      <div class="welcome-copy">
        <h1 class="welcome-title">{{ t('auth.welcome.headline') }}</h1>
        <p class="welcome-lead">{{ t('auth.welcome.lead') }}</p>
        <div class="welcome-actions">
          <button
            type="button"
            class="ui-btn ui-btn--primary welcome-btn"
            :disabled="busy"
            data-e2e="auth-signin-btn"
            @click="handleSignIn"
          >
            <span v-if="busy" class="ui-spinner ui-spinner--ink" aria-hidden="true" />
            <svg
              v-else
              class="ui-icon welcome-btn-icon"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4" />
              <polyline points="10 17 15 12 10 7" />
              <line x1="15" y1="12" x2="3" y2="12" />
            </svg>
            <span>{{ busy ? t('auth.welcome.redirecting') : t('auth.welcome.signIn') }}</span>
          </button>
        </div>
        <p class="welcome-note">{{ t('auth.welcome.note') }}</p>
        <div
          v-if="authStore.error"
          class="welcome-error"
          role="alert"
          data-e2e="auth-welcome-error"
        >
          {{ t('auth.welcome.errorPrefix') }}{{ authStore.error }}
        </div>
      </div>
      <HomeScene class="welcome-scene" />
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useI18n } from '../shared/i18n'
import HomeScene from './HomeScene.vue'

const authStore = useAuthStore()
const { t } = useI18n()
const redirecting = ref(false)

const busy = computed(() => redirecting.value || authStore.loading)

async function handleSignIn(): Promise<void> {
  if (busy.value) return
  redirecting.value = true
  try {
    await authStore.login()
  } catch {
    // `authStore.error` carries the message rendered below.
  } finally {
    redirecting.value = false
  }
}
</script>

<style scoped>
.welcome-page {
  height: 100%;
  overflow: auto;
  background-image: radial-gradient(var(--canvas-dot) 1px, transparent 1px);
  background-size: 22px 22px;
}

.welcome-inner {
  display: flex;
  min-height: 100%;
  max-width: 1120px;
  box-sizing: border-box;
  flex-wrap: wrap;
  align-items: center;
  gap: 32px;
  margin: 0 auto;
  padding: 40px 48px 64px;
}

.welcome-copy {
  display: flex;
  min-width: 0;
  flex: 1 1 420px;
  flex-direction: column;
  gap: 20px;
  animation: welcome-rise 220ms var(--ease-out) both;
}

.welcome-scene {
  min-width: 0;
  flex: 1 1 420px;
}

.welcome-title {
  margin: 0;
  color: var(--text);
  font-size: clamp(40px, 5.2vw, 68px);
  font-weight: 800;
  letter-spacing: -0.035em;
  line-height: 1.02;
  text-wrap: balance;
}

.welcome-lead {
  max-width: 46ch;
  margin: 0;
  color: var(--text-secondary);
  font-size: 18px;
  line-height: 1.5;
}

.welcome-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
}

.welcome-btn {
  min-height: 48px;
  padding: 0 22px;
  border-radius: var(--radius);
  font-size: 15px;
}

.welcome-btn-icon {
  width: 17px;
  height: 17px;
}

.welcome-note {
  margin: 0;
  color: var(--text-muted);
  font-size: 13px;
  line-height: 1.4;
}

.welcome-error {
  max-width: 48ch;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 13px;
  line-height: 1.45;
}

@keyframes welcome-rise {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 768px) {
  .welcome-inner {
    align-items: flex-start;
    gap: 24px;
    padding: 28px 24px 48px;
  }

  .welcome-scene {
    height: 340px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .welcome-copy {
    animation: none;
  }
}
</style>
