<template>
  <div v-if="hasAnyAction" ref="menuRef" class="document-actions">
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
        v-if="canRunAnalysis"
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
        v-if="canImportAnalysis"
        type="button"
        role="menuitem"
        class="ui-menu__item"
        :disabled="importing"
        data-e2e="document-actions-import-analysis"
        @click="openPicker"
      >
        {{ importing ? t('analysisImport.importing') : t('analysisImport.button') }}
      </button>
      <button
        v-if="canMove"
        type="button"
        role="menuitem"
        class="ui-menu__item"
        data-e2e="document-actions-move-workspace"
        @click="move"
      >
        {{ t('moveToWorkspace.action') }}
      </button>
      <button
        v-if="canDeleteDocument"
        type="button"
        role="menuitem"
        class="ui-menu__item ui-menu__item--danger document-actions-delete"
        data-e2e="document-actions-delete"
        @click="remove"
      >
        {{ t('docs.delete') }}
      </button>
    </div>
    <span v-if="error" class="document-actions-error" role="alert">{{ error }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useAnalysisImport } from '@/features/analysis'
import { useAuthStore } from '@/features/auth'
import { useFilePicker } from '@/shared/composables/useFilePicker'
import { useI18n } from '@/shared/i18n'

const props = withDefaults(
  defineProps<{
    documentId: string
    startDisabled?: boolean
    canEdit?: boolean
    canDelete?: boolean
    /** Offer "Move to workspace…" (single-user mode, where Share is not offered). */
    canMove?: boolean
  }>(),
  {
    canEdit: undefined,
    canDelete: undefined,
    canMove: false,
  },
)
const emit = defineEmits<{
  start: []
  imported: [analysisId: string]
  delete: []
  move: []
}>()
const { t } = useI18n()
const authStore = useAuthStore()
const canRunAnalysis = computed(() => props.canEdit ?? authStore.can('document:write'))
const canImportAnalysis = computed(() => props.canEdit ?? authStore.can('document:write'))
const canDeleteDocument = computed(() => props.canDelete ?? authStore.can('document:delete'))
const hasAnyAction = computed(
  () => canRunAnalysis.value || canImportAnalysis.value || props.canMove || canDeleteDocument.value,
)
const open = ref(false)
const menuRef = ref<HTMLElement | null>(null)
const { input: fileInput, open: openPicker, takeFiles } = useFilePicker()
const { importing, error, importFile } = useAnalysisImport()

function start(): void {
  if (!canRunAnalysis.value) return
  open.value = false
  emit('start')
}

function move(): void {
  if (!props.canMove) return
  open.value = false
  emit('move')
}

function remove(): void {
  if (!canDeleteDocument.value) return
  open.value = false
  emit('delete')
}

async function onImport(event: Event): Promise<void> {
  if (!canImportAnalysis.value) return
  const [file] = takeFiles(event)
  if (!file) return
  const analysis = await importFile(props.documentId, file)
  if (!analysis) return
  open.value = false
  emit('imported', analysis.id)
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
