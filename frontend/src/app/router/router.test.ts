// @vitest-environment jsdom
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

import App from '../App.vue'
import AuthCallbackPage from '../../pages/AuthCallbackPage.vue'
import { useAuthStore } from '@/features/auth'
import { resetOpenFeatureClient, useFeatureFlagStore } from '@/features/feature-flags'
import { registerAccessTokenProvider, type DevPersona } from '@/shared/auth'
import { appLocale } from '../../shared/appConfig'
import { ROUTES } from '../../shared/routing/names'
import { installRouterGuards, routes } from './index'

const StubView = defineComponent({
  name: 'StubView',
  render: () => h('div', { 'data-e2e': 'stub-view' }),
})

const buildRouter = () => createRouter({ history: createMemoryHistory(), routes })

function buildGuardedStubRouter() {
  const stubRoutes: RouteRecordRaw[] = routes.map((record) => {
    if ('redirect' in record && record.redirect !== undefined) {
      return record
    }
    return {
      ...record,
      component: record.name === ROUTES.AUTH_CALLBACK ? AuthCallbackPage : StubView,
    } as RouteRecordRaw
  })
  return installRouterGuards(
    createRouter({
      history: createMemoryHistory(),
      routes: stubRoutes,
    }),
  )
}

const PERSONAS: DevPersona[] = [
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

describe('router', () => {
  it('resolves every doc-centric and auth route to a component', () => {
    const router = buildRouter()
    const cases: Array<{ path: string; name: string }> = [
      { path: '/docs', name: ROUTES.DOCS_LIBRARY },
      { path: '/docs/new', name: ROUTES.DOCS_NEW },
      { path: '/docs/abc', name: ROUTES.DOC_WORKSPACE },
      { path: '/analyses', name: ROUTES.ANALYSIS_LIBRARY },
      { path: '/analyses/abc', name: ROUTES.ANALYSIS_DETAIL },
      { path: '/runs', name: ROUTES.RUNS },
      { path: '/runs/run-42', name: ROUTES.RUN_DETAIL },
      { path: '/auth/callback', name: ROUTES.AUTH_CALLBACK },
    ]
    for (const c of cases) {
      const resolved = router.resolve(c.path)
      expect(resolved.name, `route ${c.path}`).toBe(c.name)
      expect(resolved.matched.length, `route ${c.path} has a component`).toBeGreaterThan(0)
    }
  })

  it('keeps legacy routes functional', () => {
    const router = buildRouter()
    expect(router.resolve('/').name).toBe(ROUTES.HOME)
    expect(router.resolve('/studio').name).toBe(ROUTES.STUDIO)
    expect(router.resolve('/documents').name).toBe(ROUTES.DOCUMENTS)
    expect(router.resolve('/history').name).toBe(ROUTES.HISTORY)
    expect(router.resolve('/search').name).toBe(ROUTES.SEARCH)
    expect(router.resolve('/settings').name).toBe(ROUTES.SETTINGS)
  })

  it('redirects the retired /reasoning links into the doc workspace (#303)', () => {
    const router = buildRouter()
    // Static redirect to /docs.
    expect(router.resolve('/reasoning').matched[0]?.redirect).toBe('/docs')
    // /reasoning/:docId → /docs/:docId via a redirect function.
    const fn = router.resolve('/reasoning/abc').matched[0]?.redirect as
      | ((to: { params: { docId: string } }) => string)
      | undefined
    expect(typeof fn).toBe('function')
    expect(fn?.({ params: { docId: 'abc' } })).toBe('/docs/abc')
  })

  it('passes the document id to the doc workspace as a prop', () => {
    const router = buildRouter()
    const route = router.resolve({
      name: ROUTES.DOC_WORKSPACE,
      params: { id: 'abc' },
    })
    const propsFn = route.matched[0]?.props as
      | { default?: (r: typeof route) => unknown }
      | undefined
    const computed = (propsFn?.default ?? (() => null))(route) as { id: string }
    expect(computed.id).toBe('abc')
  })

  it('hands a citation deep link to the analysis page as props', () => {
    const router = buildRouter()
    const cases: Array<[string, unknown]> = [
      ['/analyses/an-1?ref=%23%2Ftexts%2F4&page=2', { id: 'an-1', focusRef: '#/texts/4', page: 2 }],
      ['/analyses/an-1?page=3', { id: 'an-1', focusRef: undefined, page: 3 }],
      ['/analyses/an-1?page=nope', { id: 'an-1', focusRef: undefined, page: undefined }],
    ]
    for (const [path, expected] of cases) {
      const route = router.resolve(path)
      const propsFn = route.matched[0]?.props as { default: (r: typeof route) => unknown }
      expect(propsFn.default(route), path).toEqual(expected)
    }
  })

  it('redirects unknown paths to /', () => {
    const router = buildRouter()
    const resolved = router.resolve('/nope/this/does/not/exist')
    expect(resolved.matched[0]?.redirect).toBeDefined()
  })
})

describe('router guards, /auth/callback & live tenant sync (margate-7tg.8)', () => {
  beforeEach(async () => {
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    setActivePinia(createPinia())
    window.sessionStorage.clear()
    appLocale.value = 'en'
  })

  afterEach(async () => {
    registerAccessTokenProvider(null)
    await resetOpenFeatureClient()
    document.body.innerHTML = ''
    vi.restoreAllMocks()
  })

  it('always allows /auth/callback immediately without intercepting or booting stores', async () => {
    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()
    flagStore.studioModeEnabled = false
    flagStore.ragPipelineEnabled = false

    const initSpy = vi.spyOn(authStore, 'init')
    const loadSpy = vi.spyOn(flagStore, 'load')

    const router = buildGuardedStubRouter()
    await router.push('/auth/callback?code=pkce-123&state=xyz')

    expect(router.currentRoute.value.name).toBe(ROUTES.AUTH_CALLBACK)
    expect(router.currentRoute.value.query.code).toBe('pkce-123')
    expect(initSpy).not.toHaveBeenCalled()
    expect(loadSpy).not.toHaveBeenCalled()
  })

  it('initializes authStore, syncs principal into flagStore once, and enforces surface + mode redirects', async () => {
    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()

    vi.spyOn(authStore, 'init').mockImplementation(async () => {
      authStore.mode = 'fake-oidc'
      authStore.principal = {
        userId: 'alice',
        orgId: 'org-alpha',
        roles: ['admin'],
      }
      authStore.initialized = true
    })
    vi.spyOn(flagStore, 'load').mockImplementation(async () => {
      if (flagStore.loaded) return
      flagStore.studioModeEnabled = false
      flagStore.ragPipelineEnabled = true
      flagStore.inspectModeEnabled = true
      flagStore.loaded = true
    })
    const syncSpy = vi
      .spyOn(flagStore, 'setIdentityContext')
      .mockImplementation(async (principal) => {
        if (principal) {
          flagStore.identityContext = {
            orgId: principal.orgId,
            userId: principal.userId,
            roles: [...principal.roles],
          }
        }
      })

    const router = buildGuardedStubRouter()

    // Disabled studio surface redirects /studio -> /docs
    await router.push('/studio')
    expect(authStore.init).toHaveBeenCalledTimes(1)
    expect(flagStore.load).toHaveBeenCalled()
    expect(syncSpy).toHaveBeenCalledTimes(1)
    expect(syncSpy).toHaveBeenCalledWith({
      userId: 'alice',
      orgId: 'org-alpha',
      roles: ['admin'],
    })
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)

    // Subsequent navigation with the same principal does not redundantly re-sync
    await router.push('/docs/doc-42')
    expect(syncSpy).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.name).toBe(ROUTES.DOC_WORKSPACE)
    expect(router.currentRoute.value.query.mode).toBe('parse')

    // Disabled workspace mode redirects to /docs?reason=no-mode-enabled
    flagStore.inspectModeEnabled = false
    await router.push('/docs/doc-99?mode=parse')
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
    expect(router.currentRoute.value.query.reason).toBe('no-mode-enabled')
  })

  it('AuthCallbackPage exchanges OIDC callback, syncs identity context, and replaces to returnTo', async () => {
    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()

    vi.spyOn(flagStore, 'load').mockImplementation(async () => {
      flagStore.studioModeEnabled = false
      flagStore.ragPipelineEnabled = true
      flagStore.loaded = true
    })
    const handleCallbackSpy = vi.spyOn(authStore, 'handleCallback').mockImplementation(async () => {
      authStore.mode = 'oidc'
      authStore.principal = {
        userId: 'charlie',
        orgId: 'org-beta',
        roles: ['viewer'],
        displayName: 'Charlie Beta',
      }
      authStore.initialized = true
      return '/docs'
    })
    const setIdentitySpy = vi
      .spyOn(flagStore, 'setIdentityContext')
      .mockImplementation(async (principal) => {
        if (principal) {
          flagStore.identityContext = {
            orgId: principal.orgId,
            userId: principal.userId,
            roles: [...principal.roles],
          }
        }
      })

    const router = buildGuardedStubRouter()
    await router.push('/auth/callback?code=abc&state=123')

    const wrapper = mount(AuthCallbackPage, {
      global: { plugins: [router] },
    })

    await flushPromises()

    expect(handleCallbackSpy).toHaveBeenCalledTimes(1)
    expect(setIdentitySpy).toHaveBeenCalledTimes(1)
    expect(setIdentitySpy).toHaveBeenCalledWith(authStore.principal)
    expect(router.currentRoute.value.path).toBe('/docs')
    wrapper.unmount()
  })

  it('AuthCallbackPage renders localized error message when callback fails', async () => {
    const authStore = useAuthStore()
    vi.spyOn(authStore, 'handleCallback').mockImplementation(async () => {
      authStore.error = 'Invalid PKCE state'
      throw new Error('Invalid PKCE state')
    })

    const router = buildGuardedStubRouter()
    await router.push('/auth/callback')

    const wrapper = mount(AuthCallbackPage, {
      global: { plugins: [router] },
    })

    await flushPromises()

    const errorEl = wrapper.get('[data-e2e="auth-callback-error"]')
    expect(errorEl.text()).toContain('Sign-in failed')
    expect(errorEl.text()).toContain('Invalid PKCE state')
    expect(wrapper.get('[data-e2e="auth-callback-home"]').text()).toBe('Back to home')
    wrapper.unmount()
  })

  it('App.vue mounts AuthStatusControl and re-evaluates flags + redirects live on persona switch', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)

    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()

    authStore.mode = 'fake-oidc'
    authStore.initialized = true
    authStore.personas = PERSONAS
    authStore.principal = {
      userId: 'alice',
      orgId: 'org-alpha',
      roles: ['admin'],
      displayName: 'Alice Admin',
    }

    flagStore.studioModeEnabled = true
    flagStore.ragPipelineEnabled = true
    flagStore.inspectModeEnabled = true
    flagStore.loaded = true
    flagStore.identityContext = {
      orgId: 'org-alpha',
      userId: 'alice',
      roles: ['admin'],
    }

    vi.spyOn(authStore, 'init').mockResolvedValue()
    vi.spyOn(flagStore, 'load').mockResolvedValue()

    const setIdentitySpy = vi
      .spyOn(flagStore, 'setIdentityContext')
      .mockImplementation(async (principal) => {
        if (principal) {
          flagStore.identityContext = {
            orgId: principal.orgId,
            userId: principal.userId,
            roles: [...principal.roles],
          }
          // Simulate org-beta disabling studioMode
          flagStore.studioModeEnabled = principal.orgId === 'org-alpha'
        }
      })

    vi.spyOn(authStore, 'switchPersona').mockImplementation(async (personaId) => {
      const target = PERSONAS.find((p) => p.id === personaId)
      if (target) {
        authStore.principal = {
          userId: target.id,
          orgId: target.orgId,
          roles: target.roles,
          displayName: target.displayName,
        }
      }
    })

    const router = buildGuardedStubRouter()
    await router.push('/studio')
    await router.isReady()

    const wrapper = mount(App, {
      global: {
        plugins: [pinia, router],
      },
    })

    // Header renders AuthStatusControl with org-alpha
    expect(wrapper.get('[data-e2e="auth-org-pill"]').text()).toBe('org-alpha')
    expect(router.currentRoute.value.name).toBe(ROUTES.STUDIO)

    // Switch persona from alice (org-alpha) -> charlie (org-beta) via header dropdown
    const select = wrapper.get('[data-e2e="auth-persona-select"]')
    await select.setValue('charlie')
    await flushPromises()

    expect(setIdentitySpy).toHaveBeenCalledTimes(1)
    expect(setIdentitySpy).toHaveBeenCalledWith(
      expect.objectContaining({ userId: 'charlie', orgId: 'org-beta' }),
    )
    expect(wrapper.get('[data-e2e="auth-org-pill"]').text()).toBe('org-beta')
    // Disabled studio surface immediately redirects to /docs!
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)

    // Navigate into /docs/doc-1?mode=parse while parse is enabled for org-beta,
    // then switch back to a persona whose workspace parse mode is disabled.
    await router.push('/docs/doc-1?mode=parse')
    expect(router.currentRoute.value.name).toBe(ROUTES.DOC_WORKSPACE)

    setIdentitySpy.mockImplementationOnce(async (principal) => {
      if (principal) {
        flagStore.identityContext = {
          orgId: principal.orgId,
          userId: principal.userId,
          roles: [...principal.roles],
        }
        flagStore.inspectModeEnabled = false
      }
    })

    await select.setValue('alice')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
    expect(router.currentRoute.value.query.reason).toBe('no-mode-enabled')

    wrapper.unmount()
  })

  it('redirects non-admins away from /feature-flags and lets admins access it', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)

    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()

    authStore.mode = 'fake-oidc'
    authStore.initialized = true
    authStore.principal = {
      userId: 'usr_bob',
      orgId: 'org-alpha',
      roles: ['viewer'],
    }
    flagStore.ragPipelineEnabled = true
    flagStore.loaded = true
    vi.spyOn(authStore, 'init').mockResolvedValue()
    vi.spyOn(flagStore, 'load').mockResolvedValue()
    vi.spyOn(flagStore, 'setIdentityContext').mockResolvedValue()

    const router = buildGuardedStubRouter()
    await router.push('/feature-flags')
    await router.isReady()
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)

    // Elevate to admin -> /feature-flags is now permitted
    authStore.principal = {
      userId: 'usr_alice',
      orgId: 'org-alpha',
      roles: ['admin'],
    }
    await router.push('/feature-flags')
    expect(router.currentRoute.value.name).toBe(ROUTES.FEATURE_FLAGS)
  })

  it('redirects away from /drive when googleDrive flag is disabled and permits access when enabled', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)

    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()

    authStore.mode = 'fake-oidc'
    authStore.initialized = true
    authStore.principal = {
      userId: 'usr_bob',
      orgId: 'org-alpha',
      roles: ['viewer'],
    }
    flagStore.ragPipelineEnabled = true
    flagStore.googleDriveEnabled = false
    flagStore.loaded = true
    vi.spyOn(authStore, 'init').mockResolvedValue()
    vi.spyOn(flagStore, 'load').mockResolvedValue()
    vi.spyOn(flagStore, 'setIdentityContext').mockResolvedValue()

    const router = buildGuardedStubRouter()
    await router.push('/drive')
    await router.isReady()
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)

    flagStore.googleDriveEnabled = true
    await router.push('/drive')
    expect(router.currentRoute.value.name).toBe(ROUTES.GOOGLE_DRIVE)
  })
})
