<template>
  <!-- The whole clipping unfolds its page; its head is the button a keyboard reaches. -->
  <article
    class="clip"
    :class="{ 'clip--uncertain': uncertain, 'clip--lit': lit }"
    :style="documentPenStyle(citation.label)"
    :data-n="citation.n"
    :data-certainty="citation.certainty.level"
    data-e2e="chat-clip"
    @click="emit('open')"
    @mouseenter="emit('point', true)"
    @mouseleave="emit('point', false)"
    @focusin="emit('point', true)"
    @focusout="emit('point', false)"
  >
    <button
      type="button"
      class="clip-head"
      :aria-label="t('chat.clip.unfold', { n: citation.n })"
      :title="t('chat.clip.unfold', { n: citation.n })"
      data-e2e="chat-clip-open"
    >
      <span class="ui-mono clip-n"
        >{{ citation.n }}<span v-if="uncertain" aria-hidden="true">?</span></span
      >
      <span class="clip-where" :title="where" data-e2e="chat-clip-where">{{ where }}</span>
      <span class="clip-state">{{ t(uncertain ? 'chat.clip.uncertain' : 'chat.clip.solid') }}</span>
    </button>

    <!-- The piece of page the words were read on, the words passed over with the pen. -->
    <div v-if="pictured" class="clip-paper" data-e2e="chat-clip-image">
      <div class="clip-sheet" :style="sheetStyle">
        <img
          :src="getPreviewUrl(citation.documentId, page!, CLIP_DPI)"
          alt=""
          loading="lazy"
          decoding="async"
          @load="onLoad"
          @error="failed = true"
        />
        <span
          v-for="(stroke, index) in strokes"
          :key="index"
          class="clip-stroke"
          :style="strokeStyle(stroke)"
        />
      </div>
    </div>
    <p v-else-if="gone || failed" class="clip-none" data-e2e="chat-clip-no-image">
      {{ t(gone ? 'chat.clip.noImage' : 'chat.clip.imageFailed') }}
    </p>

    <!-- The document's sentence; in it, the words the model pointed with, under the pen. -->
    <blockquote class="clip-quote" data-e2e="chat-clip-quote">
      {{ quote.before
      }}<mark
        v-if="quote.pointed"
        class="clip-pointed"
        :title="t('chat.clip.pointed')"
        data-e2e="chat-clip-pointed"
        >{{ quote.pointed }}</mark
      >{{ quote.after }}
    </blockquote>

    <dl class="clip-proof">
      <div
        v-for="link in links"
        :key="link.name"
        class="clip-link"
        :class="`clip-link--${link.line.tone}`"
        :data-status="link.line.status"
        :data-e2e="`chat-proof-${link.name}`"
      >
        <dt>{{ t(`chat.proof.link.${link.name}`) }}</dt>
        <dd>{{ t(link.line.key, link.line.params) }}</dd>
      </div>
      <!-- What became of the document since, and looking for the passage again in it. -->
      <div
        v-if="anchor"
        class="clip-link"
        :class="`clip-link--${anchor.tone}`"
        :data-state="citation.anchorState.state"
        :data-status="anchor.status"
        data-e2e="chat-anchor"
      >
        <dt>{{ t('chat.proof.link.anchor') }}</dt>
        <dd>
          {{ t(anchor.key, anchor.params) }}
          <button
            v-if="recheckable"
            type="button"
            class="clip-recheck"
            :disabled="rechecking"
            :title="t('chat.recheck.title')"
            data-e2e="chat-recheck"
            @click.stop="emit('recheck')"
          >
            {{ t(rechecking ? 'chat.recheck.running' : 'chat.recheck.run') }}
          </button>
        </dd>
      </div>
    </dl>

    <ul v-if="citation.certainty.reasons.length" class="clip-reasons">
      <li
        v-for="reason in citation.certainty.reasons"
        :key="reason"
        :data-reason="reason"
        data-e2e="chat-reason"
      >
        {{ t(reasonLabel(reason)) }}
      </li>
    </ul>
  </article>
