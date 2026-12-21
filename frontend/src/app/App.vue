<template>
  <div class="app-layout">
    <header class="topbar">
      <button
        v-if="showAppShell"
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon"
        data-e2e="burger-btn"
        :aria-label="sidebarOpen ? t('nav.collapse') : t('nav.expand')"
        :aria-expanded="sidebarOpen"
        :title="sidebarOpen ? t('nav.collapse') : t('nav.expand')"
        @click="sidebarOpen = !sidebarOpen"
      >
        <svg class="ui-icon ui-icon--thin topbar-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      </button>
      <RouterLink :to="{ name: ROUTES.HOME }" class="topbar-logo" data-e2e="topbar-logo">
        <img src="/logo.png" alt="" class="topbar-logo-icon" />
        <span class="topbar-logo-text">Docling Studio</span>
      </RouterLink>
      <div v-if="isDev" class="dev-route-indicator" data-e2e="dev-route-indicator">
        <span class="dev-route-indicator-tag">DEV</span>
        {{ getRouteLabel(route) }}
      </div>
      <div class="topbar-spacer" />
      <AccessRequestsInbox v-if="showAppShell && authStore.mode !== 'disabled'" />
      <AuthStatusControl v-if="!showWelcomeGate" />
      <button
        v-if="showWelcomeGate"
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--sm topbar-locale-btn"
        data-e2e="topbar-locale-toggle"
        :aria-label="localeToggleLabel"
        :title="localeToggleLabel"
        @click="toggleLocale"
      >
        {{ settings.locale === 'fr' ? 'EN' : 'FR' }}
      </button>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon"
        data-e2e="theme-toggle"
        :aria-label="themeToggleLabel"
        :title="themeToggleLabel"
        @click="toggleTheme"
      >
        <!-- The icon shows where the click leads: a moon in the light theme. -->
        <svg
          v-if="settings.theme === 'light'"
          class="ui-icon ui-icon--thin topbar-icon"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
        </svg>
        <svg
          v-else
          class="ui-icon ui-icon--thin topbar-icon"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4" />
          <path
            d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"
          />
        </svg>
      </button>
    </header>

    <div v-if="showDisclaimer && showAppShell" class="disclaimer-banner" role="alert">
      {{ t('disclaimer.banner').replace('{n}', String(flagStore.maxFileSizeMb || 50)) }}
      <button
        type="button"
        class="disclaimer-close"
        :aria-label="t('disclaimer.close')"
        :title="t('disclaimer.close')"
        @click="dismissDisclaimer"
      >
        <CloseIcon class="ui-icon--14 ui-icon--thin" />
      </button>
    </div>

    <div class="app-body">
      <AppSidebar v-if="showAppShell" v-model:open="sidebarOpen" />
      <main class="main">
        <div
          v-if="showAuthBootLoading"
          class="auth-boot-loading"
          role="status"
          aria-live="polite"
          data-e2e="auth-boot-loading"
        >
          <span class="ui-spinner" aria-hidden="true" />
          <span class="ui-sr-only">{{ t('auth.callback.loadingTitle') }}</span>
        </div>
        <AuthWelcomePage v-else-if="showWelcomeGate" />
        <!-- A short fade between screens. No key on the page: a change of
             params alone (another analysis, another document) keeps reusing
             the mounted page as before, so only a change of screen fades. -->
        <RouterView v-else v-slot="{ Component }">
          <Transition name="page" mode="out-in">
            <component :is="Component" />
          </Transition>
        </RouterView>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { AccessRequestsInbox, useAccessRequestStore } from '@/features/access-requests'
import { AuthStatusControl, useAuthStore } from '@/features/auth'
import { useAdminConfigStore } from '@/features/admin-config'
import { useAnalysisStore } from '@/features/analysis'
import { useAnalysisEditorStore } from '@/features/analysis-editor'
import { useAskStore } from '@/features/ask'
import { useCollaborationStore } from '@/features/collaboration'
import { useDocumentStore } from '@/features/document'
import { useLibraryStore } from '@/features/library'
import { useMcpConfigStore } from '@/features/mcp-config'
import { AppSidebar } from '@/shared/ui'
import { CloseIcon } from '@/shared/ui/icons'
import AuthWelcomePage from '../pages/AuthWelcomePage.vue'
import { useSettingsStore } from '../features/settings/store'
import { useFeatureFlag } from '../features/feature-flags'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import { getRouteLabel } from '../shared/routing/routeLabel'

