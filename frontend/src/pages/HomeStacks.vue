<template>
  <div class="stacks" data-e2e="home-stacks">
    <div
      ref="stageRef"
      class="stage"
      :class="{ 'stage--searching': query.trim(), 'stage--moving': moving }"
      @wheel.prevent="onWheel"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
      @click.capture="onClickCapture"
    >
      <div
        class="plane"
        :style="{
          width: `${table.width}px`,
          height: `${table.height}px`,
          marginLeft: `${-table.width / 2}px`,
          marginTop: `${-table.height / 2}px`,
          transform: planeTransform,
        }"
        role="group"
        :aria-label="t('home.stacks.tableLabel')"
      >
        <div
          v-for="plate in table.plates"
          :key="plate.key"
          class="plate"
          :style="{
            left: `${plate.x}px`,
            top: `${plate.y}px`,
            width: `${plate.w}px`,
            height: `${plate.h}px`,
          }"
        >
          <span class="plate-month">{{ formatMonth(plate.month) }}</span>
          <span class="plate-count">{{ countLabel(plate.stacks.length) }}</span>
        </div>

        <button
          v-for="stack in table.stacks"
          :key="stack.doc.id"
          type="button"
          class="stack"
          :class="{
            'stack--selected': stack.doc.id === selectedId,
            'stack--dim': !matchesQuery(stack.doc, query),
            'stack--hit': query.trim() && matchesQuery(stack.doc, query),
          }"
          :style="{
            left: `${stack.x}px`,
            top: `${stack.y}px`,
            '--h': `${stack.height}px`,
            '--v': `${stack.verifiedHeight}px`,
          }"
          :aria-label="
            t('home.stacks.stackLabel', {
              name: stack.doc.filename,
              pages: stack.doc.pageCount ?? '?',
            })
          "
          :aria-pressed="stack.doc.id === selectedId"
          data-e2e="home-stack"
          :data-doc-id="stack.doc.id"
          @click="select(stack.doc.id)"
        >
          <span class="face face-shadow" aria-hidden="true" />
          <span class="face face-front" aria-hidden="true" />
          <span class="face face-side" aria-hidden="true" />
          <span class="face face-top" aria-hidden="true">
            <img
              class="face-thumb"
              :src="getPreviewUrl(stack.doc.id, 1, THUMB_DPI)"
              alt=""
              loading="lazy"
              decoding="async"
            />
          </span>
        </button>

        <!-- The selected document, exploded into its sheets. -->
        <div
          v-if="selected"
          class="exploded"
          :style="{ left: `${selected.x}px`, top: `${selected.y}px` }"
        >
          <span
            v-for="(footprint, k) in footprints"
            :key="`f${k}`"
            class="footprint"
            :class="{ 'footprint--active': k === 0 }"
            :style="{ '--o': `${7 + k * 8}px` }"
            aria-hidden="true"
          />
          <span
            v-for="i in sheets.count - 1"
            :key="`s${i}`"
            class="sheet"
            :class="{ 'sheet--verified': sheets.count - i < sheets.verified }"
            :style="{ transform: `translateZ(${(i - 1) * sheets.gap}px)` }"
            aria-hidden="true"
          />
          <span
            class="sheet sheet--top"
            :style="{ transform: `translateZ(${topZ}px)` }"
            aria-hidden="true"
          >
            <img
              class="sheet-preview"
              :src="getPreviewUrl(selected.doc.id)"
              alt=""
              loading="lazy"
            />
          </span>
          <span class="sign" :style="{ transform: signTransform }">
            <span class="sign-pill">
              <span class="sign-dot" aria-hidden="true" />
              <span class="sign-name">{{ selected.doc.filename }}</span>
              <span class="sign-pages">{{ pagesLabel(selected.doc.pageCount) }}</span>
              <RouterLink
                :to="getOpenTarget(selected.doc.id, selectedEntry)"
                class="sign-open"
                data-e2e="home-view"
              >
                {{ t('home.stacks.view') }}
                <svg class="sign-open-icon" viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M5 12h14M13 6l6 6-6 6" />
                </svg>
              </RouterLink>
            </span>
          </span>
        </div>
      </div>

      <div class="overlay overlay--head">
        <div class="ui-eyebrow">{{ t('home.stacks.eyebrow') }}</div>
        <h1 class="headline">{{ countLabel(documents.length) }}<br />{{ pagesTotalLabel }}</h1>
        <div class="head-actions">
          <ImportButton
            :label="t('home.import')"
            primary
            icon
            button-class="head-btn"
            hook="home-import"
            @imported="onImported"
          />
          <label class="search">
            <svg class="btn-icon" viewBox="0 0 24 24" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path d="M20 20l-3.5-3.5" />
            </svg>
            <input
              v-model="query"
              type="search"
              class="search-input"
              :placeholder="t('home.stacks.search')"
              :aria-label="t('home.stacks.search')"
              data-e2e="home-search"
            />
          </label>
        </div>
        <div v-if="query.trim()" class="matches ui-mono" data-e2e="home-matches" aria-live="polite">
          {{ t('home.stacks.matches', { count: matchCount, total: documents.length }) }}
        </div>
      </div>

      <ul class="overlay overlay--legend">
        <li class="legend">
          <span class="legend-swatch legend-swatch--paper" />{{
            t('home.stacks.legendHeight', { cap: PAGE_CAP })
          }}
        </li>
        <li class="legend">
          <span class="legend-swatch legend-swatch--verified" />{{
            t('home.stacks.legendVerified')
          }}
        </li>
        <li class="legend">
          <span class="legend-swatch legend-swatch--active" />{{ t('home.stacks.legendSelected') }}
        </li>
      </ul>

      <div class="overlay overlay--zoom" role="group" :aria-label="t('home.stacks.zoom')">
        <button
          type="button"
          class="zoom-btn zoom-btn--step"
          :aria-label="t('home.stacks.zoomOut')"
          :title="t('home.stacks.zoomOut')"
          data-e2e="home-zoom-out"
          @click="zoomBy(1 / ZOOM_STEP)"
        >
          −
        </button>
        <button
          type="button"
          class="zoom-btn zoom-btn--step"
          :aria-label="t('home.stacks.zoomIn')"
          :title="t('home.stacks.zoomIn')"
          data-e2e="home-zoom-in"
          @click="zoomBy(ZOOM_STEP)"
        >
          +
        </button>
        <span class="zoom-sep" aria-hidden="true" />
        <button
          v-for="level in ZOOM_LEVELS"
          :key="level"
          type="button"
          class="zoom-btn"
          :class="{ 'zoom-btn--on': zoom === level }"
          :aria-pressed="zoom === level"
          :data-e2e="`home-zoom-${level}`"
          @click="zoom = level"
        >
          {{ t(`home.stacks.zoom.${level}`) }}
        </button>
      </div>
    </div>

    <!-- Narrow screens: no table, the documents in a list. -->
    <ul class="list">
      <li v-for="doc in sortedDocuments" :key="doc.id">
        <RouterLink :to="getOpenTarget(doc.id, overview.get(doc.id))" class="list-item">
          <span class="list-name">{{ doc.filename }}</span>
          <span class="ui-mono list-pages">{{ pagesLabel(doc.pageCount) }}</span>
        </RouterLink>
      </li>
    </ul>

    <footer v-if="selected" class="dock" data-e2e="home-dock">
      <div class="dock-doc">
        <div class="dock-meta ui-mono">
          {{ formatMonth(new Date(selected.doc.createdAt)) }} ·
          {{ pagesLabel(selected.doc.pageCount) }}
        </div>
        <div class="dock-name" :title="selected.doc.filename">{{ selected.doc.filename }}</div>
      </div>
      <div class="dock-facts">
        <AnalysisStatusChip
          v-if="selectedEntry?.latestAnalysis"
          :analysis="selectedEntry.latestAnalysis"
          hook="home-dock-status"
        />
        <span v-if="selectedEntry?.analysisCount" class="dock-fact ui-mono">
          {{ t('library.analysisCount', { n: selectedEntry.analysisCount }) }}
        </span>
        <span v-if="selectedVerified" class="dock-fact dock-fact--verified ui-mono">
          {{
            t('home.stacks.verified', {
              verified: selectedVerified.verified,
              total: selectedVerified.total,
            })
          }}
        </span>
      </div>
      <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }" class="dock-library">
        {{ t('home.allDocuments') }}
      </RouterLink>
      <RouterLink
        :to="getOpenTarget(selected.doc.id, selectedEntry)"
        class="ui-btn ui-btn--primary dock-open"
        data-e2e="home-open"
      >
        {{ t('home.stacks.open') }}
      </RouterLink>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { getPreviewUrl } from '../features/document/api'
