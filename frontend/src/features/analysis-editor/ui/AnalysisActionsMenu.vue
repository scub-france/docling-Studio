<template>
  <div ref="menuRef" class="analysis-actions">
    <button
      ref="triggerRef"
      type="button"
      class="analysis-actions-trigger ui-btn ui-btn--icon"
      :title="t('analyses.actions')"
      :aria-label="t('analyses.actions')"
      :aria-expanded="open"
      aria-haspopup="menu"
      data-e2e="analysis-actions-trigger"
      @click="toggle"
      @keydown.down.prevent="openAndFocus(0)"
      @keydown.up.prevent="openAndFocus(-1)"
      @keydown.esc.prevent="open = false"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="5" cy="12" r="1.6" />
        <circle cx="12" cy="12" r="1.6" />
        <circle cx="19" cy="12" r="1.6" />
      </svg>
    </button>
    <div
      v-if="open"
      ref="panelRef"
      class="ui-menu analysis-actions-menu ui-pop"
      role="menu"
      :aria-label="t('analyses.actions')"
      @keydown.esc.prevent="closeAndFocusTrigger"
      @keydown.down.prevent="moveFocus(1)"
      @keydown.up.prevent="moveFocus(-1)"
      @keydown.home.prevent="focusItem(0)"
      @keydown.end.prevent="focusItem(-1)"
      @keydown.tab="open = false"
    >
      <button
        type="button"
        role="menuitem"
        class="ui-menu__item"
        data-e2e="analysis-open-document"
        @click="choose('open-document')"
      >
        {{ t('analyses.openDocument') }}
      </button>
      <button
        v-if="historyCount !== null"
        type="button"
        role="menuitemcheckbox"
        class="ui-menu__item"
        data-e2e="analysis-editor-history"
        :aria-checked="historyOpen"
        @click="choose('toggle-history')"
      >
        {{ t('analysisEditor.historyTitle') }}
        <span v-if="historyCount" class="analysis-actions-count">{{ historyCount }}</span>
      </button>
      <p class="analysis-actions-label" aria-hidden="true">{{ t('docs.download') }}</p>
      <button
        v-for="option in DOWNLOAD_OPTIONS"
        :key="option.format"
        type="button"
        role="menuitem"
        class="ui-menu__item analysis-actions-download"
        :data-e2e="`analysis-download-${option.format}`"
        @click="downloadAs(option.format)"
      >
        {{ t(option.labelKey) }}
      </button>
      <button
        type="button"
        role="menuitem"
        class="ui-menu__item ui-menu__item--danger analysis-actions-delete"
        data-e2e="analysis-delete"
        @click="choose('delete')"
      >
        {{ t('analyses.delete') }}
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The less frequent actions on the analysis on screen, behind "⋯" as on the
 * document page: open its document, its edit history (while it can be
 * edited), download it in each format, and delete it, last and in red.
 */
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from '../../../shared/i18n'
import { DOWNLOAD_OPTIONS, useExportDownload, type ExportFormat } from '../../document'

const props = defineProps<{
  documentId: string
  analysisId: string
  /** Download the saved edits rather than Docling's own output. */
  edited: boolean
  /** Entries in the edit history; null when the analysis cannot be edited. */
  historyCount: number | null
  historyOpen: boolean
}>()
const emit = defineEmits<{ 'open-document': []; 'toggle-history': []; delete: [] }>()

const { t } = useI18n()
const { download } = useExportDownload()
const open = ref(false)
const menuRef = ref<HTMLElement | null>(null)
const triggerRef = ref<HTMLButtonElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)

/** The entries of the open menu, in order; the download heading is not one. */
function listItems(): HTMLElement[] {
  return Array.from(panelRef.value?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])
}

/** Focus an entry by its index; a negative one counts from the end. */
function focusItem(index: number): void {
  const list = listItems()
  list.at(index < 0 ? list.length + index : index)?.focus()
}

/** Focus the entry `step` away from the focused one, going round at either end. */
function moveFocus(step: number): void {
  const list = listItems()
  if (!list.length) return
  const current = list.indexOf(document.activeElement as HTMLElement)
  const from = current === -1 ? (step > 0 ? -1 : 0) : current
  list[(from + step + list.length) % list.length]?.focus()
}

async function openAndFocus(index: number): Promise<void> {
  open.value = true
  await nextTick()
  focusItem(index)
}

function toggle(): void {
  if (open.value) open.value = false
  else void openAndFocus(0)
}

function closeAndFocusTrigger(): void {
  open.value = false
  triggerRef.value?.focus()
}

function choose(action: 'open-document' | 'toggle-history' | 'delete'): void {
  closeAndFocusTrigger()
  if (action === 'open-document') emit('open-document')
  else if (action === 'toggle-history') emit('toggle-history')
  else emit('delete')
}

async function downloadAs(format: ExportFormat): Promise<void> {
  closeAndFocusTrigger()
  await download(props.documentId, format, props.analysisId, props.edited)
}

function onClickOutside(event: MouseEvent): void {
  if (menuRef.value && !menuRef.value.contains(event.target as Node)) open.value = false
}

onMounted(() => document.addEventListener('click', onClickOutside))
onUnmounted(() => document.removeEventListener('click', onClickOutside))
</script>

<style scoped>
.analysis-actions {
  position: relative;
}
.analysis-actions-trigger[aria-expanded='true'] {
  background: var(--bg-elevated);
}
.analysis-actions-trigger svg {
  width: 16px;
  height: 16px;
  fill: currentColor;
}
.analysis-actions-menu {
  position: absolute;
  z-index: 50;
  top: calc(100% + 6px);
  right: 0;
  min-width: 210px;
}
.analysis-actions-menu .ui-menu__item:focus-visible {
  box-shadow: var(--focus-ring);
}
/* An open history is ticked, as a panel that is shown. */
.analysis-actions-menu [aria-checked='true'] {
  font-weight: 600;
}
.analysis-actions-count {
  margin-left: auto;
  color: var(--text-muted);
  font: 12px var(--font-mono);
}
/* The formats sit under a small heading, after a hairline. */
.analysis-actions-label {
  margin: 5px 0 0;
  padding: 8px 10px 4px;
  border-top: 1px solid var(--border);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}
.analysis-actions-download {
  padding-left: 18px;
}
/* Destructive, so it sits last, after a hairline. */
.analysis-actions-menu .analysis-actions-delete {
  position: relative;
  margin-top: 9px;
}
.analysis-actions-menu .analysis-actions-delete::before {
  content: '';
  position: absolute;
  top: -5px;
  right: -5px;
  left: -5px;
  border-top: 1px solid var(--border);
}
.analysis-actions-menu .analysis-actions-delete:hover {
  background: var(--error-muted);
}
</style>