</template>

<script setup lang="ts">
/**
 * One citation, as a clipping: the piece of page it was read on, the
 * document's own sentence with the words the model pointed with marked in
 * it, where it comes from, and one line per link of its
 * proof — the passage, its relation to the sentence, the extraction under
 * it — with why it is to check when it is. A citation whose document is gone
 * keeps its sentence and its title, without an image. When its document was
 * edited or analysed again since, the clipping says so and offers to look
 * for the passage again; what it shows stays what its turn read.
 */
import { computed, ref } from 'vue'
import { getPreviewUrl } from '@/features/document'
import { useI18n } from '@/shared/i18n'
import { canRecheck } from '../anchorModel'
import type { ChatCitation } from '../citationTypes'
import { documentPenStyle } from '../colours'
import {
  CLIP_DPI,
  SHEET_WIDTH,
  clipPage,
  clipRegion,
  clipStrokes,
  cutQuote,
  placeSheet,
  type Region,
} from '../pageBinding'
import {
  anchorLine,
  extractionLine,
  isGone,
  passageLine,
  reasonLabel,
  relationLine,
} from '../proofLabels'

const props = defineProps<{
  citation: ChatCitation
  /** Pointed at, here or on its mark in the answer or on its staff. */
  lit: boolean
  /** The passages of its turn are being looked for again. */
  rechecking: boolean
}>()
const emit = defineEmits<{ open: []; point: [on: boolean]; recheck: [] }>()
const { t } = useI18n()

const failed = ref(false)
/** The size of the page image, once loaded: what places a block that has no mark. */
const natural = ref<{ width: number; height: number } | null>(null)

const uncertain = computed(() => props.citation.certainty.level === 'uncertain')
const gone = computed(() => isGone(props.citation))
const page = computed(() => clipPage(props.citation))
const pictured = computed(() => !gone.value && !failed.value && page.value !== null)
const strokes = computed(() => clipStrokes(props.citation))
const quote = computed(() => cutQuote(props.citation))
const where = computed(() => {
  const { label, sectionTitle } = props.citation
  const at = page.value === null ? '' : ` · ${t('chat.page', { n: page.value })}`
  return `${label} · ${sectionTitle}${at}`
})
const links = computed(() => [
  { name: 'passage', line: passageLine(props.citation) },
  { name: 'relation', line: relationLine(props.citation) },
  { name: 'extraction', line: extractionLine(props.citation) },
])
const anchor = computed(() => anchorLine(props.citation))
const recheckable = computed(() => canRecheck(props.citation))

const sheetStyle = computed(() => {
  const { left, centre } = placeSheet(clipRegion(props.citation, natural.value))
  return {
    width: `${SHEET_WIDTH}px`,
    left: `${-left * SHEET_WIDTH}px`,
    // Up by a share of its own height: the middle of what is framed meets the middle of the frame.
    transform: `translateY(${-centre * 100}%)`,
  }
})

function strokeStyle([left, top, right, bottom]: Region): Record<string, string> {
  return {
    left: `${left * 100}%`,
    top: `${top * 100}%`,
    width: `${(right - left) * 100}%`,
    height: `${(bottom - top) * 100}%`,
  }
}

function onLoad(event: Event): void {
  const image = event.target as HTMLImageElement
  natural.value = { width: image.naturalWidth, height: image.naturalHeight }
}
</script>

