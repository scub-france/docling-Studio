<template>
  <div
    class="scene-page"
    :class="`scene-page--${mode}`"
    :data-e2e="mode === 'map' ? undefined : 'analysis-editor-page'"
    :data-page="page.page_number"
    :style="{ width: `${box.width}px`, height: `${box.height}px` }"
    @mouseleave="hover(null)"
  >
    <template v-if="live">
      <div class="scene-raster" :class="{ 'scene-raster--ready': rasterReady }">
        <PageRaster
          v-if="pdfDocument || pdfFailed"
          :key="pdfFailed ? 'image' : 'pdf'"
          :document-id="documentId"
          :document="pdfDocument"
          :failed="pdfFailed"
          :page-number="page.page_number"
          :priority="mode === 'map' ? 'low' : 'high'"
          @ready="rasterReady = true"
          @error="rasterError"
        />
      </div>
      <!-- The quotes of an answer: highlighter over the words, and for each
           quote its numbered tab in the margin, beside the page. -->
      <span
        v-for="stroke in strokes"
        :key="`${stroke.key}-${quoteTick(stroke.n)}`"
        class="quote-stroke"
        :class="{ 'quote-stroke--map': mode === 'map' }"
        :style="{ ...rectStyle(stroke.rect), '--pen': stroke.color, '--i': stroke.order }"
        :data-n="stroke.n"
        data-e2e="ask-mark"
        aria-hidden="true"
      />
      <span
        v-for="flag in flags"
        :key="`flag-${flag.n}`"
        class="quote-flag"
        :style="{ top: `${flag.top}px`, '--pen': flag.color, '--pen-ink': flag.ink }"
        :data-n="flag.n"
        data-e2e="ask-flag"
        aria-hidden="true"
        >{{ flag.n }}</span
      >
      <!-- Docling's layout score of each block, in the margin beside it:
           beside the page, never over it. Out of the tab order: the block is
           the control the keyboard reaches, the mark repeats it for the pointer. -->
      <button
        v-for="mark in confidenceMarks"
        :key="`conf-${mark.key}`"
        type="button"
        class="conf-mark"
        :class="{
          'conf-mark--unsure': mark.tone === 'unsure',
          'conf-mark--low': mark.tone === 'low',
          'conf-mark--selected': selected.has(mark.id),
          'conf-mark--thin': mark.height < 13,
          'conf-mark--bare': bareMarks,
        }"
        :style="{ top: `${mark.top}px`, height: `${mark.height}px` }"
        :aria-label="mark.label"
        :aria-pressed="selected.has(mark.id)"
        :disabled="!interactive"
        tabindex="-1"
        data-e2e="confidence-mark"
        :data-tone="mark.tone"
        :title="t('confidence.blockHint', { score: mark.score })"
        @click="pick(mark.id, false, 'page')"
        @mouseenter="hover(mark.id)"
        @focus="hover(mark.id)"
        @blur="hover(null)"
      >
        <span>{{ mark.score }}</span>
        <i aria-hidden="true" />
      </button>
      <span
        v-if="mode === 'map' && pageTone && pageTone !== 'ok'"
        class="conf-band"
        :class="`conf-band--${pageTone}`"
        aria-hidden="true"
      />
      <span
        v-for="(veil, index) in veils"
        :key="`veil-${index}`"
        class="scene-veil"
        :style="rectStyle(veil.rect)"
      >
        <span v-if="mode === 'page'" class="scene-veil-label">{{ veil.label }}</span>
      </span>
      <button
        v-for="block in blocks"
        :key="block.key"
        type="button"
        class="block"
        :class="{
          'block--selected': selected.has(block.id),
          'block--hot': hoveredId === block.id && !selected.has(block.id),
          'block--highlight': highlighted.has(block.id),
          'block--cited': cited.has(block.id),
          'block--shown': showBlocks && mode === 'page',
          'block--near': isNear(block.id) && !selected.has(block.id),
          'block--unsure': blockTones.get(block.key) === 'unsure',
          'block--low': blockTones.get(block.key) === 'low',
        }"
        :style="{
          ...rectStyle(block.rect),
          '--tint': block.tint,
          '--pen': cited.get(block.id)?.color,
        }"
        :aria-label="block.label"
        :aria-pressed="selected.has(block.id)"
        :disabled="!interactive"
        :tabindex="mode === 'map' ? -1 : undefined"
        :data-e2e="`analysis-editor-block-${block.slug}`"
        @click="
          (event) =>
            pick(
              block.id,
              event.shiftKey || event.metaKey || event.ctrlKey,
              mode === 'map' ? 'overview' : 'page',
            )
        "
        @mouseenter="hover(block.id)"
        @focus="hover(block.id)"
        @blur="hover(null)"
      >
        <span v-if="block.first && changed.has(block.id)" class="edit-dot" aria-hidden="true" />
        <span
          v-if="block.first && rankShown(block.id)"
          class="block-rank paper-chip"
          :class="{ 'block-rank--focus': readingFocus?.id === block.id }"
          aria-hidden="true"
          >{{ ranks.get(block.id) }}</span
        >
      </button>
      <ReadingLine v-if="thread" :thread="thread" :map="mode === 'map'" />
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * One PDF page of the scene, with a button over each block, the veils of
 * removed blocks and the reading line. `page` mode is full size; `map` mode is
 * an Overview thumbnail: the page fades back and each block is tinted by type.
 * While the reading line shows, the block in focus and the blocks read just
 * before and just after it light up, and wear their rank where their station
 * is only a dot: the order is read on the blocks themselves, which are easier
 * to see than the stations on a crowded page.
 *
 * The frame always keeps the page's size; the raster, the blocks and the line
 * are only there while the page is `live` (in or near the view). Nothing
 * else is laid over the page: the bar of the selection lives off it. The
 * quotes of an answer are drawn in the page itself, as a highlighter would,
 * and their numbers sit on tabs in the margin.
 */
