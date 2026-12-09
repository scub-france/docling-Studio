<template>
  <svg
    class="thread"
    :class="{ 'thread--map': map, 'thread--focus': focusPath !== '' }"
    aria-hidden="true"
  >
    <path v-if="thread.halo" class="thread-halo" :d="thread.halo" />
    <path v-if="thread.stubs" class="thread-stub" :d="thread.stubs" />
    <path v-if="thread.jumps" class="thread-jump" :d="thread.jumps" />
    <path v-if="thread.forward" class="thread-forward" :d="thread.forward" />
    <path v-if="focusPath" class="thread-focus-halo" :d="focusPath" />
    <path v-if="focusPath" class="thread-focus" :d="focusPath" />
    <path v-for="leader in leaders" :key="leader" class="thread-leader" :d="leader" />
    <path v-if="thread.backward" class="thread-back" :d="thread.backward" />
    <path v-if="thread.arrows" class="thread-arrow" :d="thread.arrows" />
    <path v-if="thread.run" :key="glintKey" class="thread-glint" :d="thread.run" pathLength="100" />
  </svg>
  <template v-if="map">
    <span
      v-for="station in thread.stations"
      :key="station.id"
      class="station station--dot"
      :class="stationClasses(station)"
      :style="stationStyle(station)"
      aria-hidden="true"
    />
  </template>
  <template v-else>
    <button
      v-for="station in thread.stations"
      :key="station.id"
      type="button"
      class="station"
      :class="stationClasses(station)"
      :style="stationStyle(station)"
      :aria-label="label(station)"
      :title="station.back ? t('analysisEditor.stationBack') : undefined"
      :aria-pressed="selected.has(station.id)"
      :disabled="!interactive"
      :data-e2e="`analysis-editor-station-${slug(station)}`"
      @click="(event) => pick(station.id, event.shiftKey || event.metaKey || event.ctrlKey, 'page')"
      @mouseenter="hover(station.id)"
      @mouseleave="hover(null)"
      @focus="hover(station.id)"
      @blur="hover(null)"
    >
      {{ ranks.get(station.id) }}
    </button>
  </template>
</template>

<script setup lang="ts">
/**
 * The reading line of one page: the curves under, the stations over the
 * blocks. A station is a button that selects its block; on an Overview
 * thumbnail it is a plain dot. The glint path is keyed on `glintKey`, so it
 * is drawn anew, and runs once, each time the scene asks for it.
 *
 * The station under the pointer (or the one selected, when nothing is
 * hovered) is the focus: the step that reaches it and the step that leaves it
 * are drawn solid over the rest, and the stations before and after it open
 * with their numbers. On a crowded page, where most stations are dots, that
 * is how the order is read: point at a block, see where reading comes from
 * and where it goes.
 */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { useElementLabels } from './elementLabels'
import { useSceneContext } from './sceneContext'
import { refSlug } from './sceneModel'
import { leaderPath, type Station, type Thread } from './threadGeometry'

const props = defineProps<{ thread: Thread; map: boolean }>()

/** Size of a crowded station once it opens: that of a plain one. */
const OPEN_DIAMETER = 20

const { t } = useI18n()
const { typeLabel } = useElementLabels()
const { ranks, selected, hoveredId, interactive, glintKey, elementById, pick, hover } =
  useSceneContext()

/** A selected station is tied to its block by a short leader (not on a thumbnail). */
const leaders = computed(() =>
  props.map
    ? []
    : props.thread.stations.filter((station) => selected.value.has(station.id)).map(leaderPath),
)

/** Index of the station in focus on this page: the hovered one, else the single selected one. */
const focusIndex = computed(() => {
  if (props.map) return -1
  const stations = props.thread.stations
  const hovered = hoveredId.value
  if (hovered) return stations.findIndex((station) => station.id === hovered)
  if (selected.value.size !== 1) return -1
  const [only] = selected.value
  return stations.findIndex((station) => station.id === only)
})
/** The step into the focus and the step out of it. */
const focusPath = computed(() => {
  const index = focusIndex.value
  if (index < 0) return ''
  return (props.thread.steps[index - 1] ?? '') + (props.thread.steps[index] ?? '')
})
/** The stations read just before and just after the focus: they show their numbers. */
const nearIds = computed(() => {
  const index = focusIndex.value
  const stations = props.thread.stations
  const near = new Set<string>()
  if (index < 0) return near
  if (stations[index - 1]) near.add(stations[index - 1].id)
  if (stations[index + 1]) near.add(stations[index + 1].id)
  return near
})

function isOpen(station: Station): boolean {
  return (
    selected.value.has(station.id) ||
    hoveredId.value === station.id ||
    nearIds.value.has(station.id)
  )
}

function stationClasses(station: Station): Record<string, boolean> {
  const on = selected.value.has(station.id)
  return {
    [`station--${station.kind}`]: true,
    'station--on': on,
    'station--back': station.back && !on,
    'station--hot': hoveredId.value === station.id && !on,
    'station--near': nearIds.value.has(station.id) && !on,
    // A crowded station is a dot until it is in focus, or next to it.
    'station--compact': station.compact && !isOpen(station),
  }
}

function stationStyle(station: Station): Record<string, string> {
  // A crowded station opens to the full size when in focus, or next to it.
  const open = station.compact && !props.map && isOpen(station)
  const diameter = open ? OPEN_DIAMETER : station.r * 2
  return {
    left: `${station.x}px`,
    top: `${station.y}px`,
    minWidth: `${diameter}px`,
    height: `${diameter}px`,
  }
}

