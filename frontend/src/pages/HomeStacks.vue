<template>
  <div class="stacks" :style="footprintSize" data-e2e="home-stacks">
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
          <span class="plate-count">{{ formatCount(plate.stacks.length) }}</span>
        </div>

        <button
          v-for="stack in table.stacks"
          :key="stack.doc.id"
          type="button"
          class="stack"
          :class="{
            'stack--selected': stack.doc.id === selectedId,
            'stack--dim': !matchingIds.has(stack.doc.id),
            'stack--hit': query.trim() && matchingIds.has(stack.doc.id),
          }"
          :style="{
            left: `${stack.x}px`,
            top: `${stack.y}px`,
            '--stack-h': `${stack.height}px`,
            '--verified-h': `${stack.verifiedHeight}px`,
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
          @click="selectedId = stack.doc.id"
        >
          <span class="face face-shadow" aria-hidden="true" />
          <span class="face face-front" aria-hidden="true" />
          <span class="face face-side" aria-hidden="true" />
          <span class="face face-top" aria-hidden="true">
            <img
              v-if="thumbIds.has(stack.doc.id)"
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
            v-for="(offset, k) in footprints"
            :key="`f${k}`"
            class="footprint"
            :class="{ 'footprint--current': k === 0 }"
            :style="{ '--footprint-offset': `${offset}px` }"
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
              <span class="sign-pages">{{ formatPages(selected.doc.pageCount) }}</span>
              <RouterLink
                :to="getOpenTarget(selected.doc.id, selectedEntry)"
                class="sign-open"
                data-e2e="home-view"
              >
                {{ t('home.stacks.view') }}
                <svg
                  class="ui-icon ui-icon--14 ui-icon--bold"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                >
                  <path d="M5 12h14M13 6l6 6-6 6" />
                </svg>
              </RouterLink>
            </span>
          </span>
        </div>
      </div>

      <div class="overlay overlay--head">
        <h1 class="headline">
          {{ formatCount(documents.length) }}
          <span class="headline-pages">{{ pagesTotalLabel }}</span>
        </h1>
      </div>

      <!-- Top right: find a document, or bring new ones. -->
      <div class="overlay overlay--tools">
        <div class="head-actions">
          <ImportButton
            :label="t('home.import')"
            primary
            icon
            button-class="head-btn"
            hook="home-import"
            @imported="onImported"
          />
          <label class="ui-search search">
            <svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path d="M20 20l-3.5-3.5" />
            </svg>
            <input
              v-model="query"
              type="search"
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
          <span class="legend-swatch legend-swatch--current" />{{ t('home.stacks.legendSelected') }}
        </li>
      </ul>

      <div
        class="overlay overlay--zoom ui-segmented"
        role="group"
        :aria-label="t('home.stacks.zoom')"
      >
        <button
          type="button"
          class="zoom-step"
          :aria-label="t('home.stacks.zoomOut')"
          :title="t('home.stacks.zoomOut')"
          data-e2e="home-zoom-out"
          @click="zoomBy(1 / ZOOM_STEP)"
        >
          −
        </button>
        <button
          type="button"
          class="zoom-step"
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
          <span class="ui-mono list-pages">{{ formatPages(doc.pageCount) }}</span>
        </RouterLink>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { getPreviewUrl, ImportButton, matchesFilename } from '../features/document'
import { getOpenTarget } from '../features/library'
import { appLocale } from '../shared/appConfig'
import { useI18n } from '../shared/i18n'
import type { Document, DocumentAnalysisOverview } from '../shared/types'
import {
  explodeStack,
  FOOT_H,
  FOOT_W,
  layoutTable,
  PAGE_CAP,
  pickThumbnails,
  spaceFootprints,
  TILT_X,
  TURN_Z,
  type ZoomLevel,
} from './HomeStacks.logic'
import { useStackWords } from './stackWords'
import { useTableCamera } from './useTableCamera'

const props = defineProps<{
  documents: readonly Document[]
  overview: ReadonlyMap<string, DocumentAnalysisOverview>
}>()

