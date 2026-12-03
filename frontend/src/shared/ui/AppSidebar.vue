<template>
  <div
    v-if="showMobileBackdrop"
    class="sidebar-backdrop"
    :style="{ opacity: mobileBackdropOpacity }"
    data-e2e="sidebar-backdrop"
    @click="emit('update:open', false)"
  />
  <div
    v-if="isMobile && !open && !isDragging"
    class="sidebar-edge-zone"
    data-e2e="sidebar-edge-zone"
    @pointerdown="onEdgeZonePointerDown"
  >
    <span class="sidebar-edge-pill" aria-hidden="true" />
  </div>
  <aside
    class="sidebar"
    data-e2e="sidebar"
    :class="{
      open,
      'sidebar--dragging': isDragging,
      'sidebar--mobile': isMobile,
    }"
    :style="sidebarStyle"
  >
    <div class="sidebar-content" @pointerdown="onSurfacePointerDown">
      <nav class="sidebar-nav">
        <RouterLink
          v-for="item in items"
          :key="item.key"
          :to="item.to"
          class="nav-item"
          :class="{ active: isActive(item), 'nav-item--primary': item.primary }"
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
          <span class="status-label">OpenSearch</span>
        </div>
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
        <span class="version">v{{ version }}</span>
      </div>
    </div>

    <div
      class="sidebar-drag-handle"
      :class="{ 'sidebar-drag-handle--closed': !open && !isDragging }"
      role="separator"
      aria-orientation="vertical"
      :aria-label="t('nav.resize')"
      :aria-valuemin="0"
      :aria-valuemax="MAX_WIDTH"
      :aria-valuenow="open ? savedWidth : 0"
      :title="t('nav.resize')"
      tabindex="0"
      data-e2e="sidebar-drag-handle"
      @pointerdown="onHandlePointerDown"
      @dblclick="resetWidth"
      @keydown="onHandleKeydown"
    >
      <span class="sidebar-drag-grip" aria-hidden="true" />
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, h, onMounted, onBeforeUnmount, ref, watch, type Component } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'

import { useAuthStore } from '@/features/auth'
import {
  useDocsUiStrategy,
  useFeatureFlagStore,
  type DocsUiStrategy,
  type FeatureFlag,
} from '@/features/feature-flags'
import { useIngestionStore } from '../../features/ingestion/store'
import { useI18n } from '../i18n'
import { ROUTES } from '../routing/names'
import { STORAGE_KEYS } from '../storage/keys'
import { matchesActive } from './navActive'

const DEFAULT_WIDTH = 240
const MIN_WIDTH = 168
const MAX_WIDTH = 380
const SNAP_COLLAPSE_WIDTH = 110
const MOBILE_BREAKPOINT = 768

function clampWidth(value: number): number {
  return Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(value)))
}

function readSavedWidth(): number {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)
    if (!raw) return DEFAULT_WIDTH
    const parsed = Number(raw)
    return Number.isFinite(parsed) ? clampWidth(parsed) : DEFAULT_WIDTH
  } catch {
    return DEFAULT_WIDTH
  }
}

function writeSavedWidth(width: number): void {
  try {
    window.localStorage.setItem(STORAGE_KEYS.sidebarWidth, String(clampWidth(width)))
  } catch {
    // Ignore storage quota/access errors; session state still updates.
  }
}

const authStore = useAuthStore()
const featureStore = useFeatureFlagStore()
const uiStrategy = useDocsUiStrategy()
const ingestionStore = useIngestionStore()
const ingestionEnabled = computed(() => featureStore.isEnabled('ingestion'))
const version = computed(() => featureStore.appVersion)
const route = useRoute()
const { t } = useI18n()

const props = defineProps({
  open: { type: Boolean, default: false },
})

const emit = defineEmits<{
  'update:open': [value: boolean]
}>()

const viewportWidth = ref(typeof window !== 'undefined' ? window.innerWidth : 1280)
const savedWidth = ref<number>(readSavedWidth())
const isDragging = ref(false)
const dragPreviewWidth = ref<number | null>(null)
const mobileDragOffset = ref<number | null>(null)
let cleanupActiveGesture: (() => void) | null = null

const isMobile = computed(() => viewportWidth.value <= MOBILE_BREAKPOINT)

const mobileDrawerWidth = computed(() =>
  Math.min(savedWidth.value, Math.max(MIN_WIDTH, viewportWidth.value - 44)),
)

const desktopRenderedWidth = computed(() => {
  if (dragPreviewWidth.value !== null) return dragPreviewWidth.value
  return props.open ? savedWidth.value : 0
})