import ImportButton from '../features/document/ui/ImportButton.vue'
import { AnalysisStatusChip, getOpenTarget, getVerifiedProgress } from '../features/library'
import { appLocale } from '../shared/appConfig'
import { useI18n } from '../shared/i18n'
import { ROUTES } from '../shared/routing/names'
import type { Document, DocumentAnalysisOverview } from '../shared/types'
import {
  cameraFor,
  explodedSheets,
  layoutTable,
  matchesQuery,
  PAGE_CAP,
  TILT_X,
  TURN_Z,
  type ZoomLevel,
} from './HomeStacks.logic'

const props = defineProps<{
  documents: readonly Document[]
  overview: ReadonlyMap<string, DocumentAnalysisOverview>
}>()

/** The page on top of every stack: small, there can be hundreds. */
const THUMB_DPI = 72

const ZOOM_LEVELS: readonly ZoomLevel[] = ['library', 'month', 'document']

const { t } = useI18n()

const table = computed(() => layoutTable(props.documents, props.overview))
const sortedDocuments = computed(() => table.value.stacks.map((stack) => stack.doc))

// ---------------------------------------------------------------------------
// Selection, search, zoom
// ---------------------------------------------------------------------------
const selectedId = ref<string | null>(null)
const query = ref('')
const zoom = ref<ZoomLevel>('library')

