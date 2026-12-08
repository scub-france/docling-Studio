<template>
  <div
    class="page-frame"
    data-e2e="analysis-editor-page"
    :data-page="page.page_number"
    :style="{ width: `${box.width}px`, height: `${box.height}px` }"
    @mouseleave="setHovered(null)"
  >
    <template v-if="live">
      <div class="raster" :class="{ 'raster--ready': rasterReady }">
        <PageRaster
          v-if="pdfDocument || pdfFailed"
          :key="pdfFailed ? 'image' : 'pdf'"
          :document-id="documentId"
          :document="pdfDocument"
          :failed="pdfFailed"
          :page-number="page.page_number"
          priority="high"
          @ready="rasterReady = true"
          @error="(source) => emit('raster-error', source)"
        />
      </div>
      <span
        v-for="(veil, index) in veilRects"
        :key="`veil-${index}`"
        class="veil"
        :style="rectStyle(veil.rect)"
      >
        <span class="veil-label">{{ veil.label }}</span>
      </span>
      <button
        v-for="block in blocks"
        :key="block.key"
        type="button"
        class="block"
        :class="{
          'block--selected': block.selected,
          'block--outlined': showBoxes && !block.selected,
          'block--ordered': showOrder && !showBoxes && !block.selected,
          'block--linked': block.id === hoveredId && !block.selected,
        }"
        :style="{ ...rectStyle(block.rect), '--type-color': block.color }"
        :aria-label="block.label"
        :aria-pressed="block.selected"
        :disabled="!interactive"
        :data-e2e="`analysis-editor-block-${block.slug}`"
        @click="(event) => emit('pick', block.id, event.shiftKey || event.metaKey || event.ctrlKey)"
        @mouseenter="setHovered(block.id)"
        @focus="setHovered(block.id)"
        @blur="setHovered(null)"
      >
        <span
          v-if="block.first && block.id === hoveredId && !block.selected"
          class="block-tag"
          :class="{ 'block-tag--shifted': showOrder }"
          aria-hidden="true"
        >
          <span class="tag-dot" />{{ block.typeLabel }}
        </span>
        <span v-if="block.changed && block.first" class="edit-dot" aria-hidden="true" />
        <span
          v-if="block.order !== undefined && block.first"
          class="order-badge"
          :class="{ 'order-badge--selected': block.selected, 'order-badge--next': block.next }"
          aria-hidden="true"
          >{{ block.order }}</span
        >
      </button>
      <slot :anchor="anchorRect" :width="box.width" />
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * One PDF page of the scrolled column, with a button over each element box.
 *
 * The frame always keeps the page's size; the raster and the boxes are only
 * there while the page is `live` (in or near the view). The page itself is
 * never repainted: edits show as marks around it (selection ring, edit dot, a
 * veil over removed elements). The default slot is laid over the page and
 * receives the selected block's rectangle, for the block bar.
 */
import { computed, ref, watch } from 'vue'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import type { Page, Rect } from '../../../shared/types'
import { getElementColor } from '../../../shared/elementColors'
import { PageRaster } from '../../document'
import { BLOCK_PAD, inflateRect, toPixelRect } from '../editorView'
import type { EditorElement } from '../types'
import { useHoverLink } from './hoverLink'

const props = defineProps<{
  documentId: string
  /** The document's PDF, loaded once by the editor; null until it is ready. */
  pdfDocument: PDFDocumentProxy | null
  /** The PDF is unusable: the page draws the server-rendered PNG instead. */
  pdfFailed: boolean
  page: Page
  /** Display size of the page, and the factor from page points to pixels. */
  box: { width: number; height: number; scale: number }
  /** In or near the view: draw the raster and the boxes. */
  live: boolean
  /** Editor elements by Docling `self_ref`, from the same result as `page`. */
  elementByRef: ReadonlyMap<string, EditorElement>
  selectedRefs: ReadonlySet<string>
  /** The selected element the block bar attaches to, when it is on this page. */
  anchorRef: string | null
  changedIds: ReadonlySet<string>
  /** Boxes of removed elements, from the saved result, with their label. */
  veils: readonly { bbox: [number, number, number, number]; label: string }[]
  orderByRef?: ReadonlyMap<string, number>
  nextRef?: string | null
  showBoxes: boolean
  showOrder: boolean
  /** Off while the editor loads: the page shows, its boxes do not react. */
  interactive: boolean
  /** Accessible name of a block, from its element. */
  describe: (element: EditorElement) => string
  /** Short name of an element's type, shown on the hovered block. */
  typeLabel: (element: EditorElement) => string
}>()

const emit = defineEmits<{
  pick: [id: string, additive: boolean]
  'raster-error': [source: 'pdf' | 'image']
}>()

const { hoveredId, setHovered } = useHoverLink()
/** The raster fades in once drawn, instead of popping onto the white page. */
const rasterReady = ref(false)

function slugify(value: string): string {
  return value.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '')
}

