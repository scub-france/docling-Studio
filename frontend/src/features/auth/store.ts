import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import {
  registerAccessTokenProvider,
  type AuthConfigResponse,
  type AuthMode,
  type DevPersona,
  type Permission,
  type PrincipalView,
} from '@/shared/auth'
import { fetchAuthConfig, fetchCurrentPrincipal, requestDevPersonaToken } from './api'
import { createOidcClient, type OidcClient } from './oidcClient'

export const DEV_TOKEN_STORAGE_KEY = 'docling-auth-dev-token'
export const DEV_PERSONA_STORAGE_KEY = 'docling-auth-dev-persona'
export const RETURN_TO_STORAGE_KEY = 'docling-auth-return-to'

export interface LoginOptions {
  loginHint?: string
  returnTo?: string
}

function readSessionStorage(key: string): string | null {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return null
    const val = window.sessionStorage.getItem(key)
    return val && val.trim().length > 0 ? val : null
  } catch {
    return null
  }
}

function writeSessionStorage(key: string, value: string): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return
    window.sessionStorage.setItem(key, value)
  } catch {
    // Ignore storage quota or sandbox errors
  }
}

function removeSessionStorage(key: string): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return
    window.sessionStorage.removeItem(key)
  } catch {
    // Ignore storage errors
  }
}

function getBrowserReturnTo(): string {
  if (typeof window === 'undefined' || !window.location) return '/'
  const { pathname, search, hash } = window.location
  if (!pathname || pathname === '/auth/callback') return '/'
  return `${pathname}${search}${hash}`
}

function normalizeReturnTo(raw: string | null | undefined): string {
  if (!raw) return '/'
  const trimmed = raw.trim()
  if (
    !trimmed.startsWith('/') ||
    trimmed.startsWith('//') ||
    trimmed.startsWith('/auth/callback')
  ) {
    return '/'
  }
  return trimmed
}