<style scoped>
.clip {
  display: flex;
  /* It hides what overflows its corners, so nothing may squeeze it: it keeps its height. */
  flex: none;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-md);
  cursor: pointer;
  transition:
    border-color var(--transition),
    transform 160ms var(--ease-out);
  animation: clip-in 420ms var(--ease-out) backwards;
}
.clip:hover,
.clip--lit {
  border-color: color-mix(in srgb, var(--pen) 55%, var(--pen-ink));
  transform: translateX(-3px);
}
.clip--uncertain {
  border-style: dashed;
  border-color: var(--warning);
}
.clip-head {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 7px;
  padding: 6px 10px;
  border: 0;
  background: color-mix(in srgb, var(--pen) 34%, var(--bg-surface));
  color: var(--text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.clip-head:focus-visible {
  outline: none;
  box-shadow: inset var(--focus-ring);
}
.clip-n {
  display: inline-flex;
  min-width: 18px;
  height: 18px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  background: var(--pen);
  color: var(--pen-ink);
  font-size: 11px;
  font-weight: 700;
}
.clip--uncertain .clip-n {
  padding: 0 4px;
  border: 1px dashed var(--warning);
  background: var(--bg-surface);
  color: var(--warning);
}
.clip-where {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.clip-state {
  flex: none;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 600;
}
.clip--uncertain .clip-state {
  color: var(--warning);
}
/* A window on the page: the sheet behind it is moved until the words show. */
.clip-paper {
  position: relative;
  height: 84px;
  overflow: hidden;
  border-bottom: 1px solid var(--border);
  background: var(--page-bg);
}
.clip-sheet {
  position: absolute;
  top: 50%;
}
.clip-sheet img {
  display: block;
  width: 100%;
  height: auto;
}
.clip-stroke {
  position: absolute;
  border-radius: 3px;
  background: var(--pen);
  mix-blend-mode: multiply;
  opacity: 0.85;
}
.clip-none {
  margin: 0;
  padding: 8px 10px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.4;
}
/* The document's own sentence. */
.clip-quote {
  margin: 0;
  padding: 9px 10px 8px;
  color: var(--text);
  font:
    400 13.5px/1.5 'Source Serif 4',
    'Iowan Old Style',
    Georgia,
    serif;
}
/* The same pen as on the page above: these are the words it passes over. */
.clip-pointed {
  border-radius: 2px;
  background: color-mix(in srgb, var(--pen) 55%, transparent);
  color: inherit;
  box-decoration-break: clone;
  -webkit-box-decoration-break: clone;
}
.clip-proof {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin: 0;
  padding: 0 10px 9px;
  font-size: 11.5px;
  line-height: 1.4;
}
.clip-link {
  display: flex;
  gap: 8px;
}
.clip-link dt {
  width: 62px;
  flex: none;
  color: var(--text-muted);
  font:
    600 10px/1.6 var(--font-mono),
    monospace;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.clip-link dd {
  min-width: 0;
  margin: 0;
  color: var(--text-secondary);
}
/* A doubt is said in words and set in the warning ink; a human's check in the success one. */
.clip-link--doubt dd {
  color: var(--warning);
  font-weight: 600;
}
.clip-link--good dd {
  color: var(--success);
  font-weight: 600;
}
.clip-recheck {
  margin-left: 6px;
  padding: 0 7px;
  border: 1px solid var(--border-strong, var(--border));
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  color: var(--text);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.clip-recheck:hover:not(:disabled) {
  background: var(--bg-elevated);
}
.clip-recheck:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.clip-recheck:disabled {
  color: var(--text-muted);
  cursor: progress;
}
.clip-reasons {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 0;
  padding: 0 10px 10px;
  list-style: none;
}
.clip-reasons li {
  padding: 1px 7px;
  border: 1px dashed var(--warning);
  border-radius: var(--radius-pill);
  background: var(--warning-muted);
  color: color-mix(in srgb, var(--warning) 82%, var(--text));
  font-size: 11px;
  font-weight: 600;
}
@keyframes clip-in {
  from {
    opacity: 0;
    transform: translateX(22px) rotate(1deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .clip {
    transition: none;
    animation: none;
  }
  .clip:hover,
  .clip--lit {
    transform: none;
  }
}
</style>
