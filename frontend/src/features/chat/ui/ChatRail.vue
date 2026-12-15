<template>
  <aside
    class="rail"
    :class="{ 'rail--compact': compact }"
    :aria-label="t('chat.rail.label')"
    data-e2e="chat-rail"
  >
    <slot name="conversations" />
    <ChatPerimeterMenu
      :current="perimeter"
      :disabled="locked"
      variant="echo"
      @choose="(choice) => emit('choose', choice)"
    />

    <p class="rail-hint" data-e2e="chat-rail-hint">{{ hint }}</p>

    <ol v-if="rail" class="staffs">
      <ChatStaff
        v-for="staff in rail.kept"
        :key="staff.document.documentId"
        :staff="staff"
        :focus="focus"
        :live="live"
        :level="level"
        @cite="(n) => emit('cite', n)"
        @point="(n) => emit('point', n)"
      />
      <li v-if="rail.setAside.length" class="aside">
        <button
          type="button"
          class="aside-toggle"
          :aria-expanded="asideOpen"
          data-e2e="chat-set-aside"
          :data-count="rail.setAside.length"
          @click="asideOpen = !asideOpen"
        >
          {{ plural('chat.rail.setAside', rail.setAside.length) }}
          <svg class="ui-icon ui-icon--13 aside-chev" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 9l6 6 6-6" />
          </svg>
        </button>
        <ol v-if="asideOpen" class="aside-list">
          <ChatStaff
            v-for="staff in rail.setAside"
            :key="staff.document.documentId"
            :staff="staff"
            :focus="null"
            :live="live"
            :level="level"
          />
        </ol>
      </li>
      <li
        v-if="rail.notShown > 0"
        class="rail-line"
        :data-count="rail.notShown"
        data-e2e="chat-not-shown"
      >
        {{ plural('chat.rail.notShown', rail.notShown) }}
      </li>
      <li
        v-for="skipped in rail.skipped"
        :key="skipped.documentId"
        class="rail-line"
        :data-reason="skipped.reason"
        data-e2e="chat-skipped"
      >
        <b>{{ skipped.title }}</b> · {{ t(`chat.skipped.${skipped.reason}`) }}
      </li>
    </ol>
    <div v-else class="staffs" />

    <!-- Every colour and shape of the rail, named. -->
    <ul class="rail-key" :aria-label="t('chat.key.label')" data-e2e="chat-rail-key">
      <li><i class="key-bar" />{{ t('chat.key.section') }}</li>
      <li><i class="key-bar key-bar--offered" />{{ t('chat.key.offered') }}</li>
      <li><i class="key-bar" :style="{ background: READ_KEY }" />{{ t('chat.key.read') }}</li>
      <li><i class="key-line" />{{ t('chat.key.order') }}</li>
      <li><b class="key-cite">1</b>{{ t('chat.key.solid') }}</li>
      <li><b class="key-cite key-cite--uncertain">2?</b>{{ t('chat.key.uncertain') }}</li>
    </ul>
  </aside>
</template>

<script setup lang="ts">
/**
 * The rail: the perimeter, said again, then the result of one turn as a
 * score, one staff per document read. The conversations sit above, in a
 * slot the page fills.
 */
import { computed, ref } from 'vue'
import { useI18n } from '@/shared/i18n'
import { penOfDocument } from '../colours'
import { sameSaid } from '../perimeter'
import { useChatWords } from '../words'
import { buildStaffs } from '../railModel'
import type { ChatTurn, PerimeterChoice } from '../types'
import ChatPerimeterMenu from './ChatPerimeterMenu.vue'
import ChatStaff from './ChatStaff.vue'

const props = defineProps<{
  /** What the next question is asked over. */
  perimeter: PerimeterChoice
  /** The turn whose result is shown; null before any question. */
  turn: ChatTurn | null
  /** A turn runs: the perimeter cannot change. */
  locked: boolean
  /** The citation in focus, when it is one of the turn shown. */
  focus: number | null
  /** A page is unfolded beside the answer: the rail makes room for it. */
  compact: boolean
}>()
const emit = defineEmits<{
  choose: [choice: PerimeterChoice]
  cite: [n: number]
  point: [n: number | null]
}>()