const settings = useSettingsStore()
const authStore = useAuthStore()
const flagStore = useFeatureFlagStore()
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const isDev = import.meta.env.DEV

const sidebarOpen = ref(typeof window !== 'undefined' ? window.innerWidth > 768 : true)
const disclaimerEnabled = useFeatureFlag('disclaimer')
const disclaimerDismissed = ref(false)
const showDisclaimer = computed(() => disclaimerEnabled.value && !disclaimerDismissed.value)

const isAuthCallbackRoute = computed(
  () =>
    route.name === ROUTES.AUTH_CALLBACK ||
    (typeof window !== 'undefined' && window.location.pathname === '/auth/callback'),
)
const showAppShell = computed(
  () => !isAuthCallbackRoute.value && authStore.initialized && authStore.authenticated,
)
const showWelcomeGate = computed(
  () => !isAuthCallbackRoute.value && authStore.initialized && !authStore.authenticated,
)
const showAuthBootLoading = computed(() => !isAuthCallbackRoute.value && !authStore.initialized)

const localeToggleLabel = computed(() =>
  settings.locale === 'fr' ? t('nav.localeToEn') : t('nav.localeToFr'),
)

function toggleLocale() {
  settings.setLocale(settings.locale === 'fr' ? 'en' : 'fr')
}

const themeToggleLabel = computed(() =>
  settings.theme === 'light' ? t('nav.themeToDark') : t('nav.themeToLight'),
)

function toggleTheme() {
  settings.setTheme(settings.theme === 'light' ? 'dark' : 'light')
}

function dismissDisclaimer() {
  disclaimerDismissed.value = true
}

function getPrincipalIdentityKey(
  principal: { orgId: string; userId: string } | null | undefined,
): string | null {
  return principal ? `${principal.orgId}::${principal.userId}` : null
}

function resetDomainStores(): void {
  useDocumentStore().reset()
  useCollaborationStore().reset()
  useAccessRequestStore().reset()
  useLibraryStore().reset()
  useAnalysisStore().reset()
  useAnalysisEditorStore().reset()
  useAskStore().reset()
  useAdminConfigStore().clear()
  useMcpConfigStore().clear()
}

watch(
  () => ({
    principal: authStore.principal,
    initialized: authStore.initialized,
  }),
  async (next, prev) => {
    const newKey = getPrincipalIdentityKey(next.principal)
    const oldKey = getPrincipalIdentityKey(prev?.principal)
    if (newKey === oldKey) return

    // Initial boot (`initialized: false, principal: null` -> settled) is handled by
    // `bootstrapAuthAndFlags`; `/auth/callback` handles its own redirect.
    if (!prev?.initialized && oldKey === null) {
      return
    }

    resetDomainStores()

    if (router.currentRoute.value.name === ROUTES.AUTH_CALLBACK) {
      return
    }

    if (oldKey !== null && newKey === null) {
      if (router.currentRoute.value.path !== '/') {
        await router.replace({ name: ROUTES.HOME })
      }
      return
    }

    const current = router.currentRoute.value
    await router.replace({
      path: current.path,
      query: current.query,
      hash: current.hash,
      force: true,
    })
  },
)
</script>

<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=IBM+Plex+Mono:wght@300;400;500;600&display=swap');
@import './ui.css';

