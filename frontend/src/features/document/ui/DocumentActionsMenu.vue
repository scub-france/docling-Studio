<template>
  <div ref="menuRef" class="document-actions">
    <input ref="fileInput" type="file" accept=".json,application/json" hidden @change="onImport" />
    <button
      type="button"
      class="document-actions-trigger ui-btn ui-btn--icon"
      :title="t('documentActions.title')"
      :aria-label="t('documentActions.title')"
      :aria-expanded="open"
      aria-haspopup="menu"
      data-e2e="document-actions-trigger"
      @click="open = !open"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="5" cy="12" r="1.6" />
        <circle cx="12" cy="12" r="1.6" />
        <circle cx="19" cy="12" r="1.6" />
      </svg>
    </button>
    <div
      v-if="open"
      class="ui-menu document-actions-menu ui-pop"
      role="menu"
      :aria-label="t('documentActions.title')"
    >
      <button
        type="button"
        role="menuitem"
        class="ui-menu__item"
        :disabled="startDisabled"
        data-e2e="document-actions-new-analysis"
        @click="start"
      >
        {{ t('newAnalysis.title') }}
      </button>
      <button
        type="button"
        role="menuitem"
        class="ui-menu__item"
        :disabled="importing"
        @click="fileInput?.click()"
      >
        {{ importing ? t('analysisImport.importing') : t('analysisImport.button') }}
      </button>
      <button
        type="button"
        role="menuitem"
        class="ui-menu__item ui-menu__item--danger document-actions-delete"
        @click="remove"
      >
        {{ t('docs.delete') }}
      </button>
    </div>
    <span v-if="error" class="document-actions-error" role="alert">{{ error }}</span>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { importAnalysis } from '@/features/analysis'
import { useI18n } from '@/shared/i18n'

const props = defineProps<{ documentId: string; startDisabled?: boolean }>()
const emit = defineEmits<{
  start: []
  imported: [analysisId: string]
  delete: []
}>()
const { t } = useI18n()
const open = ref(false)
const importing = ref(false)
const error = ref<string | null>(null)
const menuRef = ref<HTMLElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

function start(): void {
  open.value = false
  emit('start')
}

function remove(): void {
  open.value = false
  emit('delete')
}

async function onImport(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return

  importing.value = true
  error.value = null
  try {
    const document = JSON.parse(await file.text()) as Record<string, unknown>
    const analysis = await importAnalysis(props.documentId, document)
    open.value = false
    emit('imported', analysis.id)
  } catch (e) {
    error.value = (e as Error).message || t('analysisImport.failed')
  } finally {
    importing.value = false
  }
}

function onClickOutside(event: MouseEvent): void {
  if (menuRef.value && !menuRef.value.contains(event.target as Node)) open.value = false
}

onMounted(() => document.addEventListener('click', onClickOutside))
onUnmounted(() => document.removeEventListener('click', onClickOutside))
</script>

<style scoped>
.document-actions {
  position: relative;
}
.document-actions-trigger[aria-expanded='true'] {
  background: var(--bg-elevated);
}
.document-actions-trigger svg {
  width: 16px;
  height: 16px;
  fill: currentColor;
}
.document-actions-menu {
  position: absolute;
  z-index: 20;
  top: calc(100% + 6px);
  right: 0;
  min-width: 196px;
}
.document-actions-menu .ui-menu__item:focus-visible {
  box-shadow: var(--focus-ring);
}
/* Waiting on an import, not forbidden. */
.document-actions-menu .ui-menu__item:disabled {
  cursor: wait;
}
/* Destructive, so it sits last, after a hairline. */
.document-actions-menu .document-actions-delete {
  position: relative;
  margin-top: 9px;
}
.document-actions-menu .document-actions-delete::before {
  content: '';
  position: absolute;
  top: -5px;
  right: -5px;
  left: -5px;
  border-top: 1px solid var(--border);
}
.document-actions-menu .document-actions-delete:hover {
  background: var(--error-muted);
}
.document-actions-error {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  width: 240px;
  color: var(--error);
  font-size: 12px;
}
</style>
