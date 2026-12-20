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
      'sidebar--expanded': showExpandedContent,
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
    </div>

    <div
      class="sidebar-drag-handle"
      :class="{ 'sidebar-drag-handle--closed': !open && !isDragging }"
      role="separator"
      aria-orientation="vertical"
      :aria-label="t('nav.resize')"
      :aria-valuemin="isMobile ? 0 : RAIL_WIDTH"
      :aria-valuemax="MAX_WIDTH"
      :aria-valuenow="open ? savedWidth : isMobile ? 0 : RAIL_WIDTH"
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
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'

import { useFeatureFlagStore } from '../../features/feature-flags/store'
import { useIngestionStore } from '../../features/ingestion/store'
import { useI18n } from '../i18n'
import { ROUTES } from '../routing/names'
import { STORAGE_KEYS } from '../storage/keys'
import { matchesActive } from './navActive'

const DEFAULT_WIDTH = 240
const RAIL_WIDTH = 56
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

const featureStore = useFeatureFlagStore()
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
  return props.open ? savedWidth.value : RAIL_WIDTH
})

const showExpandedContent = computed(
  () =>
    props.open ||
    isMobile.value ||
    (dragPreviewWidth.value !== null && dragPreviewWidth.value >= SNAP_COLLAPSE_WIDTH),
)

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

function bindPointerGesture(onMove: (ev: PointerEvent) => void, onEnd: () => void): void {
  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onEnd)
  window.addEventListener('pointercancel', onEnd)
  cleanupActiveGesture = () => {
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onEnd)
    window.removeEventListener('pointercancel', onEnd)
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

    bindPointerGesture(onMove, onEnd)
    return
  }

  const startOpen = props.open
  const startWidth = startOpen ? savedWidth.value : RAIL_WIDTH
  dragPreviewWidth.value = startWidth

  const onMove = (ev: PointerEvent) => {
    const raw = startWidth + (ev.clientX - startX)
    dragPreviewWidth.value = raw < SNAP_COLLAPSE_WIDTH ? RAIL_WIDTH : clampWidth(raw)
  }

  const onEnd = () => {
    const finalWidth = dragPreviewWidth.value
    stopActiveGesture()
    dragPreviewWidth.value = null
    isDragging.value = false

    if (finalWidth === null) return
    if (finalWidth <= RAIL_WIDTH) {
      if (props.open) emit('update:open', false)
    } else {
      savedWidth.value = finalWidth
      writeSavedWidth(finalWidth)
      if (!props.open) emit('update:open', true)
    }
  }

  bindPointerGesture(onMove, onEnd)
}

function startMobileSwipe(event: PointerEvent, direction: 'open' | 'close'): void {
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
      const crossedThreshold =
        direction === 'open'
          ? dx > 8 && Math.abs(dx) > Math.abs(dy)
          : dx < -10 && Math.abs(dx) > Math.abs(dy) * 1.2
      if (!crossedThreshold) return
      lockedHorizontal = true
      isDragging.value = true
    }

    const now = performance.now()
    velocityX = (ev.clientX - lastX) / Math.max(1, now - lastTime)
    lastX = ev.clientX
    lastTime = now
    mobileDragOffset.value =
      direction === 'open' ? Math.min(0, Math.max(-w, -w + dx)) : Math.min(0, Math.max(-w, dx))
  }

  const onEnd = () => {
    const offset = mobileDragOffset.value
    const wasDragging = lockedHorizontal
    stopActiveGesture()
    mobileDragOffset.value = null
    isDragging.value = false

    if (!wasDragging || offset === null) return
    if (direction === 'open' && (offset > -w * 0.68 || velocityX > 0.4)) {
      emit('update:open', true)
    } else if (direction === 'close' && (offset < -w * 0.28 || velocityX < -0.4)) {
      emit('update:open', false)
    }
  }

  bindPointerGesture(onMove, onEnd)
}

function onEdgeZonePointerDown(event: PointerEvent): void {
  if (!isMobile.value || props.open) return
  startMobileSwipe(event, 'open')
}

