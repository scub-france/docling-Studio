<template>
  <div class="app-layout">
    <header class="topbar">
      <button
        class="burger-btn"
        data-e2e="burger-btn"
        @click="sidebarOpen = !sidebarOpen"
        :title="sidebarOpen ? t('nav.collapse') : t('nav.expand')"
      >
        <svg viewBox="0 0 20 20" fill="currentColor" class="burger-icon">
          <path
            fill-rule="evenodd"
            d="M3 5a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zM3 10a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zM3 15a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1z"
            clip-rule="evenodd"
          />
        </svg>
      </button>
      <div class="topbar-logo" data-e2e="topbar-logo">
        <img src="/logo.png" alt="Docling Studio" class="topbar-logo-icon" />
        <span class="topbar-logo-text">Docling Studio</span>
      </div>
      <div v-if="isDev" class="dev-route-indicator" data-e2e="dev-route-indicator">
        <span class="dev-route-indicator-tag">DEV</span>
        {{ getRouteLabel(route) }}
      </div>
      <div class="topbar-spacer" />
    </header>

    <div v-if="showDisclaimer" class="disclaimer-banner" role="alert">
      {{ t('disclaimer.banner').replace('{n}', String(flagStore.maxFileSizeMb || 50)) }}
      <button class="disclaimer-close" @click="dismissDisclaimer" aria-label="Close">
        &times;
      </button>
    </div>

    <div class="app-body">
      <AppSidebar :open="sidebarOpen" />
      <main class="main">
        <AppBreadcrumb :crumbs="breadcrumbStore.crumbs" />
        <RouterView />
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import { AppSidebar } from '@/shared/ui'
import AppBreadcrumb from '../shared/breadcrumb/AppBreadcrumb.vue'
import { useBreadcrumbStore } from '../shared/breadcrumb/store'
import { useSettingsStore } from '../features/settings/store'
import { useFeatureFlag } from '../features/feature-flags'
import { useFeatureFlagStore } from '../features/feature-flags/store'
import { useI18n } from '../shared/i18n'
import { getRouteLabel } from '../shared/routing/routeLabel'

useSettingsStore()
const flagStore = useFeatureFlagStore()
const breadcrumbStore = useBreadcrumbStore()
const { t } = useI18n()
const route = useRoute()
const isDev = import.meta.env.DEV

const sidebarOpen = ref(true)
const disclaimerEnabled = useFeatureFlag('disclaimer')
const disclaimerDismissed = ref(false)
const showDisclaimer = computed(() => disclaimerEnabled.value && !disclaimerDismissed.value)

function dismissDisclaimer() {
  disclaimerDismissed.value = true
}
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
  --glass-blur: blur(14px) saturate(1.6);
  --glass-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.09), 0 18px 44px -10px rgba(0, 0, 0, 0.75),
    0 3px 8px rgba(0, 0, 0, 0.4);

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
  background: var(--banner-bg);
  color: var(--on-bright);
  font-size: 13px;
  font-weight: 500;
  text-align: center;
  padding: 8px 40px 8px 16px;
  position: relative;
  flex-shrink: 0;
}

.disclaimer-close {
  position: absolute;
  right: 12px;
  top: 50%;
  transform: translateY(-50%);
  background: none;
  border: none;
  color: var(--on-bright);
  font-size: 18px;
  cursor: pointer;
  padding: 0 4px;
  line-height: 1;
  opacity: 0.7;
}

.disclaimer-close:hover {
  opacity: 1;
}

.topbar {
  height: var(--topbar-height);
  min-height: var(--topbar-height);
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
}
.dev-route-indicator {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  margin-right: 12px;
  padding: 4px 8px 4px 4px;
  border: 1px solid var(--warning);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font:
    10px 'IBM Plex Mono',
    monospace;
  letter-spacing: 0.04em;
}
/* Dark text on the amber fill, like the disclaimer banner: `--warning` as a
   text colour is too faint on the light theme's white topbar. */
.dev-route-indicator-tag {
  padding: 1px 5px;
  border-radius: 3px;
  background: var(--warning);
  color: var(--on-bright);
  font-weight: 500;
}

.burger-btn {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: none;
  border: 1px solid transparent;
  color: var(--text-secondary);
  cursor: pointer;
  border-radius: var(--radius-sm);
  transition: all var(--transition);
  padding: 0;
}

.burger-btn:hover {
  background: var(--bg-hover);
  color: var(--text);
  border-color: var(--border);
}

.burger-icon {
  width: 18px;
  height: 18px;
}

.topbar-logo {
  display: flex;
  align-items: center;
  gap: 8px;
}

.topbar-logo-icon {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  object-fit: contain;
}

.topbar-logo-text {
  font-weight: 600;
  font-size: 14px;
  color: var(--text);
}

.topbar-spacer {
  flex: 1;
}

.app-body {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.main {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--bg);
}

/* Shared by every spinner. Declared here, unscoped, because a scoped
   `@keyframes` gets a per-component name: the components only reference
   `spin` and must not redeclare it. */
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

/* Scrollbar styling */
::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}
::-webkit-scrollbar-track {
  background: transparent;
}
::-webkit-scrollbar-thumb {
  background: var(--border-light);
  border-radius: 3px;
}
::-webkit-scrollbar-thumb:hover {
  background: var(--text-muted);
}
</style>
