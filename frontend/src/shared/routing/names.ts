/**
 * Canonical route name constants — typed to keep callers honest.
 *
 * Use:
 *
 *   router.push({ name: ROUTES.DOC_WORKSPACE, params: { id } })
 *
 * instead of stringly-typed names. Adding a route requires touching
 * exactly two places: the router definition and this file.
 */

export const ROUTES = {
  // Existing legacy routes — kept until E3/E4/E5 replace them.
  HOME: 'home',
  STUDIO: 'studio',
  HISTORY: 'history',
  ANALYSIS_DETAIL: 'analysis-detail',
  DOCUMENTS: 'documents',
  SEARCH: 'search',
  SETTINGS: 'settings',
  NOT_FOUND: 'not-found',

  // 0.6.0 — Document-centric routes (#207).
  DOCS_LIBRARY: 'docs-library',
  DOC_WORKSPACE: 'doc-workspace',

  // 0.7.6 — Chat (#483): `/chat`, and `/chat/:conversationId` for one reopened.
  CHAT: 'chat',
} as const

export type RouteName = (typeof ROUTES)[keyof typeof ROUTES]