function onSurfacePointerDown(event: PointerEvent): void {
  if (!isMobile.value || !props.open) return
  startMobileSwipe(event, 'close')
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

/** A 24px stroke icon drawn from `paths`, in the current text colour. */
function strokeIcon(...paths: string[]): Component {
  return () =>
    h(
      'svg',
      { class: 'ui-icon ui-icon--thin', viewBox: '0 0 24 24', 'aria-hidden': 'true' },
      paths.map((d) => h('path', { d })),
    )
}

// Inline stroke icons, so the sidebar needs no icon library.
const DocsIcon = strokeIcon(
  'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z',
  'M14 3v5h5',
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

// Two doors (#460): the documents, each with its analyses, and the settings.
// An analysis is opened from its document, so it lights Documents too.
const items: NavItem[] = [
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

// Until the first navigation has resolved the route is still "/": no entry
// is marked active before the page that opens is known.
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
/* Open: icons and labels. Folded on desktop: a 56px rail of icons, each named by its title. */
.sidebar-backdrop {
  position: absolute;
  inset: 0;
  z-index: 38;
  background: #000000;
  transition: opacity 200ms var(--ease-out);
}

.sidebar-edge-zone {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: 36;
  display: flex;
  align-items: center;
  width: 20px;
  touch-action: pan-y;
}

.sidebar-edge-pill {
  width: 4px;
  height: 40px;
  margin-left: 2px;
  border-radius: var(--radius-pill);
  background: var(--border-light);
  opacity: 0.7;
}

.sidebar {
  --rail-width: 56px;

  position: relative;
  display: flex;
  flex: none;
  flex-direction: column;
  width: var(--rail-width);
  height: 100%;
  overflow: visible;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
  transition:
    width 200ms var(--ease-out),
    min-width 200ms var(--ease-out),
    transform 200ms var(--ease-out);
}

.sidebar.open {
  width: var(--sidebar-width);
}

.sidebar.sidebar--mobile {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: 40;
}

.sidebar.sidebar--mobile.open,
.sidebar.sidebar--mobile.sidebar--dragging {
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
  z-index: 35;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 12px;
  cursor: col-resize;
  touch-action: none;
}

.sidebar-drag-handle--closed {
  cursor: e-resize;
}

.sidebar.sidebar--mobile .sidebar-drag-handle--closed {
  display: none;
}

.sidebar-drag-grip {
  width: 4px;
  height: 36px;
  border-radius: var(--radius-pill);
  background: var(--border-light);
  opacity: 0;
  transition:
    opacity var(--transition),
    background-color var(--transition);
}

.sidebar-drag-handle:hover .sidebar-drag-grip,
.sidebar-drag-handle:focus-visible .sidebar-drag-grip,
.sidebar.sidebar--dragging .sidebar-drag-grip {
  background: var(--accent);
  opacity: 1;
}

.sidebar.sidebar--mobile .sidebar-drag-grip {
  opacity: 0.75;
}

.sidebar-drag-handle:focus-visible {
  outline: none;
}

.sidebar-nav {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  padding: 12px 10px;
  overflow-x: hidden;
  overflow-y: auto;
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
  font-size: 14px;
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

/* Labels fade rather than vanish, so they stay in the accessible name. */
.nav-label {
  transition: opacity 160ms var(--ease-out);
}

.sidebar:not(.sidebar--expanded) .nav-label {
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

/* Folded on desktop, the footer keeps only the status dot, centred under the icons. */
.sidebar:not(.sidebar--expanded) .sidebar-footer {
  padding-inline: 0;
  align-items: center;
}

.sidebar:not(.sidebar--expanded) .status-label {
  display: none;
}

.sidebar:not(.sidebar--expanded) .footer-row {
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
  .sidebar-backdrop,
  .sidebar-drag-grip,
  .nav-item,
  .nav-label,
  .footer-row {
    transition: none;
  }
}
</style>