function label(station: Station): string {
  const element = elementById.value.get(station.id)
  return t('analysisEditor.station', {
    n: ranks.value.get(station.id) ?? '',
    label: element ? typeLabel(element) : '',
  })
}

function slug(station: Station): string {
  return refSlug(elementById.value.get(station.id)?.selfRef ?? station.id)
}
</script>

<style scoped>
/* The line is drawn on the white PDF page: its colors are the same in both
 * themes. Amber is the highlight token; the error red and the dark heading
 * ink are written out because the theme tokens for them change with the
 * theme, and the page does not. */
.thread {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
  pointer-events: none;
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
  animation: line-in 180ms var(--ease-out);
}
.thread-halo {
  stroke: #ffffff;
  stroke-width: 7;
}
.thread-stub {
  stroke: var(--chunk-highlight);
  stroke-width: 2.5;
  stroke-dasharray: 0.1 7;
}
.thread-forward {
  stroke: var(--chunk-highlight);
  stroke-width: 2.5;
}
/* A step across the page: light, so it does not cut through the text. */
.thread-jump {
  stroke: var(--chunk-highlight);
  stroke-width: 1.5;
  stroke-dasharray: 0.1 5;
  opacity: 0.55;
  transition: opacity 160ms ease;
}
/* A block is in focus: the rest of the line steps back, and the step that
 * reaches it and the one that leaves it are drawn solid over the page. */
.thread-forward {
  transition: opacity 160ms ease;
}
.thread--focus .thread-forward {
  opacity: 0.28;
}
.thread--focus .thread-jump {
  opacity: 0.22;
}
.thread-focus-halo {
  stroke: #ffffff;
  stroke-width: 9;
  opacity: 0.95;
}
.thread-focus {
  stroke: var(--chunk-highlight);
  stroke-width: 3.5;
}
.thread-leader {
  stroke: var(--chunk-highlight);
  stroke-width: 2;
}
.thread-back {
  stroke: #ef4444;
  stroke-width: 2.5;
  stroke-dasharray: 0.1 7;
}
.thread-arrow {
  fill: #ef4444;
  stroke: none;
}
/* A thin white spark that runs once along the line, in reading order. */
.thread-glint {
  stroke: #ffffff;
  stroke-width: 1.5;
  stroke-dasharray: 5 200;
  opacity: 0;
  animation: glint 2s cubic-bezier(0.4, 0, 0.2, 1) both;
}
@keyframes glint {
  0% {
    stroke-dashoffset: 5;
    opacity: 0;
  }
  8%,
  88% {
    opacity: 0.95;
  }
  100% {
    stroke-dashoffset: -100;
    opacity: 0;
  }
}
@keyframes line-in {
  from {
    opacity: 0;
  }
}

.station {
  position: absolute;
  z-index: 2;
  display: flex;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0 4px;
  border: 1.5px solid var(--chunk-highlight);
  border-radius: 999px;
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(24, 24, 27, 0.18);
  color: #92400e;
  cursor: pointer;
  font:
    600 10px/1 var(--font-mono),
    monospace;
  transform: translate(-50%, -50%);
  transition:
    transform 160ms var(--ease-out),
    box-shadow 160ms ease;
}
.station:disabled {
  cursor: default;
}
.station:focus-visible {
  outline: 2px solid var(--chunk-highlight);
  outline-offset: 2px;
}
/* A heading is a dark disc, a table a rounded square, running text a ring. */
/* The white ring is lost on the page and shows on a dark canvas, where the
 * spine of a page with a thin margin runs: the dark disc would vanish there. */
.station--head {
  border-color: #18181b;
  background: #18181b;
  box-shadow:
    0 0 0 1.5px #ffffff,
    0 1px 2px rgba(24, 24, 27, 0.18);
  color: #ffffff;
}
.station--table {
  border-radius: 7px;
}
.station--back {
  border-color: #ef4444;
}
.station--hot {
  box-shadow:
    0 0 0 3px var(--highlight-ring),
    0 1px 2px rgba(24, 24, 27, 0.18);
  transform: translate(-50%, -50%) scale(1.16);
}
.station--on {
  border-color: var(--chunk-highlight);
  background: var(--chunk-highlight);
  box-shadow:
    0 0 0 3px var(--highlight-ring),
    0 1px 2px rgba(24, 24, 27, 0.18);
  color: var(--on-bright);
}
/* Read just before or just after the block in focus: open, with its number. */
.station--near {
  z-index: 3;
  box-shadow:
    0 0 0 3px var(--highlight-ring),
    0 1px 3px rgba(24, 24, 27, 0.28);
}
/* Crowded: a dot with no number, lifted above its neighbours once it opens. */
.station--compact {
  padding: 0;
  box-shadow: none;
  font-size: 0;
}
.station--compact.station--head {
  box-shadow: 0 0 0 1.5px #ffffff;
}
.station--hot,
.station--on {
  z-index: 3;
}
/* On a thumbnail: dots, no numbers, nothing to click. */
.station--dot {
  padding: 0;
  box-shadow: none;
  pointer-events: none;
}
.station--dot.station--table {
  border-radius: 2px;
}

@media (prefers-reduced-motion: reduce) {
  .thread,
  .thread-glint {
    animation: none;
  }
  .station,
  .thread-forward,
  .thread-jump {
    transition: none;
  }
}
</style>