const sidebarStyle = computed(() => {
  if (isMobile.value) {
    const w = mobileDrawerWidth.value
    const transform =
      mobileDragOffset.value !== null
        ? `translateX(${mobileDragOffset.value}px)`
        : props.open
          ? 'translateX(0px)'
          : 'translateX(-100%)'
    return {
      width: `${w}px`,
      minWidth: `${w}px`,
      transform,
    }
  }
  const w = desktopRenderedWidth.value
  return {
    width: `${w}px`,
    minWidth: `${w}px`,
  }
})

const showMobileBackdrop = computed(() => {
  if (!isMobile.value) return false
  if (mobileDragOffset.value !== null) {
    return mobileDragOffset.value > -mobileDrawerWidth.value
  }
  return props.open
})

const mobileBackdropOpacity = computed(() => {
  const w = mobileDrawerWidth.value || 1
  if (mobileDragOffset.value !== null) {
    const progress = 1 + mobileDragOffset.value / w
    return String(Math.max(0, Math.min(1, progress)) * 0.55)
  }
  return props.open ? '0.55' : '0'
})

function updateViewportWidth(): void {
  if (typeof window !== 'undefined') {
    viewportWidth.value = window.innerWidth
  }
}

function stopActiveGesture(): void {
  if (cleanupActiveGesture) {
    cleanupActiveGesture()
    cleanupActiveGesture = null
  }
}

function onHandlePointerDown(event: PointerEvent): void {
  if (event.pointerType === 'mouse' && event.button !== 0) return
  event.preventDefault()
  event.stopPropagation()
  stopActiveGesture()

  const startX = event.clientX
  isDragging.value = true

  if (isMobile.value) {
    const startWidth = mobileDrawerWidth.value
    const startOpen = props.open
    mobileDragOffset.value = startOpen ? 0 : -startWidth
    let lastX = startX
    let lastTime = performance.now()
    let velocityX = 0

    const onMove = (ev: PointerEvent) => {
      const now = performance.now()
      const dt = Math.max(1, now - lastTime)
      velocityX = (ev.clientX - lastX) / dt
      lastX = ev.clientX
      lastTime = now

      const dx = ev.clientX - startX
      if (startOpen) {
        if (dx >= 0) {
          const maxMobile = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, viewportWidth.value - 44))
          savedWidth.value = Math.min(maxMobile, clampWidth(startWidth + dx))
          mobileDragOffset.value = 0
        } else {
          mobileDragOffset.value = Math.max(-startWidth, dx)
        }
      } else {
        mobileDragOffset.value = Math.min(0, Math.max(-startWidth, -startWidth + dx))
      }
    }

    const onEnd = () => {
      const w = mobileDrawerWidth.value
      const offset = mobileDragOffset.value ?? (startOpen ? 0 : -w)
      stopActiveGesture()
      mobileDragOffset.value = null
      isDragging.value = false

      if (startOpen) {
        writeSavedWidth(savedWidth.value)
        if (offset < -w * 0.28 || velocityX < -0.45) {
          emit('update:open', false)
        }
      } else if (offset > -w * 0.68 || velocityX > 0.45) {
        emit('update:open', true)
      }
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onEnd)
    window.addEventListener('pointercancel', onEnd)
    cleanupActiveGesture = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onEnd)
      window.removeEventListener('pointercancel', onEnd)
    }
    return
  }

  const startOpen = props.open
  const startWidth = startOpen ? savedWidth.value : 0
  dragPreviewWidth.value = startWidth

  const onMove = (ev: PointerEvent) => {
    const raw = startWidth + (ev.clientX - startX)
    if (raw < SNAP_COLLAPSE_WIDTH) {
      dragPreviewWidth.value = 0
    } else {
      dragPreviewWidth.value = clampWidth(raw)
    }
  }

  const onEnd = () => {
    const finalWidth = dragPreviewWidth.value
    stopActiveGesture()
    dragPreviewWidth.value = null
    isDragging.value = false

    if (finalWidth === null) return
    if (finalWidth === 0) {
      if (props.open) emit('update:open', false)
    } else {
      savedWidth.value = finalWidth
      writeSavedWidth(finalWidth)
      if (!props.open) emit('update:open', true)
    }
  }

  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onEnd)
  window.addEventListener('pointercancel', onEnd)
  cleanupActiveGesture = () => {
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onEnd)
    window.removeEventListener('pointercancel', onEnd)
  }
}