import { computed, ref, watch } from 'vue'
import type { Page, Rect } from '../../../shared/types'
import { useI18n } from '../../../shared/i18n'
import { PageRaster } from '../../document'
import { BLOCK_PAD, inflateRect, toPixelRect } from '../editorView'
import { citedElements, placeFlagsOnPage, strokesOnPage } from './quoteMarks'
import ReadingLine from './ReadingLine.vue'
import { useSceneContext } from './sceneContext'
import { boxRef, overviewTint, refSlug, stationKind } from './sceneModel'
import { buildThread } from './threadGeometry'

const props = defineProps<{
  page: Page
  /** Display size of the page, and the factor from page points to pixels. */
  box: { width: number; height: number; scale: number }
  live: boolean
  mode: 'page' | 'map'
  /**
   * The margin has no room for numbers (Side by side): the confidence marks
   * keep their rail, and the scores are written elsewhere.
   */
  bareMarks?: boolean
}>()

const {
  documentId,
  pdfDocument,
  pdfFailed,
  elementByRef,
  boxesByRef,
  ranks,
  rankCount,
  selected,
  changed,
  highlighted,
  veilsByPage,
  quotes,
  quoteTick,
  hoveredId,
  readingLine,
  readingFocus,
  showBlocks,
  confidence,
  interactive,
  describe,
  pick,
  hover,
  rasterError,
} = useSceneContext()
const { t } = useI18n()

/** The raster fades in once drawn, instead of popping onto the white page. */
const rasterReady = ref(false)
/** Docling's boxes hug the glyphs: a frame drawn on the box itself would cut the text. */
const pad = computed(() => (props.mode === 'map' ? 1 : BLOCK_PAD))

const blocks = computed(() =>
  props.page.elements.flatMap((item, index) => {
    const ref = boxRef(props.page.page_number, index, item.self_ref)
    const element = elementByRef.value.get(ref)
    const rect = toPixelRect(item.bbox, props.box.scale)
    if (!element || !rect) return []
    // The station and the edit dot go on the element's first box only.
    const first = boxesByRef.value.get(ref)?.[0]
    return [
      {
        key: `${ref}-${index}`,
        index,
        id: element.id,
        ref,
        element,
        slug: refSlug(ref),
        rect: inflateRect(rect, pad.value),
        first: first?.pageNumber === props.page.page_number && first.index === index,
        tint: overviewTint(element.type),
        label: describe(element),
      },
    ]
  }),
)

