import type { RouteLocationNormalized, RouteRecordRaw } from 'vue-router'

import { parseMode } from '../../shared/routing/modes'
import { ROUTES } from '../../shared/routing/names'

/**
 * Route table used by the production router and by tests.
 *
 * Lives in its own file so importing the router definition doesn't
 * trigger `createWebHistory()` (which needs `window` and breaks the
 * default node-environment vitest tests). Tests build a router with
 * `createMemoryHistory()` over this same table.
 */
export const routes: RouteRecordRaw[] = [
  // ---------------------------------------------------------------------------
  // Legacy routes — kept functional during the 0.6.0 transition.
  // ---------------------------------------------------------------------------
  {
    path: '/',
    name: ROUTES.HOME,
    component: () => import('../../pages/HomePage.vue'),
  },
  {
    path: '/studio',
    name: ROUTES.STUDIO,
    component: () => import('../../pages/StudioPage.vue'),
  },
  {
    path: '/history',
    name: ROUTES.HISTORY,
    component: () => import('../../pages/HistoryPage.vue'),
  },
  {
    // The list of every analysis is gone (#460): a document carries its own
    // analyses, in the library. Old links land there.
    path: '/analyses',
    redirect: { name: ROUTES.DOCS_LIBRARY },
  },
  {
    // Also where the MCP server's citation deep links land: `?ref=` focuses an
    // element of this parse, `?page=` opens one of its pages.
    path: '/analyses/:id',
    name: ROUTES.ANALYSIS_DETAIL,
    component: () => import('../../pages/AnalysisDetailPage.vue'),
    props: (route: RouteLocationNormalized) => ({
      id: String(route.params.id),
      focusRef: typeof route.query.ref === 'string' ? route.query.ref : undefined,
      page: Number(route.query.page) || undefined,
    }),
  },
  {
    path: '/documents',
    name: ROUTES.DOCUMENTS,
    component: () => import('../../pages/DocumentsPage.vue'),
  },
  {
    path: '/search',
    name: ROUTES.SEARCH,
    component: () => import('../../pages/SearchPage.vue'),
  },
  // #303 — the standalone /reasoning workspace is gone; questions are asked
  // from Ask, the panel of an analysis (#462). Redirect circulating deep
  // links so shared URLs don't 404 (mode defaults to parse on /docs/:id).
  {
    path: '/reasoning',
    redirect: '/docs',
  },
  {
    path: '/reasoning/:docId',
    redirect: (to) => `/docs/${to.params.docId}`,
  },
  {
    path: '/settings',
    name: ROUTES.SETTINGS,
    component: () => import('../../pages/SettingsPage.vue'),
  },

  // ---------------------------------------------------------------------------
  // 0.6.0 — Document-centric routes (#207). Placeholder pages until E3/E4/E5
  // implement them; the legacy routes above keep working in parallel.
  // ---------------------------------------------------------------------------
  {
    path: '/docs',
    name: ROUTES.DOCS_LIBRARY,
    component: () => import('../../pages/DocsLibraryPage.vue'),
  },
  // Import opens the file picker from where it is (#472): the old page leads to the library.
  { path: '/docs/new', redirect: { name: ROUTES.DOCS_LIBRARY } },
  {
    path: '/docs/:id',
    name: ROUTES.DOC_WORKSPACE,
    component: () => import('../../pages/DocWorkspacePage.vue'),
    props: (route: RouteLocationNormalized) => ({
      id: String(route.params.id),
      mode: parseMode(route.query.mode),
    }),
  },

  // ---------------------------------------------------------------------------
  // Chat (#483): `/chat` starts a conversation, `/chat/:conversationId` reopens
  // one. One record for both, so the page stays mounted when a first question
  // gives the conversation its address. The guard sends both away while Chat
  // is hidden.
  // ---------------------------------------------------------------------------
  {
    path: '/chat/:conversationId?',
    name: ROUTES.CHAT,
    component: () => import('../../features/chat').then((chat) => chat.ChatPage),
    props: (route: RouteLocationNormalized) => ({
      conversationId: route.params.conversationId ? String(route.params.conversationId) : undefined,
    }),
  },

  // ---------------------------------------------------------------------------
  // 404 — must come last.
  // ---------------------------------------------------------------------------
  {
    path: '/:pathMatch(.*)*',
    name: ROUTES.NOT_FOUND,
    redirect: '/',
  },
]