function onEdgeZonePointerDown(event: PointerEvent): void {
  if (!isMobile.value || props.open) return
  if (event.pointerType === 'mouse' && event.button !== 0) return
  stopActiveGesture()

  const startX = event.clientX
  const startY = event.clientY
  const w = mobileDrawerWidth.value
  let lockedHorizontal = false
  let lastX = startX
  let lastTime = performance.now()
  let velocityX = 0

  const onMove = (ev: PointerEvent) => {
    const dx = ev.clientX - startX
    const dy = ev.clientY - startY

    if (!lockedHorizontal) {
      if (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx)) {
        stopActiveGesture()
        return
      }
      if (dx > 8 && Math.abs(dx) > Math.abs(dy)) {
        lockedHorizontal = true
        isDragging.value = true
      } else {
        return
      }
    }

    const now = performance.now()
    velocityX = (ev.clientX - lastX) / Math.max(1, now - lastTime)
    lastX = ev.clientX
    lastTime = now
    mobileDragOffset.value = Math.min(0, Math.max(-w, -w + dx))
  }

  const onEnd = () => {
    const offset = mobileDragOffset.value
    const wasDragging = lockedHorizontal
    stopActiveGesture()
    mobileDragOffset.value = null
    isDragging.value = false

    if (wasDragging && offset !== null && (offset > -w * 0.68 || velocityX > 0.4)) {
      emit('update:open', true)
    }
  }

  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onEnd)
  window.addEventListener('pointercancel', onEnd)
  cleanupActiveGesture = () => {
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onEnd)
    window.removeEventListener('pointercancel', onEnd)
  }
}

function onSurfacePointerDown(event: PointerEvent): void {
  if (!isMobile.value || !props.open) return
  if (event.pointerType === 'mouse' && event.button !== 0) return
  stopActiveGesture()

  const startX = event.clientX
  const startY = event.clientY
  const w = mobileDrawerWidth.value
  let lockedHorizontal = false
  let lastX = startX
  let lastTime = performance.now()
  let velocityX = 0

  const onMove = (ev: PointerEvent) => {
    const dx = ev.clientX - startX
    const dy = ev.clientY - startY

    if (!lockedHorizontal) {
      if (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx)) {
        stopActiveGesture()
        return
      }
      if (dx < -10 && Math.abs(dx) > Math.abs(dy) * 1.2) {
        lockedHorizontal = true
        isDragging.value = true
      } else {
        return
      }
    }

    const now = performance.now()
    velocityX = (ev.clientX - lastX) / Math.max(1, now - lastTime)
    lastX = ev.clientX
    lastTime = now
    mobileDragOffset.value = Math.min(0, Math.max(-w, dx))
  }

  const onEnd = () => {
    const offset = mobileDragOffset.value
    const wasDragging = lockedHorizontal
    stopActiveGesture()
    mobileDragOffset.value = null
    isDragging.value = false

    if (wasDragging && offset !== null && (offset < -w * 0.28 || velocityX < -0.4)) {
      emit('update:open', false)
    }
  }

  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onEnd)
  window.addEventListener('pointercancel', onEnd)
  cleanupActiveGesture = () => {
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onEnd)
    window.removeEventListener('pointercancel', onEnd)
  }
}

function resetWidth(): void {
  savedWidth.value = DEFAULT_WIDTH
  writeSavedWidth(DEFAULT_WIDTH)
  if (!props.open) emit('update:open', true)
}

function onHandleKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    emit('update:open', !props.open)
    return
  }
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    if (!props.open) return
    if (savedWidth.value <= MIN_WIDTH) {
      emit('update:open', false)
    } else {
      savedWidth.value = clampWidth(savedWidth.value - 16)
      writeSavedWidth(savedWidth.value)
    }
  } else if (event.key === 'ArrowRight') {
    event.preventDefault()
    if (!props.open) {
      emit('update:open', true)
    } else {
      savedWidth.value = clampWidth(savedWidth.value + 16)
      writeSavedWidth(savedWidth.value)
    }
  }
}

watch(
  () => route.fullPath,
  () => {
    if (isMobile.value && props.open) {
      emit('update:open', false)
    }
  },
)

// Inline SVG icon components — keeping them here avoids dragging in an
// icon lib and keeps the visual weight close to the previous sidebar.
const HomeIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      d: 'M10.707 2.293a1 1 0 00-1.414 0l-7 7a1 1 0 001.414 1.414L4 10.414V17a1 1 0 001 1h2a1 1 0 001-1v-2a1 1 0 011-1h2a1 1 0 011 1v2a1 1 0 001 1h2a1 1 0 001-1v-6.586l.293.293a1 1 0 001.414-1.414l-7-7z',
    }),
  ])

const DocsIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      'fill-rule': 'evenodd',
      'clip-rule': 'evenodd',
      d: 'M4 4a2 2 0 012-2h4.586A2 2 0 0112 2.586L15.414 6A2 2 0 0116 7.414V16a2 2 0 01-2 2H6a2 2 0 01-2-2V4z',
    }),
  ])

const RunsIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      'fill-rule': 'evenodd',
      'clip-rule': 'evenodd',
      d: 'M10 18a8 8 0 100-16 8 8 0 000 16zm1-12a1 1 0 10-2 0v4a1 1 0 00.293.707l2.828 2.829a1 1 0 101.415-1.415L11 9.586V6z',
    }),
  ])

const SettingsIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      'fill-rule': 'evenodd',
      'clip-rule': 'evenodd',
      d: 'M11.49 3.17c-.38-1.56-2.6-1.56-2.98 0a1.532 1.532 0 01-2.286.948c-1.372-.836-2.942.734-2.106 2.106.54.886.061 2.042-.947 2.287-1.561.379-1.561 2.6 0 2.978a1.532 1.532 0 01.947 2.287c-.836 1.372.734 2.942 2.106 2.106a1.532 1.532 0 012.287.947c.379 1.561 2.6 1.561 2.978 0a1.533 1.533 0 012.287-.947c1.372.836 2.942-.734 2.106-2.106a1.533 1.533 0 01.947-2.287c1.561-.379 1.561-2.6 0-2.978a1.532 1.532 0 01-.947-2.287c.836-1.372-.734-2.942-2.106-2.106a1.532 1.532 0 01-2.287-.947zM10 13a3 3 0 100-6 3 3 0 000 6z',
    }),
  ])

const AnalysesIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      'fill-rule': 'evenodd',
      'clip-rule': 'evenodd',
      d: 'M3 4a2 2 0 012-2h10a2 2 0 012 2v12a2 2 0 01-2 2H5a2 2 0 01-2-2V4zm3 1a1 1 0 000 2h8a1 1 0 100-2H6zm0 4a1 1 0 100 2h8a1 1 0 100-2H6zm0 4a1 1 0 100 2h5a1 1 0 100-2H6z',
    }),
  ])

const DriveIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      d: 'M2 6a2 2 0 012-2h4.2l1.6 1.6H16a2 2 0 012 2V14a2 2 0 01-2 2H4a2 2 0 01-2-2V6z',
    }),
  ])

const FeatureFlagsIcon: Component = () =>
  h('svg', { viewBox: '0 0 20 20', fill: 'currentColor' }, [
    h('path', {
      d: 'M5 4a1 1 0 00-2 0v7.268a2 2 0 000 3.464V16a1 1 0 102 0v-1.268a2 2 0 000-3.464V4zM11 4a1 1 0 10-2 0v1.268a2 2 0 000 3.464V16a1 1 0 102 0V8.732a2 2 0 000-3.464V4zM16 3a1 1 0 011 1v7.268a2 2 0 010 3.464V16a1 1 0 11-2 0v-1.268a2 2 0 010-3.464V4a1 1 0 011-1z',
    }),
  ])

type NavItem = {
  key: string
  to: RouteLocationRaw
  labelKey: string
  icon: Component
  primary?: boolean
  adminOnly?: boolean
  requiresFlag?: FeatureFlag
  visibleWhen?: (strategy: DocsUiStrategy) => boolean
  matchPrefixes: readonly string[]
}

const allItems: NavItem[] = [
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
    primary: true,
    matchPrefixes: ['/docs'],
  },
  {
    key: 'analyses',
    to: { name: ROUTES.ANALYSIS_LIBRARY },
    labelKey: 'nav.analyses',
    icon: AnalysesIcon,
    visibleWhen: (strategy) => strategy.showSidebarAnalysesTab,
    matchPrefixes: ['/analyses'],
  },
  {
    key: 'google-drive',
    to: { name: ROUTES.GOOGLE_DRIVE },
    labelKey: 'nav.drive',
    icon: DriveIcon,
    requiresFlag: 'googleDrive',
    matchPrefixes: ['/drive'],
  },
  {
    key: 'runs',
    to: { name: ROUTES.RUNS },
    labelKey: 'nav.runs',
    icon: RunsIcon,
    matchPrefixes: ['/runs'],
  },
  {
    key: 'settings',
    to: { name: ROUTES.SETTINGS },
    labelKey: 'nav.settings',
    icon: SettingsIcon,
    matchPrefixes: ['/settings'],
  },
  {
    key: 'feature-flags',
    to: { name: ROUTES.FEATURE_FLAGS },
    labelKey: 'nav.featureFlags',
    icon: FeatureFlagsIcon,
    adminOnly: true,
    matchPrefixes: ['/feature-flags'],
  },
]

