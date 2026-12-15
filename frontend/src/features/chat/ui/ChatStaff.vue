<template>
  <li
    class="staff"
    :class="{
      'staff--aside': !staff.document.kept,
      'staff--above': staff.line.above,
      'staff--below': staff.line.below,
    }"
    :style="{ ...pen, '--slots': slots }"
    :data-label="staff.document.label"
    :data-kept="staff.document.kept"
    :data-reason="staff.document.reason ?? undefined"
    data-e2e="chat-staff"
  >
    <div class="staff-top">
      <span class="doc-mark ui-mono">{{ staff.document.label }}</span>
      <span class="staff-title" :title="titleHint">{{ staff.document.title }}</span>
      <span v-if="staff.document.reason === 'previous'" class="staff-state">
        {{ t('chat.staff.previous') }}
      </span>
      <span class="ui-mono staff-score" :title="t('chat.staff.score')">{{ score }}</span>
    </div>

    <div class="bars" :aria-label="barsLabel" role="img">
      <span
        v-for="(bar, index) in staff.bars"
        :key="index"
        class="bar"
        :class="[`bar--${bar.state}`, { 'bar--hot': index === hotBar }]"
        :style="{ height: `${Math.round(bar.height * 100)}%` }"
        :data-position="bar.position"
        :data-read="bar.state === 'read'"
        data-e2e="chat-bar"
      />
      <!-- The reading line: down from the mark, then under the staff to the last section read. -->
      <span v-if="staff.line.run !== null" class="run" :style="{ '--at': staff.line.run }" />
      <span
        v-for="read in staff.reads"
        :key="read.ref"
        class="stop"
        :style="{ '--at': read.bar }"
      />
    </div>
    <!-- Each citation on the section it was taken from. Outside the picture of
         the bars, so each stays a button of its own. -->
    <div v-if="staff.cites.length" class="cites">
      <button
        v-for="cite in staff.cites"
        :key="cite.n"
        type="button"
        class="cite"
        :class="{
          'cite--uncertain': cite.certainty === 'uncertain',
          'cite--focus': cite.n === focus,
        }"
        :style="{ '--at': cite.bar, '--slot': cite.slot }"
        :aria-label="
          t(cite.certainty === 'uncertain' ? 'chat.cite.uncertain' : 'chat.cite.solid', {
            n: cite.n,
            doc: staff.document.label,
          })
        "
        :aria-pressed="cite.n === focus"
        :data-n="cite.n"
        :data-certainty="cite.certainty"
        data-e2e="chat-staff-cite"
        @click="emit('cite', cite.n)"
        @mouseenter="emit('point', cite.n)"
        @mouseleave="emit('point', null)"
        @focus="emit('point', cite.n)"
        @blur="emit('point', null)"
      >
        {{ cite.n }}<span v-if="cite.certainty === 'uncertain'" aria-hidden="true">?</span>
      </button>
    </div>

    <ol v-if="staff.reads.length" class="reads">
      <li v-for="read in staff.reads" :key="read.ref">
        <button
          type="button"
          class="read-row"
          :class="{ 'read-row--hot': focus !== null && read.cites.includes(focus) }"
          :aria-expanded="read.cites.length ? undefined : opened === read.ref"
          :data-ref="read.ref"
          data-e2e="chat-read"
          @click="openRead(read)"
        >
          <span class="read-title">{{ read.title }}</span>
          <span class="ui-mono read-meta">
            {{ metaOf(read) }}
            <template v-if="read.uncertain">
              · <b>{{ t('chat.staff.toCheck', { n: read.uncertain }) }}</b>
            </template>
          </span>
        </button>
        <p v-if="opened === read.ref" class="read-note">
          {{ read.snippet || t('chat.staff.readOnly') }}
        </p>
      </li>
    </ol>
  </li>
</template>

<script setup lang="ts">
/**
 * One document of a turn, as a staff: its mark (its colour for the whole
 * conversation), its title, one bar per section, the citations on the
 * sections they come from, and the sections read, in the order opened.
 */
import { computed, ref } from 'vue'
import { useI18n } from '@/shared/i18n'
import { documentPenStyle } from '../colours'
import type { Staff, StaffRead } from '../railModel'
import type { ChatLevel } from '../types'
import { useChatWords } from '../words'

