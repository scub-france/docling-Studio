<template>
  <span class="import" :class="{ 'import--end': messageAlign === 'end' }">
    <button
      type="button"
      class="ui-btn"
      :class="[{ 'ui-btn--primary': primary }, buttonClass]"
      :disabled="busy"
      :aria-busy="busy"
      :data-e2e="hook"
      @click="pick"
    >
      <span v-if="busy" class="import-spinner" aria-hidden="true" />
      <svg v-else-if="icon" class="import-icon" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 5v14M5 12h14" />
      </svg>
      {{ busy ? t('import.progress', { done, total }) : label }}
    </button>
    <input
      ref="input"
      type="file"
      accept=".pdf,application/pdf"
      multiple
      hidden
      :data-e2e="hook ? `${hook}-input` : undefined"
      @change="onPicked"
    />
    <span
      v-if="message"
      class="import-message"
      :role="message.error ? 'alert' : 'status'"
      :class="{ 'import-message--error': message.error }"
      :data-e2e="hook ? `${hook}-message` : undefined"
    >
      {{ message.text }}
    </span>
  </span>
</template>

<script setup lang="ts">
/**
 * Import: the button opens the file picker, and the PDFs chosen are uploaded
 * on the spot, one after the other, into the document store. No page between.
 */
import { onBeforeUnmount, ref } from 'vue'

import { useI18n } from '../../../shared/i18n'
import type { Document } from '../../../shared/types'
import { useDocumentStore } from '../store'

withDefaults(
  defineProps<{
    label: string
    primary?: boolean
    icon?: boolean
    hook?: string
    buttonClass?: string
    /** Which edge of the button the message lines up with: the end for a button on the right. */
    messageAlign?: 'start' | 'end'
  }>(),
  {
    primary: false,
    icon: false,
    hook: undefined,
    buttonClass: undefined,
    messageAlign: 'start',
  },
)

const emit = defineEmits<{ imported: [documents: Document[]] }>()

const { t } = useI18n()
const docStore = useDocumentStore()

const input = ref<HTMLInputElement | null>(null)
const busy = ref(false)
const done = ref(0)
const total = ref(0)
const message = ref<{ text: string; error: boolean } | null>(null)

let clearing: ReturnType<typeof setTimeout> | null = null
function say(text: string, error: boolean): void {
  message.value = { text, error }
  if (clearing) clearTimeout(clearing)
  clearing = setTimeout(() => (message.value = null), error ? 8000 : 4000)
}
onBeforeUnmount(() => {
  if (clearing) clearTimeout(clearing)
})

function pick(): void {
  if (!busy.value) input.value?.click()
}

function isPdf(file: File): boolean {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

async function onPicked(event: Event): Promise<void> {
  const target = event.target as HTMLInputElement
  const files = target.files ? [...target.files] : []
  target.value = ''
  await importFiles(files)
}

async function importFiles(files: File[]): Promise<void> {
  const pdfs = files.filter(isPdf)
  if (!pdfs.length) {
    if (files.length) say(t('import.pdfOnly'), true)
    return
  }
  busy.value = true
  done.value = 0
  total.value = pdfs.length
  message.value = null
  const imported: Document[] = []
  const failed: string[] = []
  // One after the other, not to flood the backend.
  for (const file of pdfs) {
    try {
      imported.push(await docStore.upload(file))
    } catch (error) {
      failed.push(`${file.name}: ${(error as Error).message || t('import.failed')}`)
    }
    done.value += 1
  }
  busy.value = false
  if (failed.length) say(failed.join(' · '), true)
  else if (pdfs.length < files.length) say(t('import.pdfOnly'), true)
  if (imported.length) emit('imported', imported)
}

defineExpose({ importFiles })
</script>

<style scoped>
.import {
  position: relative;
  display: inline-flex;
}
.import-icon {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-width: 2.2;
}
.import-spinner {
  width: 14px;
  height: 14px;
  box-sizing: border-box;
  flex: none;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 800ms linear infinite;
}
.import-message {
  position: absolute;
  z-index: 2;
  top: calc(100% + 8px);
  left: 0;
  width: max-content;
  max-width: 420px;
  padding: 8px 12px;
  border-radius: var(--radius);
  background: var(--glass-bg);
  box-shadow: var(--shadow-md);
  color: var(--glass-text);
  font-size: 13px;
  line-height: 1.4;
}
.import--end .import-message {
  right: 0;
  left: auto;
}
.import-message--error {
  border-left: 3px solid var(--error);
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .import-spinner {
    animation: none;
  }
}
</style>