export const useAuthStore = defineStore('auth', () => {
  const mode = ref<AuthMode>('disabled')
  const principal = ref<PrincipalView | null>(null)
  const personas = ref<DevPersona[]>([])
  const initialized = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)

  const config = ref<AuthConfigResponse | null>(null)
  const devAccessToken = ref<string | null>(null)
  const selectedPersonaId = ref<string | null>(null)

  let oidcClientInstance: OidcClient | null = null
  let initPromise: Promise<void> | null = null

  /**
   * Single-user mode (AUTH_MODE=disabled): one principal (`system`) in one org, nobody
   * else exists. Collaboration UI (sharing, ownership transfer, groups, access requests,
   * private-vs-org visibility) has no one to act on and is hidden while this is true.
   */
  const isSingleUser = computed(() => mode.value === 'disabled')
  const authenticated = computed(() => mode.value === 'disabled' || principal.value !== null)
  const permissions = computed<string[]>(() => principal.value?.permissions ?? [])
  const isSuperAdmin = computed(
    () => mode.value === 'disabled' || (principal.value?.roles ?? []).includes('superadmin'),
  )
  const isAdmin = computed(
    () =>
      isSuperAdmin.value ||
      (principal.value?.roles ?? []).some((role) => role === 'admin' || role === 'superadmin'),
  )

  function can(permission: Permission): boolean {
    const granted = principal.value?.permissions
    if (Array.isArray(granted)) {
      return granted.includes(permission)
    }
    return mode.value === 'disabled'
  }

  async function resolveDisabledPrincipal(): Promise<PrincipalView> {
    try {
      return await fetchCurrentPrincipal()
    } catch {
      return { userId: 'system', orgId: 'default', roles: [] }
    }
  }

  const activePersonaId = computed<string | null>(() => {
    if (mode.value !== 'fake-oidc') return null
    if (
      selectedPersonaId.value &&
      personas.value.some((persona) => persona.id === selectedPersonaId.value)
    ) {
      return selectedPersonaId.value
    }
    const current = principal.value
    if (current) {
      const matched =
        personas.value.find((persona) => persona.id === current.userId) ??
        personas.value.find(
          (persona) => Boolean(current.email) && persona.email === current.email,
        ) ??
        personas.value.find(
          (persona) =>
            Boolean(current.displayName) &&
            persona.displayName === current.displayName &&
            persona.orgId === current.orgId,
        ) ??
        personas.value.find((persona) => persona.orgId === current.orgId)
      if (matched) return matched.id
    }
    return personas.value[0]?.id ?? null
  })

  async function getAccessToken(): Promise<string | null> {
    if (mode.value === 'disabled') return null
    if (devAccessToken.value) return devAccessToken.value
    if (oidcClientInstance) {
      return oidcClientInstance.getAccessToken()
    }
    return null
  }

  registerAccessTokenProvider(getAccessToken)

  async function issueAndApplyPersonaToken(issuerUrl: string, personaId: string): Promise<void> {
    const tokenRes = await requestDevPersonaToken(issuerUrl, personaId)
    devAccessToken.value = tokenRes.access_token
    selectedPersonaId.value = personaId
    writeSessionStorage(DEV_TOKEN_STORAGE_KEY, tokenRes.access_token)
    writeSessionStorage(DEV_PERSONA_STORAGE_KEY, personaId)
    principal.value = await fetchCurrentPrincipal()
  }

  async function initFakeOidc(issuerUrl: string, client: OidcClient): Promise<void> {
    const savedDevToken = readSessionStorage(DEV_TOKEN_STORAGE_KEY)
    if (savedDevToken) {
      devAccessToken.value = savedDevToken
      selectedPersonaId.value = readSessionStorage(DEV_PERSONA_STORAGE_KEY)
      try {
        principal.value = await fetchCurrentPrincipal()
        return
      } catch {
        devAccessToken.value = null
        selectedPersonaId.value = null
        removeSessionStorage(DEV_TOKEN_STORAGE_KEY)
        removeSessionStorage(DEV_PERSONA_STORAGE_KEY)
      }
    } else {
      const existingOidcToken = await client.getAccessToken()
      if (existingOidcToken) {
        devAccessToken.value = null
        try {
          principal.value = await fetchCurrentPrincipal()
          return
        } catch {
          await client.logout()
        }
      }
    }

    const defaultPersonaId = personas.value[0]?.id ?? 'alice'
    await issueAndApplyPersonaToken(issuerUrl, defaultPersonaId)
  }

  async function initOidc(client: OidcClient): Promise<void> {
    const existingToken = await client.getAccessToken()
    if (!existingToken) {
      principal.value = null
      return
    }
    try {
      principal.value = await fetchCurrentPrincipal()
    } catch (e) {
      await client.logout()
      principal.value = null
      error.value = e instanceof Error ? e.message : 'Failed to load authenticated principal'
    }
  }

  function init(): Promise<void> {
    registerAccessTokenProvider(getAccessToken)
    if (initialized.value) return Promise.resolve()
    if (initPromise) return initPromise

    initPromise = (async () => {
      loading.value = true
      error.value = null
      try {
        const cfg = await fetchAuthConfig()
        config.value = cfg
        mode.value = cfg.mode
        personas.value = cfg.personas ?? []

        if (cfg.mode === 'disabled') {
          devAccessToken.value = null
          selectedPersonaId.value = null
          oidcClientInstance = null
          principal.value = await resolveDisabledPrincipal()
        } else if (cfg.mode === 'fake-oidc') {
          const issuerUrl = cfg.issuerUrl || '/api/fake-oidc'
          oidcClientInstance = createOidcClient({ ...cfg, issuerUrl })
          await initFakeOidc(issuerUrl, oidcClientInstance)
        } else if (cfg.mode === 'oidc') {
          devAccessToken.value = null
          selectedPersonaId.value = null
          oidcClientInstance = createOidcClient(cfg)
          await initOidc(oidcClientInstance)
        }
        initialized.value = true
      } catch (e) {
        error.value = e instanceof Error ? e.message : 'Failed to initialize authentication'
        initialized.value = true
      } finally {
        loading.value = false
        initPromise = null
      }
    })()

    return initPromise
  }

  async function login(options?: LoginOptions): Promise<void> {
    registerAccessTokenProvider(getAccessToken)
    if (!initialized.value && !oidcClientInstance) {
      await init()
    }
    if (mode.value === 'disabled') return

    if (!oidcClientInstance) {
      oidcClientInstance = createOidcClient(config.value ?? { mode: mode.value })
    }

    const returnTo = normalizeReturnTo(options?.returnTo ?? getBrowserReturnTo())
    writeSessionStorage(RETURN_TO_STORAGE_KEY, returnTo)

    const extraQueryParams = options?.loginHint ? { login_hint: options.loginHint } : undefined
    error.value = null
    try {
      await oidcClientInstance.startLogin(extraQueryParams)
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to start OIDC login'
      throw e
    }
  }

  async function handleCallback(callbackUrl?: string): Promise<string> {
    registerAccessTokenProvider(getAccessToken)
    loading.value = true
    error.value = null
    try {
      if (!oidcClientInstance) {
        const cfg = config.value ?? (await fetchAuthConfig())
        config.value = cfg
        mode.value = cfg.mode
        personas.value = cfg.personas ?? []
        if (cfg.mode === 'disabled') {
          principal.value = await resolveDisabledPrincipal()
          initialized.value = true
          const saved = readSessionStorage(RETURN_TO_STORAGE_KEY)
          removeSessionStorage(RETURN_TO_STORAGE_KEY)
          return normalizeReturnTo(saved)
        }
        oidcClientInstance = createOidcClient(cfg)
      }

      devAccessToken.value = null
      selectedPersonaId.value = null
      removeSessionStorage(DEV_TOKEN_STORAGE_KEY)
      removeSessionStorage(DEV_PERSONA_STORAGE_KEY)

      await oidcClientInstance.completeLoginCallback(callbackUrl)
      principal.value = await fetchCurrentPrincipal()
      initialized.value = true

      const savedReturnTo = readSessionStorage(RETURN_TO_STORAGE_KEY)
      removeSessionStorage(RETURN_TO_STORAGE_KEY)
      return normalizeReturnTo(savedReturnTo)
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to complete OIDC callback'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function switchPersona(personaId: string): Promise<void> {
    registerAccessTokenProvider(getAccessToken)
    if (!initialized.value && mode.value === 'disabled') {
      await init()
    }
    if (mode.value !== 'fake-oidc') {
      throw new Error('Persona switching is only supported in fake-oidc mode')
    }

    loading.value = true
    error.value = null
    try {
      const issuerUrl = config.value?.issuerUrl || '/api/fake-oidc'
      if (oidcClientInstance) {
        await oidcClientInstance.logout()
      }
      await issueAndApplyPersonaToken(issuerUrl, personaId)
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Failed to switch persona'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      devAccessToken.value = null
      selectedPersonaId.value = null
      removeSessionStorage(DEV_TOKEN_STORAGE_KEY)
      removeSessionStorage(DEV_PERSONA_STORAGE_KEY)
      removeSessionStorage(RETURN_TO_STORAGE_KEY)
      if (oidcClientInstance) {
        await oidcClientInstance.logout()
      }
      principal.value = null
    } finally {
      loading.value = false
    }
  }

  return {
    mode,
    principal,
    personas,
    initialized,
    loading,
    error,
    authenticated,
    permissions,
    isAdmin,
    isSuperAdmin,
    isSingleUser,
    activePersonaId,
    can,
    getAccessToken,
    init,
    login,
    handleCallback,
    switchPersona,
    logout,
  }
})
