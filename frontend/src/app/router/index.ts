import {
  createMemoryHistory,
  createRouter,
  createWebHistory,
  type RouteLocationNormalized,
  type RouteLocationRaw,
  type Router,
} from 'vue-router'

import { useAuthStore } from '@/features/auth'
import { useFeatureFlagStore } from '../../features/feature-flags/store'
import { isDocMode, type DocMode } from '../../shared/routing/modes'
import { ROUTES } from '../../shared/routing/names'
import { resolveMode } from '../../shared/routing/resolveMode'
import { resolveSurface } from '../../shared/routing/resolveSurface'
import { routes } from './routes'

export { routes }

let bootstrapInFlight: Promise<ReturnType<typeof useFeatureFlagStore>> | null = null

/**
 * Coordinates initial auth + feature-flag bootstrap so `main.ts` warm-up and
 * `router.beforeEach` share one idempotent in-flight promise.
 */
export async function bootstrapAuthAndFlags(): Promise<ReturnType<typeof useFeatureFlagStore>> {
  const authStore = useAuthStore()
  const flagStore = useFeatureFlagStore()

  if (authStore.initialized && flagStore.loaded) {
    return flagStore
  }

  if (bootstrapInFlight) {
    return bootstrapInFlight
  }

  const run = (async () => {
    await Promise.all([authStore.init(), flagStore.load()])
    return flagStore
  })()

  bootstrapInFlight = run
  try {
    return await run
  } finally {
    if (bootstrapInFlight === run) {
      bootstrapInFlight = null
    }
  }
}

/**
 * Mode gating for the doc workspace: `null` when the requested mode stands,
 * otherwise the redirect to the first enabled mode (or to the library when
 * none is).
 */
function resolveModeRedirect(
  to: Pick<RouteLocationNormalized, 'path' | 'query' | 'hash'>,
  flags: Record<DocMode, boolean>,
): RouteLocationRaw | null {
  const requestedRaw = Array.isArray(to.query.mode) ? to.query.mode[0] : to.query.mode
  const requested = isDocMode(requestedRaw) ? requestedRaw : undefined
  const resolved = resolveMode(requested, flags)

  if (resolved === null) {
    return {
      name: ROUTES.DOCS_LIBRARY,
      query: { reason: 'no-mode-enabled' },
    }
  }
  if (resolved !== requested) {
    return {
      path: to.path,
      query: { ...to.query, mode: resolved },
      hash: to.hash,
    }
  }
  return null
}

/**
 * Pure surface + workspace mode redirect check used by `router.beforeEach`.
 */
export function resolveGuardRedirect(
  to: Pick<RouteLocationNormalized, 'name' | 'path' | 'query' | 'hash'>,
  flagStore: Pick<
    ReturnType<typeof useFeatureFlagStore>,
    'studioModeEnabled' | 'ragPipelineEnabled' | 'getModeFlags'
  >,
): RouteLocationRaw | null {
  const name = String(to.name ?? '')

  const surfaceRedirect = resolveSurface(name, {
    studio: flagStore.studioModeEnabled,
    rag: flagStore.ragPipelineEnabled,
  })
  if (surfaceRedirect !== null) {
    return { name: surfaceRedirect }
  }

  if (to.name !== ROUTES.DOC_WORKSPACE) {
    return null
  }

  return resolveModeRedirect(to, flagStore.getModeFlags())
}

/**
 * Installs OIDC callback bypass, coordinated auth + flag bootstrap, surface
 * gating (#257), and workspace mode gating (#210) onto a router instance.
 */
export function installRouterGuards(targetRouter: Router): Router {
  targetRouter.beforeEach(async (to) => {
    if (to.name === ROUTES.AUTH_CALLBACK) {
      return true
    }

    const flagStore = await bootstrapAuthAndFlags()
    return resolveGuardRedirect(to, flagStore) ?? true
  })

  return targetRouter
}

export const router = installRouterGuards(
  createRouter({
    history: typeof window !== 'undefined' ? createWebHistory() : createMemoryHistory(),
    routes,
  }),
)
