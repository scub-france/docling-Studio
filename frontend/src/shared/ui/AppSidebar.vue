<template>
  <aside class="sidebar" data-e2e="sidebar" :class="{ open }">
    <nav class="sidebar-nav">
      <RouterLink
        v-for="item in items"
        :key="item.key"
        :to="item.to"
        class="nav-item"
        :class="{ active: isActive(item) }"
        :title="open ? undefined : t(item.labelKey)"
        :data-e2e="`nav-${item.key}`"
      >
        <component :is="item.icon" class="nav-icon" />
        <span class="nav-label">{{ t(item.labelKey) }}</span>
      </RouterLink>
    </nav>

    <div class="sidebar-footer">
      <div
        v-if="ingestionEnabled && ingestionStore.available"
        class="opensearch-status"
        :title="
          ingestionStore.opensearchConnected
            ? t('ingestion.opensearchConnected')
            : t('ingestion.opensearchDisconnected')
        "
      >
        <span
          class="status-dot"
          :class="ingestionStore.opensearchConnected ? 'connected' : 'disconnected'"
        />
        <span class="status-label ui-mono">OpenSearch</span>
      </div>
      <div class="footer-row">
        <span class="version ui-mono">v{{ version }}</span>
        <a
          class="github-badge"
          href="https://github.com/scub-france/Docling-Studio"
          target="_blank"
          rel="noopener"
        >
          <img
            src="https://img.shields.io/github/stars/scub-france/Docling-Studio?style=social"
            alt="GitHub Stars"
            height="20"
          />
        </a>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, h, onMounted, onBeforeUnmount, ref, type Component } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'

import { useFeatureFlagStore } from '../../features/feature-flags/store'
import { useIngestionStore } from '../../features/ingestion/store'
import { useI18n } from '../i18n'
import { ROUTES } from '../routing/names'
import { matchesActive } from './navActive'

const featureStore = useFeatureFlagStore()
const ingestionStore = useIngestionStore()
const ingestionEnabled = computed(() => featureStore.isEnabled('ingestion'))
const version = computed(() => featureStore.appVersion)
const route = useRoute()
const { t } = useI18n()

defineProps({
  open: { type: Boolean, default: false },
})

/** A 24px stroke icon drawn from `paths`, in the current text colour. */
function strokeIcon(...paths: string[]): Component {
  return () =>
    h(
      'svg',
      {
        viewBox: '0 0 24 24',
        fill: 'none',
        stroke: 'currentColor',
        'stroke-width': 1.8,
        'stroke-linecap': 'round',
        'stroke-linejoin': 'round',
        'aria-hidden': 'true',
      },
      paths.map((d) => h('path', { d })),
    )
}

// Inline stroke icons, so the sidebar needs no icon library.
const HomeIcon = strokeIcon('M3 10.5 12 3l9 7.5', 'M5 9v11h5v-6h4v6h5V9')
const DocsIcon = strokeIcon(
  'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z',
  'M14 3v5h5',
)
const AnalysesIcon = strokeIcon(
  'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z',
  'M7 8h10M7 12h10M7 16h6',
)
const SettingsIcon = strokeIcon(
  'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  'M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z',
)

type NavItem = {
  key: string
  to: RouteLocationRaw
  labelKey: string
  icon: Component
  matchPrefixes: readonly string[]
}

const items: NavItem[] = [
  {
    key: 'home',
    to: { name: ROUTES.HOME },
    labelKey: 'nav.home',
    icon: HomeIcon,
    matchPrefixes: ['/'],
  },
  {
    key: 'docs',
    to: { name: ROUTES.DOCS_LIBRARY },
    labelKey: 'nav.docs',
    icon: DocsIcon,
    matchPrefixes: ['/docs'],
  },
  {
    key: 'analyses',
    to: { name: ROUTES.ANALYSIS_LIBRARY },
    labelKey: 'nav.analyses',
    icon: AnalysesIcon,
    matchPrefixes: ['/analyses'],
  },
  {
    key: 'settings',
    to: { name: ROUTES.SETTINGS },
    labelKey: 'nav.settings',
    icon: SettingsIcon,
    matchPrefixes: ['/settings'],
  },
]

// Until the first navigation has resolved the route is still "/": marking an
// entry active then would light Home for an instant on every hard load.
const routeReady = ref(false)
void useRouter()
  .isReady()
  .then(() => {
    routeReady.value = true
  })

function isActive(item: NavItem): boolean {
  return routeReady.value && matchesActive(route.path, item.matchPrefixes)
}

onMounted(() => {
  if (ingestionEnabled.value) {
    ingestionStore.checkAvailability()
    ingestionStore.startPolling(30_000)
  }
})

onBeforeUnmount(() => {
  ingestionStore.stopPolling()
})
</script>

<style scoped>
/* Open: icons and labels. Folded: a rail of icons, each named by its title. */
.sidebar {
  --rail-width: 56px;

  display: flex;
  flex: none;
  flex-direction: column;
  width: var(--rail-width);
  height: 100%;
  overflow: hidden;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
  transition: width 200ms var(--ease-out);
}

.sidebar.open {
  width: var(--sidebar-width);
}

.sidebar-nav {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  padding: 12px 10px;
  overflow: hidden;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 11px;
  height: 36px;
  padding: 0 10px;
  overflow: hidden;
  border-radius: var(--radius);
  color: var(--text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  transition:
    background-color var(--transition),
    color var(--transition);
}

.nav-item:hover {
  background: var(--bg-hover);
  color: var(--text);
}

.nav-item:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

/* A soft pill: the icon carries the accent, the label stays plain text. */
.nav-item.active {
  background: var(--bg-elevated);
  color: var(--text);
}

.nav-item.active .nav-icon {
  color: var(--accent);
}

.nav-icon {
  flex: none;
  width: 16px;
  height: 16px;
}

/* Labels fade rather than vanish, so they stay in the accessible name. */
.nav-label {
  transition: opacity 160ms var(--ease-out);
}

.sidebar:not(.open) .nav-label {
  opacity: 0;
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 20px 14px;
  overflow: hidden;
  border-top: 1px solid var(--border);
  white-space: nowrap;
}

.opensearch-status {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: default;
}

.status-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.status-dot.connected {
  background: var(--success);
}

.status-dot.disconnected {
  background: var(--error);
}

.status-label,
.version {
  color: var(--text-muted);
}

.footer-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  transition: opacity 160ms var(--ease-out);
}

/* Folded, the footer keeps only the status dot, centred under the icons. */
.sidebar:not(.open) .sidebar-footer {
  padding-inline: 0;
  align-items: center;
}

.sidebar:not(.open) .status-label {
  display: none;
}

.sidebar:not(.open) .footer-row {
  visibility: hidden;
  height: 0;
  opacity: 0;
}

.github-badge {
  display: flex;
  border-radius: var(--radius-sm);
  opacity: 0.75;
  transition: opacity var(--transition);
}

.github-badge:hover {
  opacity: 1;
}

.github-badge:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
  opacity: 1;
}

@media (prefers-reduced-motion: reduce) {
  .sidebar,
  .nav-item,
  .nav-label,
  .footer-row {
    transition: none;
  }
}
</style>