/** A short document keeps bars a finger can tell apart: never drawn as if it had fewer slots. */
const MIN_SLOTS = 12

const props = defineProps<{
  staff: Staff
  /** The citation in focus, when it is one of this turn. */
  focus: number | null
  /** The turn still runs: a section read may yet be cited. */
  live: boolean
  /** Whether a model answers the turn: only then is a section cited or not. */
  level: ChatLevel
}>()
const emit = defineEmits<{ cite: [n: number]; point: [n: number | null] }>()
const { t } = useI18n()
const { plural } = useChatWords()

/** The section whose note is unfolded: what the ranking saw of it. */
const opened = ref<string | null>(null)

const pen = computed(() =>
  props.staff.document.kept ? documentPenStyle(props.staff.document.label) : {},
)
const slots = computed(() => Math.max(props.staff.bars.length, MIN_SLOTS))
const score = computed(() => props.staff.document.score.toFixed(2))
const hotBar = computed(() => props.staff.cites.find((cite) => cite.n === props.focus)?.bar ?? null)
const titleHint = computed(() => {
  const { title, pageCount, sectionCount } = props.staff.document
  const pages = pageCount === null ? '' : ` · ${t('library.pages', { n: pageCount })}`
  return `${title}${pages} · ${plural('chat.sections', sectionCount)}`
})
const barsLabel = computed(() =>
  t('chat.staff.bars', {
    read: props.staff.reads.length,
    total: props.staff.document.sectionCount,
  }),
)

function pagesOf(read: StaffRead): string {
  return read.pageEnd > read.pageStart
    ? t('chat.pages', { from: read.pageStart, to: read.pageEnd })
    : t('chat.page', { n: read.pageStart })
}

/** Where a section read is, and how much the answer cites of it. */
function metaOf(read: StaffRead): string {
  if (props.level === 'find') return pagesOf(read)
  const cited =
    !read.cites.length && props.live
      ? t('chat.staff.read')
      : plural('chat.citations', read.cites.length)
  return `${pagesOf(read)} · ${cited}`
}

/** A section that is cited goes to its first citation; another unfolds what was read of it. */
function openRead(read: StaffRead): void {
  if (read.cites.length) emit('cite', read.cites[0])
  else opened.value = opened.value === read.ref ? null : read.ref
}
</script>