const thread = computed(() => {
  if (!readingLine.value) return null
  const rankOf = (id: string): number => ranks.value.get(id) ?? 0
  const onLine = blocks.value
    .filter((block) => block.first && rankOf(block.id) > 0)
    .sort((a, b) => rankOf(a.id) - rankOf(b.id))
  if (!onLine.length) return null
  return buildThread(
    onLine.map((block) => ({
      id: block.id,
      kind: stationKind(block.element.type),
      left: block.rect.x,
      top: block.rect.y,
      height: block.rect.h,
      width: block.rect.w,
    })),
    {
      map: props.mode === 'map',
      continuesBefore: rankOf(onLine[0].id) > 1,
      continuesAfter: rankOf(onLine[onLine.length - 1].id) < rankCount.value,
    },
  )
})

/** Read just before or just after the element in focus. */
function isNear(id: string): boolean {
  const focus = readingFocus.value
  return props.mode === 'page' && Boolean(focus) && (focus?.before === id || focus?.after === id)
}
/** Blocks whose station carries its number: the block need not repeat it. */
const numbered = computed(
  () =>
    new Set(
      (thread.value?.stations ?? [])
        .filter((station) => !station.compact)
        .map((station) => station.id),
    ),
)
/**
 * The focus and its two neighbours say their rank on their block, where the
 * line does not: a station shrunk to a dot, as on a crowded page.
 */
function rankShown(id: string): boolean {
  if (props.mode !== 'page' || numbered.value.has(id)) return false
  return readingFocus.value?.id === id || isNear(id)
}

// ------------------------------------------------------------ confidence

/** The score of each block of the page, for the margin of Page view. */
const confidenceMarks = computed(() => {
  const scores = confidence.value?.blocks
  if (props.mode !== 'page' || !scores) return []
  return blocks.value.flatMap((block) => {
    const entry = scores.get(`${props.page.page_number}:${block.index}`)
    if (!entry) return []
    return [
      {
        key: block.key,
        id: block.id,
        top: block.rect.y,
        height: block.rect.h,
        score: entry.label,
        tone: entry.tone,
        label: `${block.label} · ${entry.label}`,
      },
    ]
  })
})
/** Blocks Docling was less sure of: outlined with dashes, in the colour of their mark. */
const blockTones = computed(
  () => new Map(confidenceMarks.value.map((mark) => [mark.key, mark.tone] as const)),
)
/** How the page's own score is drawn on its thumbnail. */
const pageTone = computed(() => confidence.value?.pages.get(props.page.page_number)?.tone ?? null)

// ------------------------------------------------------------ quotes

const strokes = computed(() =>
  strokesOnPage(quotes.value, props.page.page_number, props.box, props.mode === 'page'),
)
/** Quotes whose words the page cannot place: their block is lit instead. */
const cited = computed(() => citedElements(quotes.value))
/** A thumbnail has no margin to speak of: the tabs are for the full-size page. */
const flags = computed(() => {
  if (props.mode === 'map' || !quotes.value.length) return []
  return placeFlagsOnPage(quotes.value, props.page.page_number, props.box, (id) => {
    const block = blocks.value.find((candidate) => candidate.id === id && candidate.first)
    return block ? block.rect.y : null
  })
})

const veils = computed(() =>
  (veilsByPage.value.get(props.page.page_number) ?? []).flatMap((veil) => {
    const rect = toPixelRect(veil.bbox, props.box.scale)
    return rect ? [{ rect: inflateRect(rect, pad.value), label: veil.label }] : []
  }),
)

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
  () => [props.live, pdfFailed.value] as const,
  () => {
    rasterReady.value = false
  },
)
</script>

<style scoped>
/* Everything here is drawn on the white PDF page, so its colors are the same
 * in both themes: amber from the highlight tokens, the rest written out. */
.scene-page {
  position: relative;
  flex: none;
  background: var(--page-bg);
  box-shadow: var(--shadow-page);
}
.scene-raster {
  position: absolute;
  inset: 0;
  opacity: 0;
  transition: opacity 180ms ease-out;
}
.scene-raster--ready {
  opacity: 1;
}
/* On a thumbnail the page steps back so the tinted blocks read first. */
.scene-page--map .scene-raster--ready {
  opacity: 0.5;
}
.scene-veil {
  position: absolute;
  z-index: 1;
  border-radius: 4px;
  background-color: rgba(250, 250, 250, 0.78);
  -webkit-backdrop-filter: blur(2px);
  backdrop-filter: blur(2px);
  pointer-events: none;
  animation: veil-in 220ms var(--ease-out);
}
.scene-veil-label {
  position: absolute;
  top: 4px;
  left: 6px;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--on-bright);
  color: var(--glass-text);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.4;
}
.block {
  position: absolute;
  box-sizing: border-box;
  margin: 0;
  padding: 0;
  border: 1.5px solid transparent;
  border-radius: 4px;
  background: transparent;
  cursor: pointer;
  transition:
    background-color 140ms ease,
    border-color 140ms ease,
    box-shadow 140ms ease;
}
.block:disabled {
  cursor: default;
}
.block:focus-visible {
  outline: 2px solid var(--chunk-highlight);
  outline-offset: 2px;
}
/* Every block outlined, on demand: a fine frame and a wash in the color of
 * its type, light enough to read the page through. */