const blocks = computed(() => {
  const seen = new Set<string>()
  return props.page.elements.flatMap((pageElement, index) => {
    const ref = pageElement.self_ref
    const element = ref ? props.elementByRef.get(ref) : undefined
    const rect = toPixelRect(pageElement.bbox, props.box.scale)
    if (!ref || !element || !rect) return []
    const first = !seen.has(ref)
    seen.add(ref)
    return [
      {
        key: `${ref}-${index}`,
        id: element.id,
        ref,
        slug: slugify(ref),
        rect: inflateRect(rect, BLOCK_PAD),
        first,
        color: getElementColor(element.type),
        label: props.describe(element),
        typeLabel: props.typeLabel(element),
        selected: props.selectedRefs.has(ref),
        changed: props.changedIds.has(element.id),
        order: props.showOrder ? props.orderByRef?.get(ref) : undefined,
        next: props.showOrder && props.nextRef === ref,
      },
    ]
  })
})

const veilRects = computed(() =>
  props.veils.flatMap((veil) => {
    const rect = toPixelRect(veil.bbox, props.box.scale)
    return rect ? [{ rect: inflateRect(rect, BLOCK_PAD), label: veil.label }] : []
  }),
)

const anchorRect = computed<Rect | null>(() => {
  if (!props.anchorRef) return null
  return blocks.value.find((block) => block.ref === props.anchorRef)?.rect ?? null
})

function rectStyle(rect: Rect): Record<string, string> {
  return {
    left: `${rect.x}px`,
    top: `${rect.y}px`,
    width: `${rect.w}px`,
    height: `${rect.h}px`,
  }
}

// A raster that is unmounted, or swapped for the PNG, has to be drawn again.
watch(
  () => [props.live, props.pdfFailed] as const,
  () => {
    rasterReady.value = false
  },
)
</script>

<style scoped>
.page-frame {
  position: relative;
  flex: none;
  background: #ffffff;
  box-shadow:
    0 0 0 1px var(--border),
    0 4px 16px rgba(0, 0, 0, 0.08);
}
.raster {
  position: absolute;
  inset: 0;
  opacity: 0;
  transition: opacity 180ms ease-out;
}
.raster--ready {
  opacity: 1;
}
.veil {
  position: absolute;
  border-radius: 3px;
  background: rgba(250, 250, 250, 0.84);
  pointer-events: none;
  animation: fade-in 180ms ease-out;
}
.veil-label {
  position: absolute;
  top: 4px;
  left: 6px;
  padding: 1px 6px;
  border: 1px solid #fcd34d;
  border-radius: 4px;
  background: #ffffff;
  color: #92400e;
  font:
    500 10px 'IBM Plex Mono',
    monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.block {
  position: absolute;
  box-sizing: border-box;
  margin: 0;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 3px;
  background: transparent;
  cursor: pointer;
  transition:
    border-color 120ms ease,
    background-color 120ms ease,
    box-shadow 120ms ease;
}
.block:hover:not(:disabled) {
  box-shadow: inset 0 0 0 1px var(--chunk-highlight);
}
/* Lit from the structure tree, or by the keyboard: the same ring, a little fuller. */
.block--linked:not(:disabled) {
  background: color-mix(in srgb, var(--chunk-highlight) 7%, transparent);
  box-shadow: inset 0 0 0 1px var(--chunk-highlight);
}
.block:focus-visible {
  outline: 2px solid var(--chunk-highlight);
  outline-offset: 2px;
}
.block:disabled {
  cursor: default;
}
.block--outlined {
  border-color: var(--type-color);
  background: color-mix(in srgb, var(--type-color) 8%, transparent);
}
.block--ordered {
  border-color: rgba(113, 113, 122, 0.45);
}
.block--selected {
  border: 2px solid var(--chunk-highlight);
  background: color-mix(in srgb, var(--chunk-highlight) 10%, transparent);
}
.block-tag {
  position: absolute;
  bottom: 100%;
  left: -1px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 2px;
  padding: 2px 6px;
  border-radius: 4px;
  background: #18181b;
  color: #fafafa;
  font:
    500 10px/14px Inter,
    sans-serif;
  white-space: nowrap;
  pointer-events: none;
  animation: tag-in 120ms ease-out;
}
.block-tag--shifted {
  left: 14px;
}
.tag-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--type-color);
}
.edit-dot {
  position: absolute;
  top: -5px;
  right: -5px;
  width: 10px;
  height: 10px;
  box-sizing: border-box;
  border: 2px solid #ffffff;
  border-radius: 50%;
  background: var(--chunk-highlight);
  animation: dot-in 200ms ease-out;
}
.order-badge {
  position: absolute;
  top: -11px;
  left: -11px;
  min-width: 20px;
  height: 20px;
  box-sizing: border-box;
  padding: 0 5px;
  border: 1px solid #d4d4d8;
  border-radius: 10px;
  background: #ffffff;
  color: #18181b;
  font:
    600 10px/18px 'IBM Plex Mono',
    monospace;
  text-align: center;
  animation: fade-in 140ms ease-out;
}
.order-badge--selected {
  border-color: var(--chunk-highlight);
  background: var(--chunk-highlight);
}
.order-badge--next {
  border-color: #16a34a;
  color: #166534;
}
@keyframes fade-in {
  from {
    opacity: 0;
  }
}
@keyframes tag-in {
  from {
    opacity: 0;
    transform: translateY(2px);
  }
}
@keyframes dot-in {
  from {
    transform: scale(0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .raster,
  .block {
    transition: none;
  }
  .veil,
  .block-tag,
  .edit-dot,
  .order-badge {
    animation: none;
  }
}
</style>
