<template>
  <div class="bbox-overlay">
    <!-- Legend bar: one pill per type, click to hide its boxes -->
    <div class="overlay-legend" v-if="pageData">
      <button
        v-for="[type, color] in Object.entries(ELEMENT_COLORS)"
        :key="type"
        type="button"
        class="legend-chip"
        :class="{ dimmed: hiddenTypes.has(type) }"
        :aria-pressed="!hiddenTypes.has(type)"
        @click="toggleType(type)"
      >
        <span class="legend-dot" :style="{ background: color }" />
        <span>{{ type }}</span>
        <span class="legend-count">{{ countElements(type) }}</span>
      </button>
    </div>

    <!-- Canvas + Tooltip (positioned over image via parent) -->
    <canvas
      ref="canvasRef"
      class="overlay-canvas"
      @mousemove="onMouseMove"
      @mouseleave="onMouseLeave"
    />
    <div v-if="hoveredElement" class="tooltip" :style="tooltipStyle">
      <span class="tooltip-type">
        <span
          class="legend-dot"
          :style="{ background: ELEMENT_COLORS[hoveredElement.type] || ELEMENT_COLORS.text }"
        />
        {{ hoveredElement.type }}
      </span>
      <span class="tooltip-content">{{ hoveredElement.content?.substring(0, 150) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick, reactive, onBeforeUnmount } from 'vue'
import { computeScale, bboxToRect, isPointInRect } from '@/shared/bboxScaling'
import type { Page, PageElement, ChunkBbox } from '../../../shared/types'
import { ELEMENT_COLORS } from '@/shared/elementColors'
import { createCssTokenReader } from '@/shared/cssTokens'

const props = withDefaults(
  defineProps<{
    imageEl: HTMLElement | null
    pageData: Page | null
    highlightedIndex: number
    highlightedBboxes: ChunkBbox[]
  }>(),
  { highlightedBboxes: () => [] },
)

const emit = defineEmits<{
  'highlight-element': [index: number]
}>()

const hiddenTypes = reactive(new Set<string>())
const canvasRef = ref<HTMLCanvasElement | null>(null)
const hoveredElement = ref<PageElement | null>(null)
const tooltipStyle = ref<Record<string, string>>({})

const visibleElements = computed(() => {
  if (!props.pageData) return []
  return props.pageData.elements.filter((e: PageElement) => !hiddenTypes.has(e.type))
})

// Single source of truth for content-bearing elements.
// Used by both draw() and onMouseMove() to keep highlight indices in sync.
const contentElements = computed(() => {
  if (!props.pageData) return []
  return props.pageData.elements.filter((e: PageElement) => e.content)
})

function toggleType(type: string): void {
  if (hiddenTypes.has(type)) hiddenTypes.delete(type)
  else hiddenTypes.add(type)
  draw()
}

function countElements(type: string): number {
  if (!props.pageData) return 0
  return props.pageData.elements.filter((e: PageElement) => e.type === type).length
}

type Scale = ReturnType<typeof computeScale>

// Retina support: scale the canvas backing store by devicePixelRatio
// so strokes render crisp on high-DPI screens.
function prepareCanvas(
  canvas: HTMLCanvasElement,
  img: HTMLElement,
): CanvasRenderingContext2D | null {
  const dpr = window.devicePixelRatio || 1
  canvas.width = img.clientWidth * dpr
  canvas.height = img.clientHeight * dpr
  canvas.style.width = img.clientWidth + 'px'
  canvas.style.height = img.clientHeight + 'px'

  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, img.clientWidth, img.clientHeight)
  return ctx
}

function drawElementBoxes(ctx: CanvasRenderingContext2D, scale: Scale): void {
  const hasHighlight = props.highlightedIndex >= 0
  const hasChunkHighlight = props.highlightedBboxes.length > 0

  for (const el of visibleElements.value) {
    const rect = bboxToRect(el.bbox, scale)
    const color = ELEMENT_COLORS[el.type] || ELEMENT_COLORS.text

    const elContentIdx = contentElements.value.indexOf(el)
    const isHighlighted = hasHighlight && elContentIdx === props.highlightedIndex
    const dimmed = (hasHighlight || hasChunkHighlight) && !isHighlighted

    ctx.strokeStyle = dimmed ? color + '40' : color
    ctx.lineWidth = isHighlighted ? 3 : 2
    ctx.strokeRect(rect.x, rect.y, rect.w, rect.h)

    ctx.fillStyle = color + (isHighlighted ? '40' : dimmed ? '08' : '20')
    ctx.fillRect(rect.x, rect.y, rect.w, rect.h)
  }
}