.block--shown {
  border-color: color-mix(in srgb, var(--tint) 85%, transparent);
  background: color-mix(in srgb, var(--tint) 12%, transparent);
}
/* Hovered, or its station or row is: an amber tint. */
.block--hot:not(:disabled) {
  border-color: color-mix(in srgb, var(--chunk-highlight) 75%, transparent);
  background: color-mix(in srgb, var(--chunk-highlight) 16%, transparent);
}
/* Read just before or just after the block in focus: lit, more softly. */
.block--near {
  border-color: color-mix(in srgb, var(--chunk-highlight) 70%, transparent);
  background: color-mix(in srgb, var(--chunk-highlight) 10%, transparent);
}
/* The rank of the block in the reading order, worn on its top edge. */
.block-rank {
  position: absolute;
  top: -10px;
  left: 8px;
  z-index: 1;
  min-width: 18px;
  padding: 0 5px;
  border-radius: 999px;
  box-shadow: 0 1px 2px rgba(24, 24, 27, 0.18);
  line-height: 15px;
  text-align: center;
  pointer-events: none;
  animation: dot-in 140ms var(--ease-out);
}
.block-rank--focus {
  background: var(--chunk-highlight);
  color: var(--on-bright);
}
/* Read to answer a question: a fine amber frame and a light wash. */
.block--highlight {
  border-color: color-mix(in srgb, var(--chunk-highlight) 60%, transparent);
  background: color-mix(in srgb, var(--chunk-highlight) 9%, transparent);
}
/* Quoted, where the page cannot place the words: the whole block takes the
 * colour of the quote. */
.block--cited {
  border-color: var(--pen);
  background: color-mix(in srgb, var(--pen) 42%, transparent);
  mix-blend-mode: multiply;
}
/* A line of a quote, passed over with a highlighter: the ink is uneven at
 * both ends, lets the words show through, and is laid from left to right. */
.quote-stroke {
  position: absolute;
  border-radius: 6px 3px 5px 4px;
  background-image: linear-gradient(
    100deg,
    transparent 0.8%,
    var(--pen) 2.6%,
    color-mix(in srgb, var(--pen) 72%, transparent) 6%,
    color-mix(in srgb, var(--pen) 63%, transparent) 92%,
    var(--pen) 96.5%,
    transparent 99%
  );
  background-repeat: no-repeat;
  background-size: 100% 100%;
  mix-blend-mode: multiply;
  pointer-events: none;
  animation: quote-sweep 520ms calc(var(--i) * 140ms) var(--ease-out) backwards;
}
.quote-stroke--map {
  border-radius: 1px;
  background: var(--pen);
  animation: none;
}
/* The number of a quote, on a tab that sticks out of the page beside its
 * first line: in the margin, never over the text. */
.quote-flag {
  position: absolute;
  right: 100%;
  display: flex;
  width: 22px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 5px 0 0 5px;
  background: var(--pen);
  box-shadow: -1px 1px 2px rgba(24, 24, 27, 0.18);
  color: var(--pen-ink);
  font:
    700 12px/1 var(--font-mono),
    monospace;
  pointer-events: none;
  animation: flag-in 320ms 120ms var(--ease-out) backwards;
}
/* The layout score of a block, in the margin: a rail as tall as the block and
 * its score. Sure blocks stay quiet; a less sure one is dashed in amber, a
 * low one in red, here and
 * around the block. */