:root {
  /* Dark theme. The light theme, below, is the default one. */
  --bg: #09090b;
  --bg-surface: #131316;
  --bg-elevated: #1c1c20;
  --bg-hover: #26262b;
  /* The stage behind a document page, and the dots drawn on it. */
  --bg-canvas: #0c0c0e;
  --canvas-dot: rgba(255, 255, 255, 0.07);

  --accent: #f97316;
  --accent-hover: #fb923c;
  --accent-muted: rgba(249, 115, 22, 0.16);
  /* The accent as a text colour: readable on the surfaces of the theme. */
  --accent-text: #fb923c;

  --text: #ececef;
  --text-secondary: #a1a1aa;
  --text-muted: #8b8b94;
  --text-faint: #52525b;

  --border: #26262b;
  --border-light: #3f3f46;

  --success: #4ade80;
  --success-muted: rgba(74, 222, 128, 0.14);
  --error: #f87171;
  --error-muted: rgba(248, 113, 113, 0.14);
  --warning: #fbbf24;
  --warning-muted: rgba(251, 191, 36, 0.14);
  --info: #60a5fa;
  --info-muted: rgba(96, 165, 250, 0.14);

  /* Ink on filled surfaces, the same in both themes: near-black on the
     orange primary button and on bright fills (amber banner, canvas badges),
     white on the status fills. */
  --on-accent: #ffffff;
  --on-primary: #1a0f05;
  --on-bright: #18181b;
  --banner-bg: #f59e0b;

  /* Overlay mark, the same in both themes: a hovered/selected or edited
     element and its boxes on the page, and the reading line. */
  --chunk-highlight: #f59e0b;
  --highlight-muted: rgba(245, 158, 11, 0.12);
  --highlight-ring: rgba(245, 158, 11, 0.2);
  --highlight-text: #fbbf24;

  /* Floating bars (block bar, view dock): dark glass in both themes. */
  --glass-bg: rgba(39, 39, 42, 0.86);
  --glass-text: #fafafa;
  --glass-muted: #a1a1aa;
  --glass-faint: #63636b;
  --glass-border: rgba(255, 255, 255, 0.11);
  --glass-sep: rgba(255, 255, 255, 0.14);
  --glass-hover: rgba(255, 255, 255, 0.13);
  --glass-on: #ffffff;
  --glass-on-text: #18181b;
  --glass-danger: #fca5a5;
  /* Review states on the glass: light tints that read on the dark bar. */
  --glass-success: #bbf7d0;
  --glass-warning: #fde68a;
  --glass-blur: blur(14px) saturate(1.6);
  --glass-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.09), 0 18px 44px -10px rgba(0, 0, 0, 0.75),
    0 3px 8px rgba(0, 0, 0, 0.4);

  /* Fixed palettes. Each one stands for a real object (a PDF page, a sheet
     of paper, a highlighter, a vendor logo) and keeps its colours in both
     themes on purpose: they are named here, never themed. */

  /* A PDF page and what is drawn on it. */
  --page-bg: #ffffff;
  /* A number pinned on the page: amber ring, brown digit. */
  --page-chip-ink: #92400e;
  /* A step of the reading line that goes back up the page. */
  --page-back: #ef4444;
  /* Confidence marks on the page: unsure, low, and the stripes of a fair band. */
  --page-unsure: #b45309;
  --page-low: #dc2626;
  --page-fair-ink: #52525b;
  --page-fair-paper: #e4e4e7;

  /* Paper: the sheets of the home page, warm white with grey edges. */
  --paper: #fffdf8;
  /* The border of a sheet and the lines between sheets on a stack's front. */
  --paper-edge: #d6cec0;
  --paper-front-line: #dcd4c6;
  /* The side of a stack, a shade darker than its front. */
  --paper-side: #efe9df;
  --paper-side-line: #cfc6b6;
  /* The ruled lines printed on a sheet. */
  --paper-rule: #e6dfd2;
  /* The printed sample page of the home page: text, figure, formula, table. */
  --print-text: #8a8a92;
  --print-figure-light: #cbd5e1;
  --print-figure-mid: #94a3b8;
  --print-figure-dark: #64748b;
  --print-formula: #3f3f46;
  --print-rule: #a1a1aa;

  /* Verified pages: a green that reads on paper and on the dark glass. */
  --verified: #4ade80;
  --verified-side: #22c55e;
  --verified-edge: #16a34a;
  --verified-sheet: #dcfce7;

  /* A highlighter on ink: the Ask marks. */
  --highlighter: #ffe14d;
  --highlighter-ink: #3d2c00;
  /* Ask, amber: a section read, and the rank of a candidate. */
  --ask-read: #f5a524;
  --ask-rank: #b97a0a;

  /* A vendor logo sits on a white tile in both themes, as its brand asks. */
  --logo-tile: #ffffff;
  --logo-tile-ink: #3f3f46;

  /* Behind a dialog. */
  --veil: rgba(0, 0, 0, 0.6);

  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.4);
  --shadow-md: 0 6px 18px -6px rgba(0, 0, 0, 0.6), 0 1px 2px rgba(0, 0, 0, 0.4);
  --shadow-lg: 0 18px 44px -12px rgba(0, 0, 0, 0.75), 0 3px 8px rgba(0, 0, 0, 0.4);
  --shadow-page: 0 0 0 1px rgba(255, 255, 255, 0.08), 0 28px 60px -20px rgba(0, 0, 0, 0.85);
  --shadow-primary:
    inset 0 1px 0 rgba(255, 255, 255, 0.38), 0 8px 18px -8px rgba(249, 115, 22, 0.7);
  --focus-ring: 0 0 0 3px rgba(249, 115, 22, 0.35);

  --radius-sm: 7px;
  --radius: 9px;
  --radius-lg: 13px;
  --radius-xl: 16px;
  --radius-pill: 999px;

  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --font-mono: 'IBM Plex Mono', ui-monospace, Menlo, monospace;

  --sidebar-width: 240px;
  --topbar-height: 52px;
  --transition: 150ms ease;
  --ease-out: cubic-bezier(0.2, 0, 0, 1);
}