// Draw chunk-highlighted bboxes on top with the --chunk-highlight token
// (app/App.vue), read once per draw; the fill keeps the former 0x30 alpha.
function drawChunkBoxes(
  ctx: CanvasRenderingContext2D,
  canvas: HTMLCanvasElement,
  scale: Scale,
): void {
  const chunkColor = createCssTokenReader(canvas)('--chunk-highlight')
  for (const cb of props.highlightedBboxes) {
    const rect = bboxToRect(cb.bbox, scale)
    ctx.strokeStyle = chunkColor
    ctx.lineWidth = 3
    ctx.strokeRect(rect.x, rect.y, rect.w, rect.h)
    ctx.fillStyle = chunkColor
    ctx.globalAlpha = 0x30 / 255
    ctx.fillRect(rect.x, rect.y, rect.w, rect.h)
    ctx.globalAlpha = 1
  }
}

function draw(): void {
  const canvas = canvasRef.value
  const img = props.imageEl
  if (!canvas) return
  if (!img) {
    canvas.width = 0
    canvas.height = 0
    hoveredElement.value = null
    return
  }

  if (!img.clientWidth || !img.clientHeight) return

  const ctx = prepareCanvas(canvas, img)
  if (!ctx) return

  if (!props.pageData) return

  const scale = computeScale(
    img.clientWidth,
    img.clientHeight,
    props.pageData.width,
    props.pageData.height,
  )

  drawElementBoxes(ctx, scale)
  if (props.highlightedBboxes.length > 0) drawChunkBoxes(ctx, canvas, scale)
}

function onMouseLeave(): void {
  hoveredElement.value = null
  emit('highlight-element', -1)
}

function findElementAt(
  mx: number,
  my: number,
  scale: Scale,
): { found: PageElement | null; foundIdx: number } {
  for (const el of visibleElements.value) {
    if (isPointInRect(mx, my, bboxToRect(el.bbox, scale))) {
      return { found: el, foundIdx: contentElements.value.indexOf(el) }
    }
  }
  return { found: null, foundIdx: -1 }
}

function onMouseMove(e: MouseEvent): void {
  const canvas = canvasRef.value
  const img = props.imageEl
  if (!canvas || !img || !props.pageData) return

  const canvasRect = canvas.getBoundingClientRect()
  const mx = e.clientX - canvasRect.left
  const my = e.clientY - canvasRect.top

  const scale = computeScale(
    img.clientWidth,
    img.clientHeight,
    props.pageData.width,
    props.pageData.height,
  )

  const { found, foundIdx } = findElementAt(mx, my, scale)

  hoveredElement.value = found
  emit('highlight-element', foundIdx)
  if (found) {
    tooltipStyle.value = {
      left: `${Math.min(mx + 12, canvas.width - 250)}px`,
      top: `${my + 12}px`,
    }
  }
}

let resizeObserver: ResizeObserver | null = null
watch(
  () => props.imageEl,
  (element) => {
    resizeObserver?.disconnect()
    resizeObserver = null
    if (!element) return
    resizeObserver = new ResizeObserver(() => draw())
    resizeObserver.observe(element)
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  resizeObserver?.disconnect()
})

// Redraw when data or image changes
watch(
  [
    () => props.pageData,
    () => props.imageEl,
    () => props.highlightedIndex,
    () => props.highlightedBboxes,
    hiddenTypes,
  ],
  () => {
    nextTick(draw)
  },
)

// Expose draw so parent can call it after image load
defineExpose({ draw })
</script>

<style scoped>
.bbox-overlay {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.overlay-legend {
  position: absolute;
  top: 8px;
  left: 8px;
  right: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  z-index: 5;
  pointer-events: auto;
}

/* Small pills floating over the page: a surface with a hairline, so they
   read on the white paper in both themes. */
.legend-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
  transition:
    background-color var(--transition),
    opacity var(--transition);
}

.legend-chip:hover {
  background: var(--bg-elevated);
  color: var(--text);
}

.legend-chip:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.legend-chip.dimmed {
  opacity: 0.5;
  text-decoration: line-through;
}

/* The type colour lives on the dot only: it must match the boxes drawn on
   the canvas, and most of the palette fails contrast as text. */
.legend-dot {
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: 50%;
}

.legend-count {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

.overlay-canvas {
  position: absolute;
  top: 0;
  left: 0;
  pointer-events: auto;
  /* No CSS width/height — dimensions set purely by canvas.width/height in JS
     to avoid browser stretching the canvas content */
}

.tooltip {
  position: absolute;
  z-index: 10;
  max-width: 250px;
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  pointer-events: none;
}

.tooltip-type {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.tooltip-content {
  display: block;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.5;
  word-break: break-word;
}

@media (prefers-reduced-motion: reduce) {
  .legend-chip {
    transition: none;
  }
}
</style>