.conf-mark {
  position: absolute;
  right: 100%;
  display: flex;
  min-height: 6px;
  align-items: stretch;
  justify-content: flex-end;
  gap: 8px;
  margin: 0 10px 0 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font:
    12px/1 var(--font-mono),
    monospace;
  white-space: nowrap;
  cursor: pointer;
  animation: conf-mark-in 360ms var(--ease-out) backwards;
}
.conf-mark:disabled {
  cursor: default;
}
.conf-mark:focus-visible {
  outline: 2px solid var(--accent-text);
  outline-offset: 2px;
}
.conf-mark span {
  align-self: center;
}
.conf-mark i {
  display: block;
  width: 4px;
  flex: none;
  border-radius: 2px;
  background: var(--border-light);
}
/* A sliver of a block has no room for its number: the rail alone. */
.conf-mark--thin:not(.conf-mark--unsure, .conf-mark--low) span,
.conf-mark--bare span {
  display: none;
}
.conf-mark:hover,
.conf-mark:focus-visible {
  color: var(--text);
}
.conf-mark--unsure,
.conf-mark--low {
  --conf-tone: var(--page-unsure);
  color: var(--conf-tone);
  font-weight: 600;
}
.conf-mark--low {
  --conf-tone: var(--page-low);
}
.conf-mark--unsure i,
.conf-mark--low i {
  width: 6px;
  background: repeating-linear-gradient(0deg, var(--conf-tone) 0 4px, transparent 4px 7px);
}
.conf-mark--selected i {
  background: var(--conf-tone, var(--accent));
}
.block--unsure,
.block--low {
  outline: 1.5px dashed var(--page-unsure);
  outline-offset: 3px;
}
.block--low {
  outline: 2px dashed var(--page-low);
}
/* On a thumbnail, a page that reads less well wears a band along its foot. */
.conf-band {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 5px;
  pointer-events: none;
}
.conf-band--fair {
  background: repeating-linear-gradient(
    135deg,
    var(--page-fair-ink) 0 1.5px,
    var(--page-fair-paper) 1.5px 4px
  );
}
.conf-band--poor {
  background: var(--error);
}
@keyframes conf-mark-in {
  from {
    transform: translateX(6px);
    opacity: 0;
  }
}
/* Selected: a fine amber ring and a soft halo, no handles. */
.block--selected {
  border-style: solid;
  border-width: 2px;
  border-color: var(--chunk-highlight);
  background: color-mix(in srgb, var(--chunk-highlight) 18%, transparent);
  box-shadow: 0 0 0 4px var(--highlight-ring);
}
/* On a thumbnail, every block is tinted by its type. */
.scene-page--map .block {
  border-width: 1px;
  border-color: var(--tint);
  border-radius: 2px;
  background: color-mix(in srgb, var(--tint) 30%, transparent);
}
/* What Ask read or quoted still shows on a thumbnail. */
.scene-page--map .block--highlight {
  border-color: var(--chunk-highlight);
  background: color-mix(in srgb, var(--chunk-highlight) 30%, transparent);
}
.scene-page--map .block--cited {
  border-color: var(--pen);
  background: color-mix(in srgb, var(--pen) 60%, transparent);
}
.scene-page--map .block--selected,
.scene-page--map .block--hot {
  border-color: var(--chunk-highlight);
  background: color-mix(in srgb, var(--chunk-highlight) 35%, transparent);
  box-shadow: none;
}
.edit-dot {
  position: absolute;
  top: -5px;
  right: -5px;
  width: 10px;
  height: 10px;
  box-sizing: border-box;
  border: 2px solid var(--page-bg);
  border-radius: 50%;
  background: var(--chunk-highlight);
  animation: dot-in 200ms var(--ease-out);
}
.scene-page--map .edit-dot {
  top: -4px;
  right: -4px;
  width: 8px;
  height: 8px;
  border-width: 1.5px;
}
@keyframes quote-sweep {
  from {
    background-size: 0% 100%;
  }
  to {
    background-size: 100% 100%;
  }
}
@keyframes flag-in {
  from {
    opacity: 0;
    transform: translateX(10px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}
@keyframes veil-in {
  from {
    opacity: 0;
    -webkit-backdrop-filter: blur(0);
    backdrop-filter: blur(0);
  }
}
@keyframes dot-in {
  from {
    transform: scale(0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .scene-raster,
  .block {
    transition: none;
  }
  .scene-veil,
  .edit-dot,
  .block-rank,
  .quote-stroke,
  .quote-flag,
  .conf-mark {
    animation: none;
  }
}
</style>