<style scoped>
.staff {
  /* The mark column, and where the bars start after it. */
  --mark: 30px;
  --lead: 38px;
  /* One bar, and the middle of the bar numbered --at. */
  --bar: calc((100% - (var(--slots) - 1) * 1px) / var(--slots));
  --line: var(--chunk-highlight);

  position: relative;
  padding: 6px 8px 8px;
  list-style: none;
}
.staff--aside {
  opacity: 0.66;
}
/* The reading line passes down the marks, from the first document read to the last. */
.staff--above::before,
.staff--below::after {
  position: absolute;
  left: calc(8px + var(--mark) / 2 - 1px);
  width: 2px;
  background: var(--line);
  content: '';
}
.staff--above::before {
  top: 0;
  height: 16px;
}
.staff--below::after {
  top: 16px;
  bottom: 0;
}
.staff-top {
  position: relative;
  z-index: 2;
  display: flex;
  height: 20px;
  align-items: center;
  gap: 8px;
}
/* The mark of the document: its label on its colour, the key of every span and number in its hue. */
.doc-mark {
  display: flex;
  width: var(--mark);
  height: 20px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  border: 1.5px solid var(--pen, var(--border-light));
  border-radius: 10px;
  background: var(--pen, var(--bg-surface));
  box-shadow: 0 0 0 2px var(--bg-surface);
  color: var(--pen-ink, var(--text-muted));
  font-size: 11px;
  font-weight: 600;
}
.staff-title {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.staff-state {
  flex: none;
  color: var(--accent-text);
  font:
    600 10px/1 var(--font-mono),
    monospace;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.staff-score {
  flex: none;
  min-width: 30px;
  color: var(--text-muted);
  font-size: 11px;
  text-align: right;
}
.bars {
  position: relative;
  display: flex;
  height: 16px;
  align-items: flex-end;
  gap: 1px;
  margin: 17px 0 0 var(--lead);
}
.bar {
  flex: 0 0 var(--bar);
  min-width: 1px;
  border-radius: 1.5px;
  background: var(--border-light);
  transform-origin: bottom;
  transition: background-color 260ms ease;
}
html.light .bar {
  background: var(--border);
}
.bar--offered {
  background: var(--text-muted);
}
html.light .bar--offered {
  background: var(--text-faint);
}
.bar--read {
  background: var(--pen);
  animation: bar-pop 420ms var(--ease-out) backwards;
}
html.light .bar--read {
  background: color-mix(in srgb, var(--pen) 55%, var(--pen-ink));
}
.bar--hot {
  outline: 2px solid var(--text);
  outline-offset: 1px;
}
.run {
  position: absolute;
  z-index: 1;
  top: -27px;
  bottom: -7px;
  left: calc(-1 * var(--lead) + var(--mark) / 2 - 1px);
  width: calc(
    var(--lead) - var(--mark) / 2 + 1px + var(--at) * (var(--bar) + 1px) + var(--bar) / 2
  );
  box-sizing: border-box;
  border-bottom: 2px solid var(--line);
  border-left: 2px solid var(--line);
  border-bottom-left-radius: 6px;
  pointer-events: none;
  transition: width 620ms var(--ease-out);
}
/* A stop of the line under each section read. */
.stop {
  position: absolute;
  z-index: 2;
  bottom: -10px;
  left: calc(var(--at) * (var(--bar) + 1px) + var(--bar) / 2 - 4px);
  width: 8px;
  height: 8px;
  box-sizing: border-box;
  border: 2px solid var(--line);
  border-radius: 50%;
  background: var(--bg-surface);
  pointer-events: none;
}
.cites {
  position: absolute;
  top: 30px;
  right: 8px;
  left: calc(8px + var(--lead));
  height: 14px;
}
/* A citation on its section: filled when solid; dashed, hollow, with a question mark when to check. */
.cite {
  position: absolute;
  z-index: 3;
  left: calc(var(--at) * (var(--bar) + 1px) + var(--bar) / 2 + var(--slot) * 17px);
  display: inline-flex;
  min-width: 14px;
  height: 14px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  padding: 0 2px;
  border: 0;
  border-radius: 7px;
  background: var(--pen);
  box-shadow: 0 0 0 1.5px var(--bg-surface);
  color: var(--pen-ink);
  font:
    700 9px/1 var(--font-mono),
    monospace;
  cursor: pointer;
  transform: translateX(-50%);
  transition: transform 120ms var(--ease-out);
  animation: cite-in 260ms var(--ease-out) backwards;
}
.cite--uncertain {
  border: 1px dashed var(--warning);
  background: var(--bg-surface);
  color: var(--warning);
}
.cite:hover,
.cite--focus {
  z-index: 4;
  transform: translateX(-50%) scale(1.3);
}
.cite:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.reads {
  margin: 0;
  padding: 16px 0 0;
  list-style: none;
}
.read-row {
  display: flex;
  width: 100%;
  min-height: 24px;
  box-sizing: border-box;
  flex-direction: column;
  gap: 1px;
  padding: 3px 8px 4px var(--lead);
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--transition);
  animation: read-in 320ms var(--ease-out) backwards;
}
.read-row:hover,
.read-row--hot {
  background: var(--bg-elevated);
}
.read-row:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.read-title {
  overflow: hidden;
  font-size: 12px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.read-meta {
  color: var(--text-muted);
  font-size: 11px;
}
.read-meta b {
  color: var(--warning);
  font-weight: 600;
}
.read-note {
  margin: 0 8px 4px var(--lead);
  padding: 6px 9px;
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.4;
}
@keyframes bar-pop {
  0% {
    background: var(--border-light);
    transform: scaleY(0.55);
  }
  60% {
    transform: scaleY(1.18);
  }
  100% {
    transform: scaleY(1);
  }
}
@keyframes cite-in {
  from {
    opacity: 0;
    transform: translateX(-50%) scale(0.4);
  }
}
@keyframes read-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .bar,
  .run,
  .cite,
  .read-row {
    transition: none;
    animation: none;
  }
}
</style>
