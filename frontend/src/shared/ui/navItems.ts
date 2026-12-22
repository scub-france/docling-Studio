import { h, ref, type Component } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'

import { ROUTES } from '../routing/names'
import { matchesActive } from './navActive'

/** A 24px stroke icon drawn from `paths`, in the current text colour. */
function buildStrokeIcon(...paths: string[]): Component {
  return () =>
    h(
      'svg',
      { class: 'ui-icon ui-icon--thin', viewBox: '0 0 24 24', 'aria-hidden': 'true' },
      paths.map((d) => h('path', { d })),
    )
}

// Inline stroke icons, so the navigation needs no icon library.
const DocsIcon = buildStrokeIcon(
  'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z',
  'M14 3v5h5',
)
const SettingsIcon = buildStrokeIcon(
  'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  'M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z',
)

export type NavItem = {
  key: string
  to: RouteLocationRaw
  labelKey: string
  icon: Component
  matchPrefixes: readonly string[]
}

/**
 * Two doors (#460): the documents, each with its analyses, and the settings.
 * An analysis is opened from its document, so it lights Documents too. The
 * top bar shows them on a wide screen, the sidebar on a narrow one.
 */
export const NAV_ITEMS: readonly NavItem[] = [
  {
    key: 'docs',
    to: { name: ROUTES.DOCS_LIBRARY },
    labelKey: 'nav.docs',
    icon: DocsIcon,
    matchPrefixes: ['/docs', '/analyses'],
  },
  {
    key: 'settings',
    to: { name: ROUTES.SETTINGS },
    labelKey: 'nav.settings',
    icon: SettingsIcon,
    matchPrefixes: ['/settings'],
  },
]

/** Whether an entry stands for the page on screen. */
export function useNavActive(): (item: NavItem) => boolean {
  const route = useRoute()
  // Until the first navigation has resolved the route is still "/": no entry
  // is marked active before the page that opens is known.
  const routeReady = ref(false)
  void useRouter()
    .isReady()
    .then(() => {
      routeReady.value = true
    })
  return (item) => routeReady.value && matchesActive(route.path, item.matchPrefixes)
}