/** "Read" in the key: the colours of the first three documents, since each has its own. */
const READ_KEY = `linear-gradient(90deg, ${['D1', 'D2', 'D3']
  .map((label, index) => `${penOfDocument(label).color} ${index * 33.4}% ${(index + 1) * 33.4}%`)
  .join(', ')})`

const { t } = useI18n()
const { count, name, plural } = useChatWords()
/** The documents the ranking set aside are folded under one row. */
const asideOpen = ref(false)

const rail = computed(() => (props.turn ? buildStaffs(props.turn) : null))
const live = computed(() => props.turn?.status === 'running')
const level = computed(() => props.turn?.level ?? 'find')

const hint = computed(() => {
  const turn = props.turn
  if (!turn || !rail.value) return t('chat.rail.before')
  if (turn.confidence === null) return t('chat.rail.ranking')
  const said = { kind: props.perimeter.perimeter.kind, label: props.perimeter.label }
  const kept = rail.value.kept.length
  const read = plural('chat.rail.read', kept, { read: count(kept), size: turn.perimeter.size })
  if (sameSaid(turn.perimeter, said)) return read
  // The turn shown searched somewhere else than where the next question will.
  return t('chat.rail.readElsewhere', {
    read,
    perimeter: name(turn.perimeter.kind, turn.perimeter.label),
  })
})
</script>

<style scoped>
.rail {
  display: flex;
  width: clamp(304px, 27vw, 360px);
  min-height: 0;
  flex: none;
  flex-direction: column;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
}
/* A page is unfolded: the rail narrows to leave the answer its measure, and
   gives way altogether where the three would not fit (see ChatPage). */
.rail--compact {
  width: 248px;
}
@container chat (max-width: 1339px) {
  .rail--compact {
    display: none;
  }
}
.rail-hint {
  flex: none;
  margin: 0;
  padding: 10px 16px 6px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.4;
}
.staffs {
  min-height: 0;
  flex: 1;
  margin: 0;
  padding: 0 8px 8px;
  overflow-x: hidden;
  overflow-y: auto;
  list-style: none;
}
.aside {
  margin-top: 6px;
  border-top: 1px solid var(--border);
}
/* The rest of what the ranking listed, folded into one row: the whole row unfolds it. */
.aside-toggle {
  display: flex;
  width: 100%;
  min-height: 34px;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
  border: 0;
  border-radius: 0 0 var(--radius) var(--radius);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
}
.aside-toggle:hover {
  background: var(--bg-elevated);
  color: var(--text);
}
.aside-toggle:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.aside-chev {
  margin-left: auto;
  transition: transform 180ms var(--ease-out);
}
.aside-toggle[aria-expanded='true'] .aside-chev {
  transform: rotate(180deg);
}
.aside-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.rail-line {
  padding: 6px 8px 2px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.4;
}
.rail-line b {
  color: var(--text-secondary);
  font-weight: 600;
}
.rail-key {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  margin: 0;
  padding: 9px 16px 10px;
  border-top: 1px solid var(--border);
  color: var(--text-muted);
  font-size: 11px;
  list-style: none;
}
.rail-key li {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.key-bar {
  width: 9px;
  height: 9px;
  flex: none;
  border-radius: 2px;
  background: var(--border-light);
}
.key-bar--offered {
  background: var(--text-muted);
}
html.light .key-bar--offered {
  background: var(--text-faint);
}
.key-line {
  width: 14px;
  height: 2.5px;
  border-radius: 99px;
  background: var(--chunk-highlight);
}
.key-cite {
  display: inline-flex;
  min-width: 14px;
  height: 14px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: var(--text-muted);
  color: var(--bg-surface);
  font:
    700 9px/1 var(--font-mono),
    monospace;
}
.key-cite--uncertain {
  padding: 0 3px;
  border: 1px dashed var(--warning);
  background: transparent;
  color: var(--warning);
}
@media (prefers-reduced-motion: reduce) {
  .aside-chev {
    transition: none;
  }
}
</style>