watch(
  table,
  (next) => {
    if (!next.stacks.some((stack) => stack.doc.id === selectedId.value))
      selectedId.value = next.stacks[0]?.doc.id ?? null
  },
  { immediate: true },
)

function select(id: string): void {
  selectedId.value = id
}

/** What was just imported stands on the table: the first of it is selected. */
function onImported(imported: Document[]): void {
  if (imported[0]) selectedId.value = imported[0].id
}

const selected = computed(() => table.value.stacks.find((s) => s.doc.id === selectedId.value))
const selectedEntry = computed(() =>
  selected.value ? props.overview.get(selected.value.doc.id) : undefined,
)
const selectedVerified = computed(() =>
  selected.value ? getVerifiedProgress(selected.value.doc.pageCount, selectedEntry.value) : null,
)
const matchCount = computed(
  () => props.documents.filter((doc) => matchesQuery(doc, query.value)).length,
)

// ---------------------------------------------------------------------------
// The camera: the stage is measured, the table fitted into it
// ---------------------------------------------------------------------------
const stageRef = ref<HTMLElement | null>(null)
const stage = ref({ width: 1100, height: 640 })
let observer: ResizeObserver | null = null

onMounted(() => {
  if (!stageRef.value || typeof ResizeObserver === 'undefined') return
  observer = new ResizeObserver(([entry]) => {
    const { width, height } = entry.contentRect
    if (width > 0 && height > 0) stage.value = { width, height }
  })
  observer.observe(stageRef.value)
})
onBeforeUnmount(() => observer?.disconnect())

const camera = computed(() => cameraFor(table.value, zoom.value, selectedId.value, stage.value))

