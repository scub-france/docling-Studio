<template>
  <div class="download-dropdown" ref="dropdownRef">
    <button
      ref="buttonRef"
      type="button"
      :class="[
        'download-btn ui-btn',
        iconOnly ? 'download-btn--icon ui-btn--ghost ui-btn--icon ui-btn--sm' : '',
        buttonClass,
      ]"
      :title="t('docs.download')"
      :aria-expanded="open ? 'true' : 'false'"
      aria-haspopup="menu"
      :aria-controls="menuId"
      data-e2e="download-btn"
      @click="toggle"
      @keydown.down.prevent="openAndFocus(0)"
      @keydown.up.prevent="openAndFocus(downloadOptions.length - 1)"
      @keydown.enter.prevent="toggle"
      @keydown.esc.prevent="close"
    >
      <svg v-if="iconOnly" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 3v12m0 0 4-4m-4 4-4-4M5 19h14" />
      </svg>
      <template v-else>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3v12m0 0 4-4m-4 4-4-4M5 19h14" />
        </svg>
        <span>{{ t('docs.download') }}</span>
      </template>
    </button>
    <div
      v-if="open"
      :id="menuId"
      class="dropdown-menu ui-pop"
      :class="`dropdown-menu--${direction}`"
      role="menu"
      :aria-label="t('docs.download')"
      @keydown.esc.prevent="closeAndFocusTrigger"
      @keydown.down.prevent="focusNextItem"
      @keydown.up.prevent="focusPreviousItem"
      @keydown.home.prevent="focusItem(0)"
      @keydown.end.prevent="focusItem(downloadOptions.length - 1)"
    >
      <button
        v-for="(option, index) in downloadOptions"
        :key="option.format"
        :ref="(el) => setMenuItemRef(el, index)"
        type="button"
        class="dropdown-item"
        role="menuitem"
        @click="downloadFormat(option.format)"
      >
        {{ t(option.labelKey) }}
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import type { ComponentPublicInstance } from 'vue'

import { useI18n } from '../../../shared/i18n'
import { downloadExport, type ExportFormat } from '../api'

const props = withDefaults(
  defineProps<{
    docId: string
    /** Export this analysis's Markdown / JSON instead of the latest one. */
    analysisId?: string
    /** Download the saved editor projection for this analysis. */
    edited?: boolean
    buttonClass?: string
    iconOnly?: boolean
    pdfOnly?: boolean
    direction?: 'up' | 'down'
  }>(),
  {
    direction: 'down',
  },
)

const { t } = useI18n()
const open = ref(false)
const dropdownRef = ref<HTMLElement | null>(null)
const buttonRef = ref<HTMLButtonElement | null>(null)
const itemRefs = ref<Array<HTMLButtonElement | null>>([])
const menuId = `download-menu-${props.docId}`

const allDownloadOptions: Array<{ format: ExportFormat; labelKey: string }> = [
  { format: 'pdf', labelKey: 'docs.downloadPdf' },
  { format: 'md', labelKey: 'docs.downloadMarkdown' },
  { format: 'json', labelKey: 'docs.downloadJson' },
]
const downloadOptions = props.pdfOnly ? allDownloadOptions.slice(0, 1) : allDownloadOptions

function toggle() {
  if (open.value) {
    close()
    return
  }
  void openAndFocus(0)
}

function close() {
  open.value = false
}

function closeAndFocusTrigger() {
  close()
  buttonRef.value?.focus()
}

function setMenuItemRef(el: Element | ComponentPublicInstance | null, index: number) {
  itemRefs.value[index] = el instanceof HTMLButtonElement ? el : null
}

async function openAndFocus(index: number) {
  open.value = true
  await nextTick()
  focusItem(index)
}

function focusItem(index: number) {
  itemRefs.value[index]?.focus()
}

function focusNextItem() {
  const index = itemRefs.value.findIndex((item) => item === document.activeElement)
  focusItem((index + 1 + downloadOptions.length) % downloadOptions.length)
}