/** The page on top of a stack: small, there can be many. */
const THUMB_DPI = 72
const ZOOM_LEVELS: readonly ZoomLevel[] = ['library', 'month', 'document']
const ZOOM_STEP = 1.25
/** The label above the selection floats this high over its top sheet, in px. */
const SIGN_RISE = 26
/**
 * Once it faces the screen, the label steps this far toward the eye, in px.
 * The view has no perspective, so it stays where it was on screen, but it now
 * passes in front of every stack, those nearer the eye included.
 */
const SIGN_LIFT = 4000
/** The footprint of a stack, for the CSS: drawn from the same numbers as the layout. */
const footprintSize = { '--foot-w': `${FOOT_W}px`, '--foot-h': `${FOOT_H}px` }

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

/** What was just imported stands on the table: the first of it is selected. */
function onImported(imported: Document[]): void {
  if (imported[0]) selectedId.value = imported[0].id
}

const selected = computed(() => table.value.stacks.find((s) => s.doc.id === selectedId.value))
const selectedEntry = computed(() =>
  selected.value ? props.overview.get(selected.value.doc.id) : undefined,
)
/** Read once per search, not once per stack and per render. */
const matchingIds = computed(
  () =>
    new Set(
      props.documents.filter((doc) => matchesFilename(doc, query.value)).map((doc) => doc.id),
    ),
)
const matchCount = computed(() => matchingIds.value.size)

// ---------------------------------------------------------------------------
// The camera, and the thumbnails it asks for
// ---------------------------------------------------------------------------
const {
  stageRef,
  scale,
  moving,
  planeTransform,
  zoomBy,
  onWheel,
  onPointerDown,
  onPointerMove,
  onPointerUp,
  onClickCapture,
} = useTableCamera(table, zoom, selectedId)

/**
 * The stacks whose top page is shown. A thumbnail once shown stays: dropping
 * it would ask the API for it again on the way back.
 */
const thumbIds = shallowRef(new Set<string>())
watch(
  () => pickThumbnails(table.value, zoom.value, selectedId.value),
  (ids) => {
    const added = ids.filter((id) => !thumbIds.value.has(id))
    if (added.length) thumbIds.value = new Set([...thumbIds.value, ...added])
  },
  { immediate: true },
)

const sheets = computed(() => explodeStack(selected.value?.doc.pageCount, selectedEntry.value))
const topZ = computed(() => (sheets.value.count - 1) * sheets.value.gap)
const footprints = computed(() => spaceFootprints(selectedEntry.value?.analysisCount ?? 0))
/** The label above the selection faces the screen: the tilt undone, the zoom too. */
const signTransform = computed(
  () =>
    `translateZ(${topZ.value + SIGN_RISE}px) rotateZ(${-TURN_Z}deg) rotateX(${-TILT_X}deg) translateZ(${SIGN_LIFT}px) scale(${1 / scale.value}) translate(-50%, -100%)`,
)