// ---------------------------------------------------------------------------
// Free zoom and pan, on top of the camera: the wheel (or a pinch on a
// trackpad) zooms where the pointer is, a drag moves the table, + and −
// zoom on the centre. Choosing a zoom level starts again from the camera.
// ---------------------------------------------------------------------------
const ZOOM_STEP = 1.25
const MIN_SCALE = 0.2
const MAX_SCALE = 5
const DRAG_THRESHOLD = 4

const freeZoom = ref(1)
const pan = ref({ x: 0, y: 0 })
const moving = ref(false)

function resetFree(): void {
  freeZoom.value = 1
  pan.value = { x: 0, y: 0 }
}
watch(zoom, resetFree)
watch(selectedId, () => {
  if (zoom.value !== 'library') resetFree()
})

/** Close in, the exploded stack rises: the table moves down to make room. */
const lift = computed(() => (zoom.value === 'document' ? 80 * camera.value.scale : 16))
const scale = computed(() => camera.value.scale * freeZoom.value)

/** Zoom by `factor` keeping the point `at` (from the centre of the stage) where it is. */
function zoomBy(factor: number, at = { x: 0, y: 0 }): void {
  const next = Math.min(MAX_SCALE, Math.max(MIN_SCALE, scale.value * factor))
  const k = next / scale.value
  if (k === 1) return
  const px = pan.value.x
  const py = lift.value + pan.value.y
  pan.value = { x: at.x - k * (at.x - px), y: at.y - k * (at.y - py) - lift.value }
  freeZoom.value = next / camera.value.scale
}

let settle: ReturnType<typeof setTimeout> | null = null
function onWheel(event: WheelEvent): void {
  const rect = stageRef.value?.getBoundingClientRect()
  if (!rect) return
  const delta = event.deltaY * (event.deltaMode === 1 ? 16 : 1)
  // A pinch on a trackpad comes as a wheel with ctrlKey, in small steps.
  const factor = Math.exp(-delta * (event.ctrlKey ? 0.01 : 0.0015))
  moving.value = true
  zoomBy(factor, {
    x: event.clientX - rect.left - rect.width / 2,
    y: event.clientY - rect.top - rect.height / 2,
  })
  if (settle) clearTimeout(settle)
  settle = setTimeout(() => (moving.value = false), 160)
}

let drag: { id: number; x: number; y: number; from: { x: number; y: number } } | null = null
let dragged = false
function onPointerDown(event: PointerEvent): void {
  if (event.button !== 0 || (event.target as Element).closest('.overlay')) return
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, from: { ...pan.value } }
  dragged = false
}
function onPointerMove(event: PointerEvent): void {
  if (!drag || event.pointerId !== drag.id) return
  const dx = event.clientX - drag.x
  const dy = event.clientY - drag.y
  if (!dragged && Math.hypot(dx, dy) < DRAG_THRESHOLD) return
  if (!dragged) {
    dragged = true
    moving.value = true
    stageRef.value?.setPointerCapture?.(event.pointerId)
  }
  pan.value = { x: drag.from.x + dx, y: drag.from.y + dy }
}
function onPointerUp(event: PointerEvent): void {
  if (!drag || event.pointerId !== drag.id) return
  drag = null
  if (dragged) moving.value = false
}
/** A drag ends with a click: it must not select the stack it ended on. */
function onClickCapture(event: MouseEvent): void {
  if (!dragged) return
  dragged = false
  event.stopPropagation()
  event.preventDefault()
}
onBeforeUnmount(() => {
  if (settle) clearTimeout(settle)
})

const planeTransform = computed(() => {
  const { cx, cy } = camera.value
  const dx = table.value.width / 2 - cx
  const dy = table.value.height / 2 - cy
  return `translate(${pan.value.x}px, ${lift.value + pan.value.y}px) scale(${scale.value}) rotateX(${TILT_X}deg) rotateZ(${TURN_Z}deg) translate(${dx}px, ${dy}px)`
})

