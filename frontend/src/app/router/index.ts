import {
  createMemoryHistory,
  createRouter,
  createWebHistory,
  type RouteLocationNormalized,
  type RouteLocationRaw,
  type Router,
} from 'vue-router'

import { useAuthStore, type PrincipalView } from '@/features/auth'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { isDocMode, type DocMode } from '../../shared/routing/modes'
import { ROUTES } from '../../shared/routing/names'
import { resolveMode } from '../../shared/routing/resolveMode'
import { resolveSurface } from '../../shared/routing/resolveSurface'
import { routes } from './routes'

export { routes }

type PrincipalIdentity = Pick<PrincipalView, 'orgId' | 'userId' | 'roles'>

interface IdentitySyncState {
  syncedKey: string | null
  inFlight: Promise<void> | null
}

const syncStateByStore = new WeakMap<object, IdentitySyncState>()

function getSyncState(store: object): IdentitySyncState {
  let state = syncStateByStore.get(store)
  if (!state) {
    state = { syncedKey: null, inFlight: null }
    syncStateByStore.set(store, state)
  }
  return state
}

function formatPrincipalKey(principal: PrincipalIdentity | null | undefined): string | null {
  if (!principal) return null
  const roles = Array.isArray(principal.roles) ? principal.roles.join(',') : ''
  return `${principal.orgId}::${principal.userId}::${roles}`
}

function matchesStoreIdentity(
  storeIdentity: { orgId: string; userId: string; roles: string[] } | undefined,
  principal: PrincipalIdentity,
): boolean {
  if (!storeIdentity) return false
  const principalRoles = principal.roles ?? []
  if (
    storeIdentity.orgId !== principal.orgId ||
    storeIdentity.userId !== principal.userId ||
    storeIdentity.roles.length !== principalRoles.length
  ) {
    return false
  }
  return storeIdentity.roles.every((role, idx) => role === principalRoles[idx])
}

function tryResolveAuthStore(): ReturnType<typeof useAuthStore> | null {
  try {
    return useAuthStore()
  } catch {
    return null
  }
}

export function markIdentitySynced(
  flagStore: object,
  principal: PrincipalIdentity | null | undefined,
): void {
  const state = getSyncState(flagStore)
  state.syncedKey = formatPrincipalKey(principal)
}

/**
 * Coordinates authentication initialization with OpenFeature identity context
 * and `/api/health` capability loading. Shares a single in-flight promise per
 * store instance so concurrent boot warm-up (`main.ts`) and `router.beforeEach`
 * never race or duplicate requests.
 */
export async function bootstrapAuthAndFlags(): Promise<ReturnType<typeof useFeatureFlagStore>> {
  const authStore = tryResolveAuthStore()
  const flagStore = useFeatureFlagStore()
  const state = getSyncState(flagStore as object)

  if (state.inFlight) {
    await state.inFlight
    return flagStore
  }

  const run = (async () => {
    if (authStore && !authStore.initialized && typeof authStore.init === 'function') {
      await authStore.init()
    }

    const principal = authStore?.principal ?? null
    const principalKey = formatPrincipalKey(principal)
    const needsIdentitySync =
      principal !== null &&
      typeof flagStore.setIdentityContext === 'function' &&
      state.syncedKey !== principalKey &&
      !matchesStoreIdentity(flagStore.identityContext, principal)

    await flagStore.load()

    if (needsIdentitySync && principal) {
      await flagStore.setIdentityContext(principal)
      state.syncedKey = principalKey
    } else if (principal && matchesStoreIdentity(flagStore.identityContext, principal)) {
      state.syncedKey = principalKey
    }
  })()

  state.inFlight = run
  try {
    await run
  } finally {
    if (state.inFlight === run) {
      state.inFlight = null
    }
  }

  return flagStore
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
 * Pure surface + admin access + workspace mode redirect check used by both
 * `router.beforeEach` and live tenant re-evaluation in `App.vue`.
 */
export function resolveGuardRedirect(
  to: Pick<RouteLocationNormalized, 'name' | 'path' | 'query' | 'hash'>,
  flagStore: Pick<
    ReturnType<typeof useFeatureFlagStore>,
    'studioModeEnabled' | 'ragPipelineEnabled' | 'getModeFlags'
  > &
    Partial<Pick<ReturnType<typeof useFeatureFlagStore>, 'isEnabled'>>,
  options?: { isAdmin?: boolean },
): RouteLocationRaw | null {
  const name = String(to.name ?? '')

  if (name === ROUTES.FEATURE_FLAGS && options?.isAdmin === false) {
    if (flagStore.ragPipelineEnabled) return { name: ROUTES.DOCS_LIBRARY }
    if (flagStore.studioModeEnabled) return { name: ROUTES.STUDIO }
    return { name: ROUTES.HOME }
  }

  if (
    name === ROUTES.GOOGLE_DRIVE &&
    typeof flagStore.isEnabled === 'function' &&
    !flagStore.isEnabled('googleDrive')
  ) {
    if (flagStore.ragPipelineEnabled) return { name: ROUTES.DOCS_LIBRARY }
    if (flagStore.studioModeEnabled) return { name: ROUTES.STUDIO }
    return { name: ROUTES.HOME }
  }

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
 * gating (#257), admin route gating, and workspace mode gating (#210) onto a
 * router instance.
 */
export function installRouterGuards(targetRouter: Router): Router {
  targetRouter.beforeEach(async (to) => {
    if (to.name === ROUTES.AUTH_CALLBACK) {
      return true
    }

    const flagStore = await bootstrapAuthAndFlags()
    const authStore = tryResolveAuthStore()
    return (
      resolveGuardRedirect(to, flagStore, {
        isAdmin: authStore ? authStore.isAdmin : true,
      }) ?? true
    )
  })

  return targetRouter
}

export const router = installRouterGuards(
  createRouter({
    history: typeof window !== 'undefined' ? createWebHistory() : createMemoryHistory(),
    routes,
  }),
)