html.light {
  --bg: #fafafa;
  --bg-surface: #ffffff;
  --bg-elevated: #f4f4f5;
  --bg-hover: #ececee;
  --bg-canvas: #f4f4f5;
  --canvas-dot: rgba(24, 24, 27, 0.09);

  --accent: #f97316;
  --accent-hover: #ea580c;
  --accent-muted: rgba(249, 115, 22, 0.11);
  --accent-text: #c2410c;

  --text: #18181b;
  --text-secondary: #52525b;
  --text-muted: #6b6b73;
  --text-faint: #a1a1aa;

  --border: #e4e4e7;
  --border-light: #d4d4d8;

  --success: #15803d;
  --success-muted: rgba(21, 128, 61, 0.11);
  --error: #b91c1c;
  --error-muted: rgba(185, 28, 28, 0.09);
  --warning: #a16207;
  --warning-muted: rgba(202, 138, 4, 0.13);
  --info: #1d4ed8;
  --info-muted: rgba(37, 99, 235, 0.1);

  --highlight-muted: rgba(245, 158, 11, 0.14);
  --highlight-ring: rgba(245, 158, 11, 0.2);
  --highlight-text: #92400e;

  --glass-bg: rgba(24, 24, 27, 0.88);
  --glass-border: rgba(255, 255, 255, 0.09);
  --glass-faint: #5f5f67;
  --glass-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 14px 34px -10px rgba(0, 0, 0, 0.42),
    0 3px 8px rgba(0, 0, 0, 0.18);

  --veil: rgba(24, 24, 27, 0.42);

  --shadow-sm: 0 1px 2px rgba(24, 24, 27, 0.06);
  --shadow-md: 0 6px 18px -6px rgba(24, 24, 27, 0.14), 0 1px 2px rgba(24, 24, 27, 0.05);
  --shadow-lg: 0 18px 40px -14px rgba(24, 24, 27, 0.24), 0 3px 8px rgba(24, 24, 27, 0.08);
  --shadow-page:
    0 0 0 1px rgba(24, 24, 27, 0.07), 0 2px 4px rgba(24, 24, 27, 0.04),
    0 28px 56px -20px rgba(24, 24, 27, 0.22);
  --shadow-primary:
    inset 0 1px 0 rgba(255, 255, 255, 0.38), 0 1px 2px rgba(154, 52, 18, 0.45),
    0 8px 18px -8px rgba(249, 115, 22, 0.75);
  --focus-ring: 0 0 0 3px rgba(249, 115, 22, 0.28);
}

* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: var(--font-sans);
  font-size: 14px;
  letter-spacing: -0.003em;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
  height: 100vh;
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}

.app-layout {
  display: flex;
  flex-direction: column;
  height: 100vh;
}

.disclaimer-banner {
  position: relative;
  flex-shrink: 0;
  padding: 7px 44px 7px 16px;
  background: var(--banner-bg);
  color: var(--on-bright);
  font-size: 13px;
  font-weight: 500;
  text-align: center;
}

.disclaimer-close {
  position: absolute;
  top: 50%;
  right: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--on-bright);
  cursor: pointer;
  transform: translateY(-50%);
  transition: background-color var(--transition);
}

/* Ink-tinted hover: the banner is a bright fill in both themes. */
.disclaimer-close:hover {
  background: color-mix(in srgb, var(--on-bright) 12%, transparent);
}

.disclaimer-close:focus-visible {
  outline: 2px solid var(--on-bright);
  outline-offset: 1px;
}

.topbar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  height: var(--topbar-height);
  padding: 0 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.topbar-icon {
  width: 17px;
  height: 17px;
}

.topbar-logo {
  display: flex;
  align-items: center;
  gap: 9px;
  height: 34px;
  padding: 0 8px 0 4px;
  border-radius: var(--radius);
  color: var(--text);
  text-decoration: none;
  transition: background-color var(--transition);
}

.topbar-logo:hover {
  background: var(--bg-hover);
}

.topbar-logo:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.topbar-logo-icon {
  width: 26px;
  height: 26px;
  border-radius: var(--radius-sm);
  object-fit: contain;
}

.topbar-logo-text {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: -0.012em;
}

/* Dev builds only: which route is on screen. */
.dev-route-indicator {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 24px;
  padding: 0 9px 0 3px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-pill);
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.02em;
}

/* Dark ink on the amber fill, like the disclaimer banner: `--warning` as a
   text colour is too faint on the light theme's white topbar. */
.dev-route-indicator-tag {
  padding: 1px 6px;
  border-radius: var(--radius-pill);
  background: var(--banner-bg);
  color: var(--on-bright);
  font-weight: 600;
  letter-spacing: 0.06em;
}

.topbar-spacer {
  flex: 1;
}

.topbar-locale-btn {
  font-family: var(--font-mono);
  font-weight: 600;
  letter-spacing: 0.04em;
}

.auth-boot-loading {
  display: grid;
  height: 100%;
  place-items: center;
}

::selection {
  background: var(--accent-muted);
  color: var(--text);
}

.app-body {
  position: relative;
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  background: var(--bg);
}

/* Route change: the leaving screen fades out, the next one fades in. Opacity
   only: a transform would become the containing block of the fixed
   overlays (dialogs, drawers) a page opens. The screen keeps filling the
   column while it fades. */
.page-enter-active,
.page-leave-active {
  transition: opacity 140ms var(--ease-out);
}

.page-enter-from,
.page-leave-to {
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .page-enter-active,
  .page-leave-active {
    transition: none;
  }
}

/* Shared by every spinner. Declared here, unscoped, because a scoped
   `@keyframes` gets a per-component name: the components only reference
   `spin` and must not redeclare it. */
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* Thin scrollbars that stay out of the way: a hairline-coloured thumb that
   darkens under the pointer. Firefox only reads the standard properties;
   they stay behind its own test because Chrome drops the ::-webkit-scrollbar
   styling below as soon as they are set. */
@supports (-moz-appearance: none) {
  * {
    scrollbar-width: thin;
    scrollbar-color: var(--border-light) transparent;
  }
}
::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}
::-webkit-scrollbar-track {
  background: transparent;
}
::-webkit-scrollbar-thumb {
  border: 2px solid transparent;
  border-radius: var(--radius-pill);
  background: var(--border-light) padding-box;
}
::-webkit-scrollbar-thumb:hover {
  background: var(--text-faint) padding-box;
}
::-webkit-scrollbar-corner {
  background: transparent;
}
</style>