const sheets = computed(() => explodedSheets(selected.value?.doc.pageCount, selectedEntry.value))
const topZ = computed(() => (sheets.value.count - 1) * sheets.value.gap)
const footprints = computed(() =>
  Array.from({ length: Math.min(selectedEntry.value?.analysisCount ?? 0, 4) }),
)
/** The label above the selection faces the screen: the tilt undone, the zoom too. */
const signTransform = computed(
  () =>
    `translateZ(${topZ.value + 26}px) rotateZ(${-TURN_Z}deg) rotateX(${-TILT_X}deg) scale(${1 / scale.value}) translate(-50%, -100%)`,
)

// ---------------------------------------------------------------------------
// Words
// ---------------------------------------------------------------------------
const monthFormat = computed(
  () => new Intl.DateTimeFormat(appLocale.value, { month: 'long', year: 'numeric' }),
)

function formatMonth(date: Date): string {
  const label = monthFormat.value.format(date)
  return label.charAt(0).toUpperCase() + label.slice(1)
}

function countLabel(count: number): string {
  return t(count === 1 ? 'home.stacks.document' : 'home.stacks.documents', { count })
}

function pagesLabel(pageCount: number | null): string {
  return t('home.stacks.pages', { count: pageCount ?? '?' })
}

const pagesTotalLabel = computed(() => {
  const total = props.documents.reduce((sum, doc) => sum + (doc.pageCount ?? 0), 0)
  return t(total === 1 ? 'home.stacks.sheet' : 'home.stacks.sheets', {
    count: total.toLocaleString(appLocale.value),
  })
})
</script>

<style scoped>
.stacks {
  display: flex;
  height: 100%;
  min-height: 0;
  flex-direction: column;
}

/* --------------------------------------------------------------- stage -- */
.stage {
  position: relative;
  /* clip, not hidden: a focused stack must not scroll the table under the sidebar. */
  overflow: clip;
  min-height: 0;
  flex: 1;
  background: var(--bg-canvas);
  cursor: grab;
  touch-action: none;
  /* A drag moves the table: it must not select the words on it. */
  user-select: none;
  /* On the stage, not the table: opacity on the table would flatten it. */
  animation: appear 900ms var(--ease-out) both;
}

.plane {
  position: absolute;
  top: 50%;
  left: 50%;
  border-radius: 34px;
  background-color: var(--bg);
  background-image:
    linear-gradient(var(--canvas-dot) 1px, transparent 1px),
    linear-gradient(90deg, var(--canvas-dot) 1px, transparent 1px);
  background-size: 33px 33px;
  box-shadow: 0 0 0 1px var(--border);
  transform-style: preserve-3d;
  transition: transform 1.1s var(--ease-out);
}

.stage--moving {
  cursor: grabbing;
}
/* Under the hand, the table follows at once. */
.stage--moving .plane,
.stage--moving .sign {
  transition: none;
}

.plate {
  position: absolute;
  box-sizing: border-box;
  border-radius: 22px;
  background: var(--bg-surface);
  box-shadow: 0 0 0 1px var(--border);
}
.plate-month {
  position: absolute;
  top: 16px;
  left: 28px;
  color: var(--text);
  font-size: 30px;
  font-weight: 800;
  letter-spacing: -0.03em;
  white-space: nowrap;
}
.plate-count {
  position: absolute;
  top: 54px;
  left: 30px;
  color: var(--text-muted);
  font: 500 13px var(--font-mono);
}

