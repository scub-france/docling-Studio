<template>
  <span v-if="canWrite" class="import" :class="{ 'import--end': messageAlign === 'end' }">
    <button
      type="button"
      class="ui-btn"
      :class="[{ 'ui-btn--primary': primary }, buttonClass]"
      :disabled="busy"
      :aria-busy="busy"
      :data-e2e="hook"
      @click="pick"
    >
      <span v-if="busy" class="ui-spinner ui-spinner--ink" aria-hidden="true" />
      <svg v-else-if="icon" class="ui-icon" viewBox="0 0 24 24" aria-hidden="true">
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
      v-if="error"
      class="import-message"
      role="alert"
      :data-e2e="hook ? `${hook}-message` : undefined"
    >
      {{ error }}
    </span>
  </span>
</template>

<script setup lang="ts">
/**
 * Import: the button opens the file picker, and the PDFs chosen are uploaded
 * on the spot, one after the other, into the document store. No page between.
 */
import { computed, onBeforeUnmount, ref } from 'vue'

import { useAuthStore } from '@/features/auth'
import { useFilePicker } from '../../../shared/composables/useFilePicker'
import { useI18n } from '../../../shared/i18n'
import type { Document } from '../../../shared/types'
import type { UploadDocumentOptions } from '../api'
import { isPdf } from '../files'
import { useDocumentStore } from '../store'

const props = withDefaults(
  defineProps<{
    label: string
    primary?: boolean
    icon?: boolean
    hook?: string
    buttonClass?: string
    /** Which edge of the button the message lines up with: the end for a button on the right. */
    messageAlign?: 'start' | 'end'
    /** Optional visibility / workspace assignment applied to uploaded PDFs. */
    uploadOptions?: UploadDocumentOptions
  }>(),
  {
    primary: false,
    icon: false,
    hook: undefined,
    buttonClass: undefined,
    messageAlign: 'start',
    uploadOptions: undefined,
  },
)

const emit = defineEmits<{ imported: [documents: Document[]] }>()

/** Long enough to read a list of failed files. */
const ERROR_SHOWN_MS = 8000

const { t } = useI18n()
const authStore = useAuthStore()
const docStore = useDocumentStore()
const { input, open, takeFiles } = useFilePicker()
const canWrite = computed(() => authStore.can('document:write'))

const busy = ref(false)
const done = ref(0)
const total = ref(0)
const error = ref<string | null>(null)

let clearing: ReturnType<typeof setTimeout> | null = null
function showError(text: string): void {
  error.value = text
  if (clearing) clearTimeout(clearing)
  clearing = setTimeout(() => (error.value = null), ERROR_SHOWN_MS)
}
onBeforeUnmount(() => {
  if (clearing) clearTimeout(clearing)
})

function pick(): void {
  if (!canWrite.value || busy.value) return
  open()
}

async function onPicked(event: Event): Promise<void> {
  const files = takeFiles(event)
  const pdfs = files.filter(isPdf)
  if (!pdfs.length) {
    if (files.length) showError(t('import.pdfOnly'))
    return
  }
  const { imported, failed } = await uploadAll(pdfs)
  if (failed.length) showError(failed.join(' · '))
  else if (pdfs.length < files.length) showError(t('import.pdfOnly'))
  if (imported.length) emit('imported', imported)
}

/** Upload one after the other, not to flood the backend; a failure does not stop the rest. */
async function uploadAll(pdfs: File[]): Promise<{ imported: Document[]; failed: string[] }> {
  busy.value = true
  done.value = 0
  total.value = pdfs.length
  error.value = null
  const imported: Document[] = []
  const failed: string[] = []
  for (const file of pdfs) {
    try {
      imported.push(
        props.uploadOptions
          ? await docStore.upload(file, props.uploadOptions)
          : await docStore.upload(file),
      )
    } catch (e) {
      failed.push(`${file.name}: ${(e as Error).message || t('import.failed')}`)
    }
    done.value += 1
  }
  busy.value = false
  return { imported, failed }
}
</script>

<style scoped>
.import {
  position: relative;
  display: inline-flex;
}
.import-message {
  position: absolute;
  z-index: 2;
  top: calc(100% + 8px);
  left: 0;
  width: max-content;
  max-width: 420px;
  padding: 8px 12px;
  /* Only errors are shown here. */
  border-left: 3px solid var(--error);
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
</style>
