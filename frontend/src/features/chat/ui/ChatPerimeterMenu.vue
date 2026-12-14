<template>
  <div ref="root" class="peri" :class="`peri--${variant}`" @keydown="onKeydown">
    <button
      ref="opener"
      type="button"
      class="peri-btn"
      :class="{ 'peri-btn--echo': variant === 'echo' }"
      :disabled="disabled"
      :title="disabled ? t('chat.perimeter.locked') : t('chat.perimeter.change')"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :data-kind="current.perimeter.kind"
      :data-size="current.size ?? undefined"
      :data-e2e="variant === 'echo' ? 'chat-perimeter-echo' : 'chat-perimeter-menu'"
      @click="open ? close(false) : show()"
    >
      <span class="peri-lab" :class="{ 'ui-section-title': variant === 'echo' }">
        {{ variant === 'echo' ? t('chat.perimeter.title') : t('chat.perimeter.lead') }}
      </span>
      <span class="peri-val">{{ say(current.perimeter.kind, current.label, current.size) }}</span>
      <svg class="ui-icon ui-icon--12 peri-chev" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M6 9l6 6 6-6" />
      </svg>
    </button>

    <div v-if="open" class="peri-menu ui-menu ui-pop">
      <label class="ui-search peri-search">
        <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="11" cy="11" r="6" />
          <path d="m16 16 4 4" />
        </svg>
        <input
          ref="search"
          v-model="typed"
          type="search"
          role="combobox"
          autocomplete="off"
          aria-expanded="true"
          :aria-controls="listId"
          :aria-activedescendant="rows[at] ? optionId(at) : undefined"
          :placeholder="t('chat.perimeter.search')"
          :aria-label="t('chat.perimeter.search')"
          data-e2e="chat-perimeter-search"
        />
      </label>
      <ol :id="listId" class="peri-list" role="listbox" :aria-label="t('chat.perimeter.title')">
        <template v-for="(row, index) in rows" :key="row.id">
          <li v-if="headOf(index)" class="peri-head" role="presentation">{{ headOf(index) }}</li>
          <li role="presentation">
            <button
              :id="optionId(index)"
              type="button"
              class="ui-menu__item peri-row"
              :class="{ 'peri-row--current': row.current, 'peri-row--tag': row.group === 'tag' }"
              role="option"
              tabindex="-1"
              :aria-selected="index === at"
              :title="nameOf(row)"
              :data-e2e="HOOKS[row.group]"
              :data-tag="row.group === 'tag' ? row.choice.label : undefined"
              :data-doc="row.choice.perimeter.documentId ?? undefined"
              @click="choose(row)"
              @mousemove="at = index"
            >
              <CheckIcon class="peri-check" />
              <span class="peri-name">{{ nameOf(row) }}</span>
              <span class="ui-mono peri-count">{{ countOf(row) }}</span>
            </button>
          </li>
        </template>
        <li v-if="note" class="peri-note" role="presentation">{{ note }}</li>
      </ol>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The perimeter of the conversation, as a sentence that opens one small
 * menu: the whole library, a tag, or a document, found by typing. One click
 * chooses. The menu hangs from the sentence that opened it, above it under
 * the composer and below it at the top of the rail.
 */
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { useI18n } from '@/shared/i18n'
import { CheckIcon } from '@/shared/ui/icons'
import { fetchPerimeters } from '../api'
import { buildMenuRows, type MenuRow } from '../perimeter'
import { useChatWords } from '../words'
import type { PerimeterChoice, PerimeterOffer } from '../types'

const props = defineProps<{
  current: PerimeterChoice
  /** A turn runs: the perimeter cannot change under it. */
  disabled: boolean
  /** `sentence`: under the composer. `echo`: the same, said again at the top of the rail. */
  variant: 'sentence' | 'echo'
}>()
const emit = defineEmits<{ choose: [choice: PerimeterChoice] }>()

const HOOKS: Record<MenuRow['group'], string> = {
  library: 'chat-perimeter-library',
  tag: 'chat-perimeter-tag',
  document: 'chat-perimeter-doc',
}
/** How long the typing rests before the server is asked. */
const DEBOUNCE_MS = 180

const { t } = useI18n()
const { count, say } = useChatWords()
const listId = useId()
const root = ref<HTMLElement | null>(null)
const opener = ref<HTMLButtonElement | null>(null)
const search = ref<HTMLInputElement | null>(null)
const open = ref(false)
const typed = ref('')
const at = ref(0)
const offer = ref<PerimeterOffer | null>(null)
const failed = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let pending: AbortController | null = null

const rows = computed(() =>
  offer.value
    ? buildMenuRows(offer.value, typed.value, t('chat.perimeter.library'), props.current.perimeter)
    : [],
)
const note = computed(() => {
  if (failed.value) return t('chat.perimeter.failed')
  if (!offer.value) return t('chat.perimeter.loading')
  if (!rows.value.length) return t('chat.perimeter.none')
  return typed.value.trim() ? '' : t('chat.perimeter.hint')
})

const optionId = (index: number): string => `${listId}-${index}`
const nameOf = (row: MenuRow): string =>
  row.group === 'library' ? t('chat.perimeter.library') : row.choice.label
function countOf(row: MenuRow): string {
  if (row.group === 'library') return count(row.choice.size ?? 0)
  if (row.count === null) return ''
  return row.group === 'tag' ? String(row.count) : t('library.pages', { n: row.count })
}
/** The title above the first tag and the first document. */
function headOf(index: number): string {
  const group = rows.value[index].group
  if (group === 'library' || rows.value[index - 1]?.group === group) return ''
  return t(group === 'tag' ? 'chat.perimeter.tags' : 'chat.perimeter.documents')
}

