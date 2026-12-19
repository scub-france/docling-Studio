/**
 * Centralised localStorage keys.
 *
 * Every key the frontend writes to `localStorage` lives here so we have a
 * single place to audit naming, namespace collisions, or migrations. All
 * keys share the `docling-` prefix to avoid clashing with other apps that
 * might be served from the same origin (e.g. on Hugging Face Spaces).
 */
export const STORAGE_KEYS = {
  theme: 'docling-theme',
  locale: 'docling-locale',
  // Settings sections the viewer folded (a JSON list of section ids).
  settingsCollapsed: 'docling-settings-collapsed',
  // The reading line of the analysis scene is shown ('on') or hidden ('off').
  readingLine: 'docling-reading-line',
  // Every block of the analysis scene is outlined ('on') or only the picked ones ('off').
  showBlocks: 'docling-show-blocks',
  // The structure drawer of the analysis scene is open ('on') or closed ('off').
  structureOpen: 'docling-structure-open',
  // The block panel follows the selection in Page view ('on') or waits to be asked for ('off').
  blockPanel: 'docling-block-panel',
  // The viewer waved the sample document away ('on'): the empty library no longer offers it.
  sampleDismissed: 'docling-sample-dismissed',
  // The admin token Settings was unlocked with (#466). In sessionStorage, not localStorage.
  adminToken: 'docling-admin-token',
  // Custom desktop/tablet width (in px) for the resizable app sidebar.
  sidebarWidth: 'docling-sidebar-width',
} as const

export type StorageKey = (typeof STORAGE_KEYS)[keyof typeof STORAGE_KEYS]
