import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { installRouterGuards, routes } from './index'
import { ROUTES } from '../../shared/routing/names'
import { useAuthStore } from '@/features/auth'
import { useFeatureFlagStore } from '@/features/feature-flags/store'

/**
 * Router test — uses `createMemoryHistory` so we don't need `window`
 * (vitest defaults to the node environment for performance). The
 * production router builds the same `routes` table on top of
 * `createWebHistory` in `index.ts`.
 */
const buildRouter = () => createRouter({ history: createMemoryHistory(), routes })

describe('router', () => {
  it('resolves every doc-centric route to a component', () => {
    const router = buildRouter()
    const cases: Array<{ path: string; name: string }> = [
      { path: '/docs', name: ROUTES.DOCS_LIBRARY },
      { path: '/docs/abc', name: ROUTES.DOC_WORKSPACE },
      { path: '/analyses/abc', name: ROUTES.ANALYSIS_DETAIL },
    ]
    for (const c of cases) {
      const resolved = router.resolve(c.path)
      expect(resolved.name, `route ${c.path}`).toBe(c.name)
      expect(resolved.matched.length, `route ${c.path} has a component`).toBeGreaterThan(0)
    }
  })

  it('sends the old import page to the documents library (#472)', async () => {
    const router = buildRouter()
    await router.push('/docs/new')
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
  })

  it('sends the old list of analyses to the documents library (#460)', async () => {
    const router = buildRouter()
    await router.push('/analyses')
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
    expect(router.currentRoute.value.path).toBe('/docs')
  })

  it('resolves the share-link redemption route with the token in the fragment', () => {
    const router = buildRouter()
    const resolved = router.resolve('/share-link#dsl_token')
    expect(resolved.name).toBe(ROUTES.SHARE_LINK)
    expect(resolved.hash).toBe('#dsl_token')
    expect(resolved.matched.length).toBeGreaterThan(0)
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

  it('redirects /documents/:id deep links into the doc workspace', async () => {
    const router = buildRouter()
    await router.push('/documents/doc-uuid-123?mode=inspect#p2')
    expect(router.currentRoute.value.name).toBe(ROUTES.DOC_WORKSPACE)
    expect(router.currentRoute.value.params.id).toBe('doc-uuid-123')
    expect(router.currentRoute.value.query.mode).toBe('inspect')
    expect(router.currentRoute.value.hash).toBe('#p2')
  })

  it('redirects unknown paths to /', () => {
    const router = buildRouter()
    const resolved = router.resolve('/nope/this/does/not/exist')
    expect(resolved.matched[0]?.redirect).toBeDefined()
  })

  it('sends the retired /runs pages to the catch-all', () => {
    const router = buildRouter()
    for (const path of ['/runs', '/runs/run-42']) {
      expect(router.resolve(path).name, path).toBe(ROUTES.NOT_FOUND)
    }
  })

  it('resolves /auth/callback to AuthCallbackPage', () => {
    const router = buildRouter()
    const resolved = router.resolve('/auth/callback')
    expect(resolved.name).toBe(ROUTES.AUTH_CALLBACK)
    expect(resolved.matched.length).toBeGreaterThan(0)
  })
})

describe('installRouterGuards', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('bypasses auth and flag bootstrap on /auth/callback', async () => {
    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()
    const authInitSpy = vi.spyOn(authStore, 'init').mockResolvedValue()
    const flagLoadSpy = vi.spyOn(flagStore, 'load').mockResolvedValue()

    const guarded = installRouterGuards(createRouter({ history: createMemoryHistory(), routes }))
    await guarded.push('/auth/callback?code=abc&state=123')
    await guarded.isReady()

    expect(guarded.currentRoute.value.name).toBe(ROUTES.AUTH_CALLBACK)
    expect(authInitSpy).not.toHaveBeenCalled()
    expect(flagLoadSpy).not.toHaveBeenCalled()
  })

  it('bootstraps auth and flags on normal routes and applies surface redirects', async () => {
    const authStore = useAuthStore()
    const flagStore = useFeatureFlagStore()
    const authInitSpy = vi.spyOn(authStore, 'init').mockImplementation(async () => {
      authStore.initialized = true
    })
    const flagLoadSpy = vi.spyOn(flagStore, 'load').mockImplementation(async () => {
      flagStore.studioModeEnabled = false
      flagStore.ragPipelineEnabled = true
      flagStore.loaded = true
    })

    const guarded = installRouterGuards(createRouter({ history: createMemoryHistory(), routes }))
    await guarded.push('/studio')
    await guarded.isReady()

    expect(authInitSpy).toHaveBeenCalledTimes(1)
    expect(flagLoadSpy).toHaveBeenCalledTimes(1)
    expect(guarded.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
  })
})