/* --------------------------------------------------------------- stacks -- */
/* Paper keeps its colours in both themes: it is a page, not a surface. */
.stack {
  position: absolute;
  width: 44px;
  height: 57px;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  transform-style: preserve-3d;
  transition: transform 300ms var(--ease-out);
}
.stack:hover {
  transform: translateZ(10px);
}
.stack:focus-visible {
  outline: none;
}
.face {
  position: absolute;
  top: 0;
  left: 0;
  box-sizing: border-box;
  transition: opacity 400ms ease;
}
.face-shadow {
  width: 44px;
  height: 57px;
  background: rgba(0, 0, 0, 0.18);
  filter: blur(5px);
  transform: translate(4px, 5px);
}
.face-front {
  top: 57px;
  width: 44px;
  height: var(--h);
  background:
    linear-gradient(to bottom, transparent calc(var(--h) - var(--v)), #4ade80 0),
    repeating-linear-gradient(to bottom, #fffdf8 0 1.2px, #dcd4c6 1.2px 2.4px);
  transform: rotateX(90deg);
  transform-origin: top;
}
.face-side {
  width: var(--h);
  height: 57px;
  background:
    linear-gradient(to right, transparent calc(var(--h) - var(--v)), #22c55e 0),
    repeating-linear-gradient(to right, #efe9df 0 1.2px, #cfc6b6 1.2px 2.4px);
  transform: rotateY(-90deg);
  transform-origin: left;
}
.face-top {
  width: 44px;
  height: 57px;
  padding: 9px 8px;
  border: 1px solid #d6cec0;
  border-radius: 2px;
  background:
    repeating-linear-gradient(#e6dfd2 0 1.5px, transparent 1.5px 6px) content-box,
    #fffdf8;
  transform: translateZ(var(--h));
}
.face-thumb {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  border-radius: 1px;
  object-fit: cover;
  object-position: top;
}
.stack:focus-visible .face-top {
  box-shadow: 0 0 0 3px var(--accent);
}
.stack--hit .face-top {
  box-shadow: 0 0 0 2px var(--accent);
}
/* Opacity on the faces, never on the stack: it would flatten it. */
.stack--dim .face {
  opacity: 0.12;
}
.stack--selected .face {
  opacity: 0;
}

/* ------------------------------------------------------- the selection -- */
.exploded {
  position: absolute;
  width: 44px;
  height: 57px;
  pointer-events: none;
  transform-style: preserve-3d;
}
.footprint {
  position: absolute;
  top: calc(-1 * var(--o));
  left: calc(-1 * var(--o));
  width: calc(44px + 2 * var(--o));
  height: calc(57px + 2 * var(--o));
  box-sizing: border-box;
  border: 1.5px dashed var(--text-muted);
  border-radius: 6px;
}
.footprint--active {
  border: 2.5px solid var(--accent);
  background: var(--accent-muted);
}
.sheet {
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  border: 1px solid #d6cec0;
  border-radius: 2px;
  background: #fffdf8;
  transition: transform 900ms var(--ease-out);
}
.sheet--verified {
  border-color: #16a34a;
  background: #dcfce7;
}
.sheet--top {
  overflow: hidden;
  box-shadow: 0 0 0 2px var(--accent);
}
.sheet-preview {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: top;
}
.sign {
  position: absolute;
  top: 28px;
  left: 22px;
  transform-origin: 0 0;
  transition: transform 1.1s var(--ease-out);
}
.sign-pill {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 14px;
  border-radius: var(--radius-pill);
  background: var(--glass-bg);
  box-shadow: var(--shadow-md);
  color: var(--glass-text);
  white-space: nowrap;
}
.sign-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
}
.sign-name {
  overflow: hidden;
  max-width: 300px;
  font-size: 15px;
  font-weight: 600;
  text-overflow: ellipsis;
}
.sign-open {
  display: inline-flex;
  min-height: 32px;
  align-items: center;
  gap: 6px;
  margin-left: 4px;
  padding: 0 12px;
  border-radius: var(--radius-pill);
  background: var(--accent);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  pointer-events: auto;
  text-decoration: none;
}
.sign-open:hover {
  filter: brightness(1.08);
}
.sign-open:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.sign-open-icon {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-width: 2.4;
}
.sign-pages {
  color: var(--glass-muted);
  font: 500 12px var(--font-mono);
}

/* ------------------------------------------------------------- overlays -- */
.overlay {
  position: absolute;
  z-index: 1;
}
.overlay--head {
  top: 24px;
  left: 32px;
  display: flex;
  max-width: 380px;
  flex-direction: column;
  gap: 12px;
}
.headline {
  margin: 0;
  color: var(--text);
  font-size: 40px;
  font-weight: 800;
  letter-spacing: -0.035em;
  line-height: 1;
}
.head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.head-btn {
  min-height: 44px;
  padding: 0 18px;
}
.search {
  display: flex;
  height: 44px;
  box-sizing: border-box;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  color: var(--text-muted);
}
.search:focus-within {
  box-shadow: var(--focus-ring);
}
.search-input {
  user-select: text;
  width: 180px;
  border: 0;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 14px;
  outline: none;
}
.matches {
  align-self: flex-start;
  padding: 6px 12px;
  border-radius: var(--radius-pill);
  background: var(--glass-bg);
  color: var(--glass-text);
  font-size: 12px;
}
.btn-icon {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-width: 2.2;
}

.overlay--legend {
  bottom: 20px;
  left: 32px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  color: var(--text-secondary);
  font-size: 12px;
  list-style: none;
}
.legend {
  display: flex;
  align-items: center;
  gap: 8px;
}
.legend-swatch {
  width: 16px;
  height: 12px;
  box-sizing: border-box;
  flex: none;
}
.legend-swatch--paper {
  border: 1px solid #d6cec0;
  background: repeating-linear-gradient(#fffdf8 0 1.2px, #d6cec0 1.2px 2.4px);
}
.legend-swatch--verified {
  border: 1px solid #16a34a;
  background: #4ade80;
}
.legend-swatch--active {
  border: 2px solid var(--accent);
  border-radius: 3px;
}

.overlay--zoom {
  right: 32px;
  bottom: 20px;
  display: flex;
  gap: 4px;
  padding: 4px;
  border-radius: var(--radius-lg);
  background: var(--bg-elevated);
  box-shadow: 0 0 0 1px var(--border);
}
.zoom-btn {
  min-height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: var(--radius);
  background: transparent;
  color: var(--text);
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
}
.zoom-btn--step {
  min-width: 40px;
  padding: 0;
  font-size: 18px;
}
.zoom-sep {
  width: 1px;
  margin: 6px 2px;
  background: var(--border);
}
.zoom-btn:hover {
  background: var(--bg-hover);
}
.zoom-btn--on,
.zoom-btn--on:hover {
  background: var(--text);
  color: var(--bg);
}
.zoom-btn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

/* ----------------------------------------------------------------- dock -- */
.dock {
  display: flex;
  min-height: 76px;
  box-sizing: border-box;
  flex: none;
  align-items: center;
  gap: 20px;
  padding: 0 32px;
  border-top: 1px solid var(--glass-border);
  background: var(--glass-bg);
  color: var(--glass-text);
}
.dock-doc {
  min-width: 0;
  flex: 1 1 200px;
}
.dock-meta {
  color: var(--glass-muted);
  font-size: 11px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.dock-name {
  overflow: hidden;
  margin-top: 4px;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dock-facts {
  display: flex;
  overflow: hidden;
  min-width: 0;
  flex: 0 1 auto;
  white-space: nowrap;
  align-items: center;
  gap: 12px;
}
.dock-fact {
  color: var(--glass-muted);
  font-size: 12px;
}
.dock-fact--verified {
  color: #4ade80;
}
.dock-library {
  color: var(--glass-muted);
  font-size: 13px;
  text-decoration: none;
  white-space: nowrap;
}
.dock-library:hover {
  color: var(--glass-text);
}
.dock-open {
  min-height: 44px;
  padding: 0 22px;
}

/* ----------------------------------------------------------------- list -- */
.list {
  display: none;
  margin: 0;
  padding: 16px 20px;
  list-style: none;
}
.list-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 4px;
  border-bottom: 1px solid var(--border);
  color: var(--text);
  text-decoration: none;
}
.list-name {
  overflow: hidden;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.list-pages {
  flex: none;
  color: var(--text-muted);
  font-size: 12px;
}

@keyframes appear {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .stage,
  .plane,
  .stack,
  .face,
  .sheet,
  .sign {
    animation: none;
    transition: none;
  }
}

/* The table needs room: below this, a list. */
@media (max-width: 720px) {
  .stage,
  .dock {
    display: none;
  }
  .list {
    display: block;
  }
}
</style>
