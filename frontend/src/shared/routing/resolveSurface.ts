import { ROUTES } from './names'

/**
 * Surface gating (#257).
 *
 * // REMOVE BY 1.0.0: surface gating (`studio.mode` vs `rag.pipeline`) retires
 * // in 1.0.0 when the legacy Studio surface is deleted and RAG becomes sole surface.
 *
 * Two master flags select which UI surface is exposed:
 * - `studioMode` (`studio.mode`, deprecated 1.0.0) gates the legacy Studio surface
 * - `ragPipeline` (`rag.pipeline`, deprecated 1.0.0) gates the doc-centric RAG pipeline
 *
 * `resolveSurface` is a pure helper consumed by the router's `beforeEach`
 * guard. Returns the target route name to redirect to, or `null` when
 * the requested route is allowed.
 */

// REMOVE BY 1.0.0: legacy Studio surface routes gated by `studio.mode`
export const STUDIO_SURFACE_ROUTES: ReadonlySet<string> = new Set([
  ROUTES.STUDIO,
  ROUTES.HISTORY,
  ROUTES.DOCUMENTS,
  ROUTES.SEARCH,
])

export const RAG_SURFACE_ROUTES: ReadonlySet<string> = new Set([
  ROUTES.DOCS_LIBRARY,
  ROUTES.DOCS_NEW,
  ROUTES.DOC_WORKSPACE,
  ROUTES.GOOGLE_DRIVE,
  ROUTES.RUNS,
  ROUTES.RUN_DETAIL,
])

export interface SurfaceFlags {
  studio: boolean
  rag: boolean
}

export function resolveSurface(routeName: string, flags: SurfaceFlags): string | null {
  // REMOVE BY 1.0.0: redirect legacy Studio surface routes when `studio.mode` is off
  if (STUDIO_SURFACE_ROUTES.has(routeName) && !flags.studio) {
    return flags.rag ? ROUTES.DOCS_LIBRARY : ROUTES.HOME
  }
  if (RAG_SURFACE_ROUTES.has(routeName) && !flags.rag) {
    return flags.studio ? ROUTES.STUDIO : ROUTES.HOME
  }
  return null
}