const items = computed(() =>
  allItems.filter(
    (item) =>
      (!item.adminOnly || authStore.isAdmin) &&
      (!item.requiresFlag || featureStore.isEnabled(item.requiresFlag)) &&
      (!item.visibleWhen || item.visibleWhen(uiStrategy.value)),
  ),
)

function isActive(item: NavItem): boolean {
  return matchesActive(route.path, item.matchPrefixes)
}

onMounted(() => {
  updateViewportWidth()
  window.addEventListener('resize', updateViewportWidth)
  if (ingestionEnabled.value) {
    ingestionStore.checkAvailability()
    ingestionStore.startPolling(30_000)
  }
})

onBeforeUnmount(() => {
  stopActiveGesture()
  window.removeEventListener('resize', updateViewportWidth)
  ingestionStore.stopPolling()
})
</script>

<style scoped>
.sidebar-backdrop {
  position: absolute;
  inset: 0;
  background: #000000;
  z-index: 38;
  transition: opacity 200ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sidebar-edge-zone {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 20px;
  z-index: 36;
  display: flex;
  align-items: center;
  touch-action: pan-y;
}

.sidebar-edge-pill {
  width: 4px;
  height: 40px;
  margin-left: 2px;
  border-radius: 999px;
  background: var(--border-light);
  opacity: 0.7;
}

.sidebar {
  position: relative;
  background: var(--bg-surface);
  border-right: 1px solid transparent;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: visible;
  width: 0;
  min-width: 0;
  flex-shrink: 0;
  transition:
    width 220ms cubic-bezier(0.22, 1, 0.36, 1),
    min-width 220ms cubic-bezier(0.22, 1, 0.36, 1),
    transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sidebar.open {
  border-right-color: var(--border);
}

.sidebar.sidebar--mobile {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: 40;
  border-right-color: var(--border);
  box-shadow: var(--shadow-lg);
}

.sidebar.sidebar--dragging {
  transition: none;
  user-select: none;
}

.sidebar-content {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.sidebar-drag-handle {
  position: absolute;
  top: 0;
  right: -6px;
  bottom: 0;
  width: 12px;
  z-index: 35;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: col-resize;
  touch-action: none;
}

.sidebar-drag-handle--closed {
  right: -10px;
  width: 10px;
  cursor: e-resize;
}

.sidebar.sidebar--mobile .sidebar-drag-handle--closed {
  display: none;
}

.sidebar-drag-grip {
  width: 4px;
  height: 36px;
  border-radius: 999px;
  background: var(--border-light);
  opacity: 0;
  transition:
    opacity var(--transition),
    background var(--transition),
    height var(--transition);
}

.sidebar-drag-handle:hover .sidebar-drag-grip,
.sidebar-drag-handle:focus-visible .sidebar-drag-grip,
.sidebar.sidebar--dragging .sidebar-drag-grip {
  opacity: 1;
  background: var(--accent);
}

.sidebar.sidebar--mobile .sidebar-drag-grip {
  opacity: 0.75;
}

.sidebar-drag-handle:focus-visible {
  outline: none;
}

.sidebar-nav {
  flex: 1;
  padding: 12px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  overflow-x: hidden;
  overflow-y: auto;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  text-decoration: none;
  font-size: 14px;
  font-weight: 500;
  transition: all var(--transition);
  white-space: nowrap;
  overflow: hidden;
}

.nav-item:hover {
  background: var(--bg-hover);
  color: var(--text);
}

.nav-item.active {
  background: var(--accent-muted);
  color: var(--accent);
}

.nav-item--primary .nav-label {
  font-weight: 600;
}

.nav-item--primary:not(.active) {
  color: var(--text);
}

.nav-icon {
  width: 18px;
  height: 18px;
  min-width: 18px;
  flex-shrink: 0;
}

.sidebar-footer {
  padding: 16px;
  border-top: 1px solid var(--border);
  white-space: nowrap;
  overflow: hidden;
}

.github-badge {
  display: block;
  margin-bottom: 8px;
  opacity: 0.7;
  transition: opacity var(--transition);
}

.github-badge:hover {
  opacity: 1;
}

.version {
  font-size: 12px;
  color: var(--text-muted);
  font-family: 'IBM Plex Mono', monospace;
}

.opensearch-status {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
  cursor: default;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.status-dot.connected {
  background: var(--success);
  box-shadow: 0 0 4px var(--success);
}

.status-dot.disconnected {
  background: var(--error);
  box-shadow: 0 0 4px var(--error);
}

.status-label {
  font-size: 11px;
  color: var(--text-muted);
  font-family: 'IBM Plex Mono', monospace;
}
</style>