// ---------------------------------------------------------------------------
// Words
// ---------------------------------------------------------------------------
const { formatMonth, formatCount, formatPages } = useStackWords()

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
  width: var(--foot-w);
  height: var(--foot-h);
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
  width: var(--foot-w);
  height: var(--foot-h);
  background: rgba(0, 0, 0, 0.18);
  filter: blur(5px);
  transform: translate(4px, 5px);
}
.face-front {
  top: var(--foot-h);
  width: var(--foot-w);
  height: var(--stack-h);
  background:
    linear-gradient(
      to bottom,
      transparent calc(var(--stack-h) - var(--verified-h)),
      var(--verified) 0
    ),
    repeating-linear-gradient(to bottom, var(--paper) 0 1.2px, var(--paper-front-line) 1.2px 2.4px);
  transform: rotateX(90deg);
  transform-origin: top;
}
.face-side {
  width: var(--stack-h);
  height: var(--foot-h);
  background:
    linear-gradient(
      to right,
      transparent calc(var(--stack-h) - var(--verified-h)),
      var(--verified-side) 0
    ),
    repeating-linear-gradient(
      to right,
      var(--paper-side) 0 1.2px,
      var(--paper-side-line) 1.2px 2.4px
    );
  transform: rotateY(-90deg);
  transform-origin: left;
}
.face-top {
  width: var(--foot-w);
  height: var(--foot-h);
  padding: 9px 8px;
  border: 1px solid var(--paper-edge);
  border-radius: 2px;
  background:
    repeating-linear-gradient(var(--paper-rule) 0 1.5px, transparent 1.5px 6px) content-box,
    var(--paper);
  transform: translateZ(var(--stack-h));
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
  width: var(--foot-w);
  height: var(--foot-h);
  pointer-events: none;
  transform-style: preserve-3d;
}
.footprint {
  position: absolute;
  top: calc(-1 * var(--footprint-offset));
  left: calc(-1 * var(--footprint-offset));
  width: calc(var(--foot-w) + 2 * var(--footprint-offset));
  height: calc(var(--foot-h) + 2 * var(--footprint-offset));
  box-sizing: border-box;
  border: 1.5px dashed var(--text-muted);
  border-radius: 6px;
}
.footprint--current {
  border: 2.5px solid var(--accent);
  background: var(--accent-muted);
}
.sheet {
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  border: 1px solid var(--paper-edge);
  border-radius: 2px;
  background: var(--paper);
  transition: transform 900ms var(--ease-out);
}
.sheet--verified {
  border-color: var(--verified-edge);
  background: var(--verified-sheet);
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
/* Over the centre of the stack. */
.sign {
  position: absolute;
  top: calc(var(--foot-h) / 2);
  left: calc(var(--foot-w) / 2);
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
  color: var(--on-accent);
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
/* The pages under the documents, a little smaller, in a lighter weight. */
.headline-pages {
  display: block;
  margin-top: 6px;
  font-size: 30px;
  font-weight: 400;
}
.overlay--tools {
  top: 24px;
  right: 32px;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 12px;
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
/* The shared search field, at the height of the Import button beside it. */
.search {
  height: 44px;
  padding: 0 12px;
  border-color: var(--border);
}
.search:focus-within {
  border-color: var(--border);
}
.search input {
  user-select: text;
  width: 180px;
  flex: none;
  font-size: 14px;
}
.matches {
  padding: 6px 12px;
  border-radius: var(--radius-pill);
  background: var(--glass-bg);
  color: var(--glass-text);
  font-size: 12px;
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
  border: 1px solid var(--paper-edge);
  background: repeating-linear-gradient(var(--paper) 0 1.2px, var(--paper-edge) 1.2px 2.4px);
}
.legend-swatch--verified {
  border: 1px solid var(--verified-edge);
  background: var(--verified);
}
.legend-swatch--current {
  border: 2px solid var(--accent);
  border-radius: 3px;
}

/* The shared segmented control, larger, its choice inverted like a key pressed. */
.overlay--zoom {
  right: 32px;
  bottom: 20px;
  gap: 4px;
  padding: 4px;
  border-radius: var(--radius-lg);
  box-shadow: 0 0 0 1px var(--border);
}
.overlay--zoom > button {
  height: auto;
  min-height: 40px;
  padding: 0 16px;
  border-radius: var(--radius);
  color: var(--text);
  font-weight: 600;
}
.overlay--zoom > button.zoom-step {
  min-width: 40px;
  padding: 0;
  font-size: 18px;
}
.overlay--zoom > button:hover {
  background: var(--bg-hover);
}
.overlay--zoom > button[aria-pressed='true'],
.overlay--zoom > button[aria-pressed='true']:hover {
  background: var(--text);
  box-shadow: none;
  color: var(--bg);
}
.overlay--zoom > button:focus-visible {
  box-shadow: var(--focus-ring);
}
.zoom-sep {
  width: 1px;
  margin: 6px 2px;
  background: var(--border);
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
  .stage {
    display: none;
  }
  .list {
    display: block;
  }
}
</style>