function focusPreviousItem() {
  const index = itemRefs.value.findIndex((item) => item === document.activeElement)
  focusItem((index - 1 + downloadOptions.length) % downloadOptions.length)
}

function alertDownloadFailure(status: number, format: ExportFormat) {
  if (status === 404 && format === 'json') {
    window.alert(t('docs.downloadJsonUnavailable'))
  } else {
    window.alert(t('docs.downloadFailed', { format: t(formatLabelKey(format)) }))
  }
}

function resolveFilename(disposition: string | null, fallback: string): string {
  let filename = fallback
  if (disposition?.includes('attachment')) {
    const utf8FilenameRegex = /filename\*=utf-8''([^;\n]+)/i
    const utf8Match = utf8FilenameRegex.exec(disposition)
    if (utf8Match?.[1]) {
      filename = decodeURIComponent(utf8Match[1])
    } else {
      const filenameRegex = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/
      const matches = filenameRegex.exec(disposition)
      if (matches?.[1]) {
        filename = matches[1].replace(/['"]/g, '')
      }
    }
  }
  return filename
}

function clickDownloadLink(downloadUrl: string, filename: string) {
  const a = document.createElement('a')
  a.style.display = 'none'
  a.href = downloadUrl
  a.download = filename
  document.body.appendChild(a)
  a.click()
  window.URL.revokeObjectURL(downloadUrl)
  document.body.removeChild(a)
}

async function downloadFormat(format: ExportFormat) {
  try {
    const download = await downloadExport(props.docId, format, props.analysisId, props.edited)

    if (!download.ok) {
      alertDownloadFailure(download.status, format)
      close()
      return
    }

    const downloadUrl = window.URL.createObjectURL(download.blob)

    const filename = resolveFilename(download.contentDisposition, `${props.docId}.${format}`)

    clickDownloadLink(downloadUrl, filename)
    close()
  } catch (err) {
    console.error('Download error:', err)
    window.alert(t('docs.downloadUnexpectedError', { format: t(formatLabelKey(format)) }))
    close()
  }
}

function formatLabelKey(format: ExportFormat): string {
  switch (format) {
    case 'pdf':
      return 'docs.downloadPdf'
    case 'md':
      return 'docs.downloadMarkdown'
    case 'json':
      return 'docs.downloadJson'
  }
}

function onClickOutside(event: MouseEvent) {
  if (dropdownRef.value && !dropdownRef.value.contains(event.target as Node)) {
    close()
  }
}

onMounted(() => {
  document.addEventListener('click', onClickOutside)
})

onUnmounted(() => {
  document.removeEventListener('click', onClickOutside)
})
</script>

<style scoped>
.download-dropdown {
  position: relative;
  display: inline-block;
}

.download-btn svg {
  width: 15px;
  height: 15px;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.download-btn[aria-expanded='true'] {
  background: var(--bg-elevated);
}

/* In a table row: a calm ghost icon, like the row's other actions. */
.download-btn--icon {
  color: var(--text-muted);
}

.download-btn--icon:hover:not(:disabled),
.download-btn--icon[aria-expanded='true'] {
  color: var(--text);
}

.download-btn--icon svg {
  width: 16px;
  height: 16px;
}

.dropdown-menu {
  position: absolute;
  z-index: 50;
  right: 0;
  display: flex;
  min-width: 168px;
  flex-direction: column;
  padding: 5px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
}

.dropdown-menu--down {
  top: 100%;
  margin-top: 6px;
}

.dropdown-menu--up {
  bottom: 100%;
  margin-bottom: 6px;
}

.dropdown-item {
  display: flex;
  align-items: center;
  width: 100%;
  height: 32px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 120ms ease;
}

.dropdown-item:hover,
.dropdown-item:focus-visible {
  background: var(--bg-elevated);
  outline: none;
}

.dropdown-item:focus-visible {
  box-shadow: var(--focus-ring);
}

@media (prefers-reduced-motion: reduce) {
  .dropdown-item {
    transition: none;
  }
}
</style>