async function load(): Promise<void> {
  pending?.abort()
  const own = new AbortController()
  pending = own
  try {
    const found = await fetchPerimeters(typed.value.trim(), own.signal)
    if (own.signal.aborted) return
    offer.value = found
    failed.value = false
    at.value = Math.min(at.value, Math.max(rows.value.length - 1, 0))
  } catch {
    if (!own.signal.aborted) failed.value = true
  }
}

function onOutside(event: MouseEvent): void {
  if (!root.value?.contains(event.target as Node)) close(false)
}

function show(): void {
  open.value = true
  typed.value = ''
  at.value = 0
  offer.value = null
  failed.value = false
  document.addEventListener('mousedown', onOutside)
  void load().then(() => {
    at.value = Math.max(
      rows.value.findIndex((row) => row.current),
      0,
    )
  })
  void nextTick(() => search.value?.focus({ preventScroll: true }))
}

function close(refocus: boolean): void {
  if (!open.value) return
  open.value = false
  clearTimeout(timer)
  pending?.abort()
  document.removeEventListener('mousedown', onOutside)
  if (refocus) opener.value?.focus()
}

function choose(row: MenuRow): void {
  close(true)
  if (!row.current) emit('choose', row.choice)
}

/** Arrows move through the rows, Enter chooses, Escape closes. */
function onKeydown(event: KeyboardEvent): void {
  if (!open.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    close(true)
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const row = rows.value[at.value]
    if (row) choose(row)
  } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    const size = rows.value.length
    if (!size) return
    at.value = (at.value + (event.key === 'ArrowDown' ? 1 : size - 1)) % size
    document.getElementById(optionId(at.value))?.scrollIntoView?.({ block: 'nearest' })
  }
}

watch(typed, () => {
  at.value = 0
  clearTimeout(timer)
  timer = setTimeout(() => void load(), DEBOUNCE_MS)
})
// A turn started while the menu was open: it closes with the button.
watch(
  () => props.disabled,
  (disabled) => disabled && close(false),
)
onBeforeUnmount(() => close(false))
</script>

<style scoped>
.peri {
  position: relative;
  display: flex;
  min-width: 0;
}
/* Under the composer the sentence keeps its width: the note beside it gives way first. */
.peri--sentence {
  max-width: 100%;
  flex: none;
}
.peri--echo {
  margin: 8px 8px 0;
}
/* The sentence under the composer: the whole of it opens the menu. */
.peri-btn {
  display: inline-flex;
  min-width: 0;
  max-width: 100%;
  height: 26px;
  box-sizing: border-box;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-pill);
  background: var(--bg-elevated);
  color: var(--text);
  font: inherit;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
  transition:
    border-color var(--transition),
    background-color var(--transition);
}
.peri-btn:hover:not(:disabled),
.peri-btn[aria-expanded='true'] {
  border-color: var(--border-light);
  background: var(--bg-hover);
}
.peri-btn:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.peri-btn:disabled {
  color: var(--text-muted);
  cursor: not-allowed;
}
.peri-lab {
  flex: none;
  color: var(--text-muted);
  font-weight: 500;
}
.peri-val {
  overflow: hidden;
  font-weight: 600;
  text-overflow: ellipsis;
}
.peri-chev {
  flex: none;
  color: var(--text-muted);
}
/* The same perimeter, said again at the top of the rail: a row of its own. */
.peri-btn--echo {
  display: grid;
  width: 100%;
  height: auto;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 2px 10px;
  padding: 8px 10px;
  border-color: var(--border);
  border-radius: var(--radius);
  background: var(--bg-surface);
  font-size: 13px;
  text-align: left;
}
.peri-btn--echo:hover:not(:disabled),
.peri-btn--echo[aria-expanded='true'] {
  background: var(--bg-elevated);
}
.peri-btn--echo .peri-lab {
  grid-column: 1;
  font-weight: 600;
}
.peri-btn--echo .peri-val {
  grid-column: 1;
}
.peri-btn--echo .peri-chev {
  grid-row: 1 / span 2;
  grid-column: 2;
  align-self: center;
}
.peri-menu {
  position: absolute;
  z-index: 30;
  left: 0;
  display: flex;
  width: 336px;
  max-width: calc(100vw - 32px);
  max-height: min(420px, calc(100vh - 180px));
  flex-direction: column;
}
.peri--sentence .peri-menu {
  bottom: calc(100% + 6px);
}
.peri--echo .peri-menu {
  top: calc(100% + 6px);
  width: 100%;
}
.peri-search {
  flex: none;
  margin: 2px 2px 5px;
}
.peri-list {
  min-height: 0;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}
.peri-head {
  padding: 8px 10px 4px;
  color: var(--text-muted);
  font:
    600 11px/1 var(--font-mono),
    monospace;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}
.peri-row[aria-selected='true'] {
  background: var(--bg-elevated);
}
.peri-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
}
.peri-row--tag .peri-name {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
}
.peri-row--current .peri-name {
  font-weight: 600;
}
.peri-count {
  flex: none;
  color: var(--text-muted);
  font-size: 11px;
}
/* The tick of the perimeter in use; the others keep its place, so names line up. */
.peri-check {
  width: 14px;
  height: 14px;
  flex: none;
  color: var(--accent-text);
  visibility: hidden;
}
.peri-row--current .peri-check {
  visibility: visible;
}
.peri-note {
  padding: 7px 10px 6px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.4;
}
@media (prefers-reduced-motion: reduce) {
  .peri-btn {
    transition: none;
  }
}
</style>
