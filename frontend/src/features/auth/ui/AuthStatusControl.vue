<template>
  <div
    v-if="authStore.initialized && authStore.mode !== 'disabled'"
    class="auth-status-control"
    data-e2e="auth-status-control"
  >
    <template v-if="authStore.mode === 'fake-oidc'">
      <template v-if="authStore.principal">
        <span class="auth-org-pill" data-e2e="auth-org-pill">
          {{ authStore.principal.orgId }}
        </span>
        <span class="auth-user-name" data-e2e="auth-user-name">
          {{ displayUserName }}
        </span>
      </template>
      <select
        v-if="authStore.personas.length > 0"
        class="auth-persona-select"
        data-e2e="auth-persona-select"
        aria-label="Switch development persona"
        :value="authStore.activePersonaId ?? ''"
        :disabled="authStore.loading"
        @change="handlePersonaChange"
      >
        <option v-for="persona in authStore.personas" :key="persona.id" :value="persona.id">
          {{ formatPersonaOption(persona) }}
        </option>
      </select>
    </template>

    <template v-else-if="authStore.mode === 'oidc'">
      <template v-if="authStore.authenticated && authStore.principal">
        <span class="auth-org-pill" data-e2e="auth-org-pill">
          {{ authStore.principal.orgId }}
        </span>
        <span class="auth-user-name" data-e2e="auth-user-name">
          {{ displayUserName }}
        </span>
        <button
          type="button"
          class="auth-btn auth-btn-signout"
          data-e2e="auth-signout-btn"
          :disabled="authStore.loading"
          @click="handleSignOut"
        >
          Sign out
        </button>
      </template>
      <button
        v-else
        type="button"
        class="auth-btn auth-btn-signin"
        data-e2e="auth-signin-btn"
        :disabled="authStore.loading"
        @click="handleSignIn"
      >
        Sign in
      </button>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { DevPersona } from '@/shared/auth'
import { useAuthStore } from '../store'

const authStore = useAuthStore()

const displayUserName = computed(() => {
  const current = authStore.principal
  if (!current) return ''
  return current.displayName || current.userId
})

function formatPersonaOption(persona: DevPersona): string {
  return `${persona.displayName} (${persona.orgId})`
}

async function handlePersonaChange(event: Event): Promise<void> {
  const target = event.target as HTMLSelectElement | null
  const personaId = target?.value
  if (!personaId) return
  try {
    await authStore.switchPersona(personaId)
  } catch {
    // Store sets error.value for inspection
  }
}

async function handleSignIn(): Promise<void> {
  try {
    await authStore.login()
  } catch {
    // Store sets error.value for inspection
  }
}

async function handleSignOut(): Promise<void> {
  try {
    await authStore.logout()
  } catch {
    // Store sets error.value for inspection
  }
}
</script>

<style scoped>
.auth-status-control {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text);
}

.auth-org-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  color: var(--text);
  font:
    500 11px 'IBM Plex Mono',
    monospace;
  letter-spacing: 0.02em;
  white-space: nowrap;
}

.auth-user-name {
  font-weight: 500;
  color: var(--text);
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.auth-persona-select {
  height: 30px;
  padding: 0 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-light);
  background: var(--bg-elevated);
  color: var(--text);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: border-color var(--transition);
}

.auth-persona-select:hover:not(:disabled) {
  border-color: var(--accent);
}

.auth-persona-select:focus-visible,
.auth-btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

.auth-persona-select:disabled,
.auth-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.auth-btn {
  height: 30px;
  padding: 0 10px;
  border-radius: var(--radius-sm);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--transition);
  white-space: nowrap;
}

.auth-btn-signin {
  background: var(--accent);
  color: var(--on-bright);
  border: 1px solid var(--accent);
  font-weight: 600;
}

.auth-btn-signin:hover:not(:disabled) {
  background: var(--accent-hover);
  border-color: var(--accent-hover);
}

.auth-btn-signout {
  background: var(--bg-elevated);
  color: var(--text);
  border: 1px solid var(--border-light);
}

.auth-btn-signout:hover:not(:disabled) {
  background: var(--bg-hover);
  border-color: var(--text-muted);
}
</style>
