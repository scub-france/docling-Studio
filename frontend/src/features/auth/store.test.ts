// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { registerAccessTokenProvider, resolveAccessToken, type DevPersona } from '@/shared/auth'
import { DEV_PERSONA_GRANT_TYPE } from './api'
import { buildOidcSettings, resolveAuthorityUrl } from './oidcClient'
import { DEV_TOKEN_STORAGE_KEY, RETURN_TO_STORAGE_KEY, useAuthStore } from './index'

const mockGetUser = vi.fn()
const mockSigninRedirect = vi.fn()
const mockSigninRedirectCallback = vi.fn()
const mockRemoveUser = vi.fn()
const mockClearStaleState = vi.fn()
const capturedManagerSettings: unknown[] = []

vi.mock('oidc-client-ts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('oidc-client-ts')>()
  class MockUserManager {
    readonly settings: unknown
    constructor(settings: unknown) {
      this.settings = settings
      capturedManagerSettings.push(settings)
    }
    getUser = (...args: unknown[]) => mockGetUser(...args)
    signinRedirect = (...args: unknown[]) => mockSigninRedirect(...args)
    signinRedirectCallback = (...args: unknown[]) => mockSigninRedirectCallback(...args)
    removeUser = (...args: unknown[]) => mockRemoveUser(...args)
    clearStaleState = (...args: unknown[]) => mockClearStaleState(...args)
  }
  return {
    ...actual,
    UserManager: MockUserManager,
  }
})

const SAMPLE_PERSONAS: DevPersona[] = [
  {
    id: 'alice',
    email: 'alice@alpha.example',
    displayName: 'Alice Admin',
    orgId: 'org-alpha',
    orgName: 'Alpha Org',
    roles: ['admin'],
  },
  {
    id: 'charlie',
    email: 'charlie@beta.example',
    displayName: 'Charlie Beta',
    orgId: 'org-beta',
    orgName: 'Beta Org',
    roles: ['viewer'],
  },
]

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('oidcClient settings & authority resolution', () => {
  it('resolves relative issuerUrl against window origin and strips trailing slash', () => {
    expect(resolveAuthorityUrl('/api/fake-oidc/', 'http://localhost:3000')).toBe(
      'http://localhost:3000/api/fake-oidc',
    )
    expect(
      resolveAuthorityUrl('https://sso.example.com/realms/docling/', 'http://localhost:3000'),
    ).toBe('https://sso.example.com/realms/docling')
  })

  it('builds PKCE code settings with sensible defaults', () => {
    const settings = buildOidcSettings(
      { mode: 'oidc', issuerUrl: '/api/fake-oidc' },
      'http://app.local:3000',
    )
    expect(settings.authority).toBe('http://app.local:3000/api/fake-oidc')
    expect(settings.client_id).toBe('docling-studio')
    expect(settings.redirect_uri).toBe('http://app.local:3000/auth/callback')
    expect(settings.post_logout_redirect_uri).toBe('http://app.local:3000')
    expect(settings.response_type).toBe('code')
    expect(settings.scope).toBe('openid profile email')
  })
})

describe('useAuthStore', () => {
  const mockFetch = vi.fn()

  beforeEach(() => {
    setActivePinia(createPinia())
    window.sessionStorage.clear()
    registerAccessTokenProvider(null)
    mockFetch.mockReset()
    mockGetUser.mockReset()
    mockSigninRedirect.mockReset()
    mockSigninRedirectCallback.mockReset()
    mockRemoveUser.mockReset()
    mockClearStaleState.mockReset()
    capturedManagerSettings.length = 0
    mockGetUser.mockResolvedValue(null)
    mockRemoveUser.mockResolvedValue(undefined)
    mockClearStaleState.mockResolvedValue(undefined)
    vi.stubGlobal('fetch', mockFetch)
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
    vi.unstubAllGlobals()
  })

  it('initializes in disabled mode with system principal and no bearer token', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ mode: 'disabled' }))

    const store = useAuthStore()
    await store.init()

    expect(store.initialized).toBe(true)
    expect(store.mode).toBe('disabled')
    expect(store.authenticated).toBe(true)
    expect(store.principal).toEqual({
      userId: 'system',
      orgId: 'default',
      roles: [],
    })
    await expect(resolveAccessToken()).resolves.toBeNull()
  })

  it('gracefully falls back to disabled mode when /api/auth/config returns 404', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ detail: 'Not Found' }, 404))

    const store = useAuthStore()
    await store.init()

    expect(store.initialized).toBe(true)
    expect(store.mode).toBe('disabled')
    expect(store.authenticated).toBe(true)
    expect(store.principal).toEqual({
      userId: 'system',
      orgId: 'default',
      roles: [],
    })
    expect(store.error).toBeNull()
  })

  it('shares a single in-flight init() promise across concurrent callers', async () => {
    mockFetch.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/auth/config') return jsonResponse({ mode: 'disabled' })
      if (url === '/api/auth/me') {
        return jsonResponse({
          userId: 'system',
          orgId: 'default',
          roles: [],
          permissions: ['document:read', 'document:write'],
        })
      }
      throw new Error(`Unexpected URL: ${url}`)
    })

    const store = useAuthStore()
    await Promise.all([store.init(), store.init(), store.init()])

    const urls = mockFetch.mock.calls.map(([input]) => String(input))
    expect(urls).toEqual(['/api/auth/config', '/api/auth/me'])
  })

  it('loads backend permissions in disabled mode and evaluates can() against them', async () => {
    mockFetch.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/auth/config') return jsonResponse({ mode: 'disabled' })
      if (url === '/api/auth/me') {
        return jsonResponse({
          userId: 'system',
          orgId: 'default',
          roles: [],
          permissions: ['document:read', 'store:read', 'settings:read'],
        })
      }
      throw new Error(`Unexpected URL: ${url}`)
    })

    const store = useAuthStore()
    await store.init()

    expect(store.mode).toBe('disabled')
    expect(store.permissions).toEqual(['document:read', 'store:read', 'settings:read'])
    expect(store.can('document:read')).toBe(true)
    expect(store.can('document:write')).toBe(false)
    expect(store.can('settings:manage')).toBe(false)
  })

  it('falls back in disabled mode when /api/auth/me fails and allows capabilities', async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ mode: 'disabled' }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Not Found' }, 404))

    const store = useAuthStore()
    await store.init()

    expect(store.principal).toEqual({ userId: 'system', orgId: 'default', roles: [] })
    expect(store.permissions).toEqual([])
    expect(store.can('document:write')).toBe(true)
    expect(store.can('settings:manage')).toBe(true)
  })

  it('populates permissions during handleCallback in disabled mode with fallback', async () => {
    mockFetch.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/auth/config') return jsonResponse({ mode: 'disabled' })
      if (url === '/api/auth/me') {
        return jsonResponse({
          userId: 'system',
          orgId: 'default',
          roles: [],
          permissions: ['document:read'],
        })
      }
      throw new Error(`Unexpected URL: ${url}`)
    })

    const store = useAuthStore()
    const path = await store.handleCallback()

    expect(path).toBe('/')
    expect(store.permissions).toEqual(['document:read'])
    expect(store.can('document:read')).toBe(true)
    expect(store.can('document:write')).toBe(false)
  })

  it('auto-boots first persona in fake-oidc mode and switches persona across orgs', async () => {
    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const headers = (init?.headers ?? {}) as Record<string, string>

      if (url === '/api/auth/config') {
        expect(headers.Authorization).toBeUndefined()
        return jsonResponse({
          mode: 'fake-oidc',
          issuerUrl: '/api/fake-oidc',
          clientId: 'docling-studio',
          personas: SAMPLE_PERSONAS,
        })
      }

      if (url === '/api/fake-oidc/token') {
        expect(headers.Authorization).toBeUndefined()
        const body = JSON.parse(String(init?.body ?? '{}'))
        expect(body.grant_type).toBe(DEV_PERSONA_GRANT_TYPE)
        return jsonResponse({
          access_token: `dev-jwt-${body.persona_id}`,
          expires_in: 3600,
        })
      }

      if (url === '/api/auth/me') {
        if (headers.Authorization === 'Bearer dev-jwt-alice') {
          return jsonResponse({
            userId: 'user-alice',
            orgId: 'org-alpha',
            roles: ['admin'],
            email: 'alice@alpha.example',
            displayName: 'Alice Admin',
          })
        }
        if (headers.Authorization === 'Bearer dev-jwt-charlie') {
          return jsonResponse({
            userId: 'user-charlie',
            orgId: 'org-beta',
            roles: ['viewer'],
            email: 'charlie@beta.example',
            displayName: 'Charlie Beta',
          })
        }
        return jsonResponse({ detail: 'Unauthorized' }, 401)
      }

      throw new Error(`Unexpected URL: ${url}`)
    })

    const store = useAuthStore()
    await store.init()

    expect(store.mode).toBe('fake-oidc')
    expect(store.authenticated).toBe(true)
    expect(store.personas).toHaveLength(2)
    expect(store.activePersonaId).toBe('alice')
    expect(store.principal?.orgId).toBe('org-alpha')
    expect(store.principal?.displayName).toBe('Alice Admin')
    expect(window.sessionStorage.getItem(DEV_TOKEN_STORAGE_KEY)).toBe('dev-jwt-alice')
    await expect(resolveAccessToken()).resolves.toBe('dev-jwt-alice')

    // Switch persona from Alice (org-alpha) -> Charlie (org-beta)
    await store.switchPersona('charlie')

    expect(store.activePersonaId).toBe('charlie')
    expect(store.principal?.orgId).toBe('org-beta')
    expect(store.principal?.displayName).toBe('Charlie Beta')
    expect(window.sessionStorage.getItem(DEV_TOKEN_STORAGE_KEY)).toBe('dev-jwt-charlie')
    await expect(resolveAccessToken()).resolves.toBe('dev-jwt-charlie')
  })

  it('reuses a saved dev token from sessionStorage on fake-oidc init without minting a new one', async () => {
    window.sessionStorage.setItem(DEV_TOKEN_STORAGE_KEY, 'cached-beta-jwt')

    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const headers = (init?.headers ?? {}) as Record<string, string>
      if (url === '/api/auth/config') {
        return jsonResponse({
          mode: 'fake-oidc',
          issuerUrl: '/api/fake-oidc',
          personas: SAMPLE_PERSONAS,
        })
      }
      if (url === '/api/auth/me') {
        expect(headers.Authorization).toBe('Bearer cached-beta-jwt')
        return jsonResponse({
          userId: 'charlie',
          orgId: 'org-beta',
          roles: ['viewer'],
          displayName: 'Charlie Beta',
        })
      }
      throw new Error(`Unexpected request to ${url}`)
    })

    const store = useAuthStore()
    await store.init()

    expect(store.principal?.orgId).toBe('org-beta')
    expect(store.activePersonaId).toBe('charlie')
    expect(mockFetch).toHaveBeenCalledTimes(2)
  })

  it('handles OIDC PKCE login, callback completion, returnTo restoration, and logout', async () => {
    let storedOidcToken: string | null = null
    mockGetUser.mockImplementation(async () =>
      storedOidcToken ? { access_token: storedOidcToken, expired: false } : null,
    )
    mockSigninRedirect.mockResolvedValue(undefined)
    mockSigninRedirectCallback.mockImplementation(async () => {
      storedOidcToken = 'pkce-oidc-jwt'
      return { access_token: storedOidcToken, expired: false }
    })
    mockRemoveUser.mockImplementation(async () => {
      storedOidcToken = null
    })

    mockFetch.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const headers = (init?.headers ?? {}) as Record<string, string>
      if (url === '/api/auth/config') {
        return jsonResponse({
          mode: 'oidc',
          issuerUrl: 'https://idp.example.com/oidc',
          clientId: 'docling-web',
          scopes: ['openid', 'profile', 'email', 'org'],
        })
      }
      if (url === '/api/auth/me') {
        expect(headers.Authorization).toBe('Bearer pkce-oidc-jwt')
        return jsonResponse({
          userId: 'oidc-sub-1',
          orgId: 'org-enterprise',
          roles: ['editor'],
          email: 'dana@enterprise.example',
          displayName: 'Dana Enterprise',
        })
      }
      throw new Error(`Unexpected URL: ${url}`)
    })

    const store = useAuthStore()
    await store.init()

    expect(store.mode).toBe('oidc')
    expect(store.authenticated).toBe(false)
    expect(store.principal).toBeNull()
    await expect(resolveAccessToken()).resolves.toBeNull()

    await store.login({
      loginHint: 'dana@enterprise.example',
      returnTo: '/documents/doc-42?tab=chunks',
    })

    expect(window.sessionStorage.getItem(RETURN_TO_STORAGE_KEY)).toBe(
      '/documents/doc-42?tab=chunks',
    )
    expect(mockSigninRedirect).toHaveBeenCalledWith({
      extraQueryParams: { login_hint: 'dana@enterprise.example' },
    })

    const redirectPath = await store.handleCallback(
      'http://localhost:3000/auth/callback?code=abc&state=xyz',
    )

    expect(mockSigninRedirectCallback).toHaveBeenCalledWith(
      'http://localhost:3000/auth/callback?code=abc&state=xyz',
    )
    expect(redirectPath).toBe('/documents/doc-42?tab=chunks')
    expect(window.sessionStorage.getItem(RETURN_TO_STORAGE_KEY)).toBeNull()
    expect(store.authenticated).toBe(true)
    expect(store.principal?.orgId).toBe('org-enterprise')
    expect(store.principal?.displayName).toBe('Dana Enterprise')
    await expect(resolveAccessToken()).resolves.toBe('pkce-oidc-jwt')

    await store.logout()

    expect(mockRemoveUser).toHaveBeenCalledTimes(1)
    expect(store.principal).toBeNull()
    expect(store.authenticated).toBe(false)
    await expect(resolveAccessToken()).resolves.toBeNull()
  })

  it('defaults handleCallback returnTo to "/" when missing or unsafe', async () => {
    window.sessionStorage.setItem(RETURN_TO_STORAGE_KEY, 'https://evil.example/phish')
    mockGetUser.mockResolvedValue({ access_token: 'oidc-token', expired: false })
    mockSigninRedirectCallback.mockResolvedValue({ access_token: 'oidc-token', expired: false })

    mockFetch.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/auth/config') {
        return jsonResponse({ mode: 'oidc', issuerUrl: '/api/fake-oidc' })
      }
      if (url === '/api/auth/me') {
        return jsonResponse({ userId: 'u1', orgId: 'org-alpha', roles: [] })
      }
      throw new Error(`Unexpected URL: ${url}`)
    })

    const store = useAuthStore()
    const path = await store.handleCallback()
    expect(path).toBe('/')
  })

  it('derives isAdmin and isSuperAdmin across disabled, viewer, admin, and superadmin', () => {
    const store = useAuthStore()

    store.mode = 'disabled'
    store.principal = { userId: 'system', orgId: 'default', roles: [] }
    expect(store.isAdmin).toBe(true)
    expect(store.isSuperAdmin).toBe(true)

    store.mode = 'fake-oidc'
    store.principal = { userId: 'usr_bob', orgId: 'org-alpha', roles: ['viewer'] }
    expect(store.isAdmin).toBe(false)
    expect(store.isSuperAdmin).toBe(false)

    store.principal = { userId: 'usr_alice', orgId: 'org-alpha', roles: ['admin', 'editor'] }
    expect(store.isAdmin).toBe(true)
    expect(store.isSuperAdmin).toBe(false)

    store.principal = { userId: 'usr_dana', orgId: 'org-platform', roles: ['superadmin', 'admin'] }
    expect(store.isAdmin).toBe(true)
    expect(store.isSuperAdmin).toBe(true)
  })

  it('evaluates can() across disabled, unauthenticated, missing permissions, and explicit permissions', () => {
    const store = useAuthStore()

    // Default uninitialized store in disabled mode preserves permissive behavior
    expect(store.mode).toBe('disabled')
    expect(store.principal).toBeNull()
    expect(store.can('document:write')).toBe(true)
    expect(store.can('settings:manage')).toBe(true)

    // OIDC / fake-oidc without principal -> deny
    store.mode = 'oidc'
    store.principal = null
    expect(store.can('document:read')).toBe(false)
    expect(store.can('document:write')).toBe(false)

    // OIDC / fake-oidc with principal lacking permissions array -> deny
    store.mode = 'fake-oidc'
    store.principal = { userId: 'usr_bob', orgId: 'org-alpha', roles: ['viewer'] }
    expect(store.can('document:read')).toBe(false)
    expect(store.can('document:write')).toBe(false)

    // Explicit permissions array -> strict inclusion check across role capabilities
    const viewerPerms = ['document:read', 'store:read', 'settings:read']
    const editorPerms = [...viewerPerms, 'document:write', 'document:delete', 'store:write']
    const adminPerms = [...editorPerms, 'org:manage', 'settings:manage', 'store:manage']
    const superadminPerms = [...adminPerms, 'platform:manage']

    store.principal = {
      userId: 'usr_bob',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: viewerPerms,
    }
    expect(store.permissions).toEqual(viewerPerms)
    expect(store.can('document:read')).toBe(true)
    expect(store.can('store:read')).toBe(true)
    expect(store.can('settings:read')).toBe(true)
    expect(store.can('document:write')).toBe(false)
    expect(store.can('document:delete')).toBe(false)
    expect(store.can('store:write')).toBe(false)
    expect(store.can('settings:manage')).toBe(false)

    store.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: editorPerms,
    }
    expect(store.can('document:write')).toBe(true)
    expect(store.can('document:delete')).toBe(true)
    expect(store.can('store:write')).toBe(true)
    expect(store.can('org:manage')).toBe(false)
    expect(store.can('settings:manage')).toBe(false)
    expect(store.can('store:manage')).toBe(false)

    store.principal = {
      userId: 'usr_alice',
      orgId: 'org-alpha',
      roles: ['admin'],
      permissions: adminPerms,
    }
    expect(store.can('org:manage')).toBe(true)
    expect(store.can('settings:manage')).toBe(true)
    expect(store.can('store:manage')).toBe(true)
    expect(store.can('platform:manage')).toBe(false)

    store.principal = {
      userId: 'usr_dana',
      orgId: 'org-platform',
      roles: ['superadmin'],
      permissions: superadminPerms,
    }
    expect(store.can('platform:manage')).toBe(true)
  })

  it('reports single-user mode only when the auth config says disabled', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ mode: 'disabled' }))
    const store = useAuthStore()
    await store.init()
    expect(store.mode).toBe('disabled')
    expect(store.isSingleUser).toBe(true)

    store.mode = 'fake-oidc'
    expect(store.isSingleUser).toBe(false)

    store.mode = 'oidc'
    expect(store.isSingleUser).toBe(false)
  })
})
