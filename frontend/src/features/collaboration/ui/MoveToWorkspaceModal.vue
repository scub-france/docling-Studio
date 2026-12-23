<template>
  <Teleport to="body">
    <div class="collab-modal-backdrop" data-e2e="move-workspace-modal" @click.self="close">
      <div
        class="collab-modal ui-pop"
        role="dialog"
        aria-modal="true"
        :aria-label="t('moveToWorkspace.title')"
      >
        <header class="collab-modal-header">
          <div class="collab-modal-heading">
            <h3 class="collab-modal-title">{{ t('moveToWorkspace.title') }}</h3>
            <p class="collab-modal-subtitle" :title="subtitle">{{ subtitle }}</p>
          </div>
          <CloseButton
            class="collab-modal-close"
            :label="t('collab.close')"
            data-e2e="move-workspace-close"
            @click="close"
          />
        </header>

        <form class="collab-modal-body" @submit.prevent="onSubmit">
          <p v-if="errorMessage" class="modal-error" role="alert" data-e2e="move-workspace-error">
            {{ errorMessage }}
          </p>

          <div class="field-group">
            <label class="ui-label" :for="selectId">{{ t('moveToWorkspace.label') }}</label>
            <select
              :id="selectId"
              v-model="target"
              class="ui-select"
              :disabled="moving"
              data-e2e="move-workspace-select"
            >
              <option value="">{{ t('moveToWorkspace.none') }}</option>
              <option v-for="ws in workspaces" :key="ws.id" :value="ws.id">
                {{ ws.name }}
              </option>
            </select>
          </div>

          <div class="form-actions">
            <button
              type="button"
              class="ui-btn"
              :disabled="moving"
              data-e2e="move-workspace-cancel"
              @click="close"
            >
              {{ t('collab.cancel') }}
            </button>
            <button
              type="submit"
              class="ui-btn ui-btn--primary"
              :disabled="moving || unchanged"
              data-e2e="move-workspace-submit"
            >
              {{ moving ? t('moveToWorkspace.moving') : t('moveToWorkspace.submit') }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
/**
 * Moves one or more documents into a workspace, or out of every workspace.
 * Single-user mode keeps workspaces as plain folders; this is how a document
 * already in the library gets filed there (signed-in modes do it from Share).
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from '@/shared/i18n'
import type { Document } from '@/shared/types'
import { CloseButton } from '@/shared/ui'
import { useCollaborationStore } from '../store'

const props = defineProps<{ docs: Document[] }>()
const emit = defineEmits<{
  close: []
  moved: [docs: Document[]]
}>()

const { t } = useI18n()
const collabStore = useCollaborationStore()
const selectId = 'move-workspace-select'

const currentIds = computed(() => new Set(props.docs.map((doc) => doc.workspaceId ?? '')))
/** The documents' common workspace, if they share one; otherwise "No workspace". */
const target = ref<string>(currentIds.value.size === 1 ? [...currentIds.value][0] : '')
const moving = ref(false)
const errorMessage = ref<string | null>(null)

const workspaces = computed(() =>
  collabStore.workspaces.filter((ws) => ws.canWrite || currentIds.value.has(ws.id)),
)
const unchanged = computed(() => currentIds.value.size === 1 && currentIds.value.has(target.value))
const subtitle = computed(() =>
  props.docs.length === 1
    ? props.docs[0].filename
    : t('moveToWorkspace.subtitleMany', { n: props.docs.length }),
)

function close(): void {
  if (!moving.value) emit('close')
}

async function onSubmit(): Promise<void> {
  if (moving.value || unchanged.value) return
  moving.value = true
  errorMessage.value = null
  const workspaceId = target.value || null
  const moved: Document[] = []
  try {
    for (const doc of props.docs) {
      if ((doc.workspaceId ?? null) === workspaceId) continue
      try {
        moved.push(await collabStore.updateDocumentAccess(doc.id, { workspaceId }))
      } catch {
        errorMessage.value = t('moveToWorkspace.error', { name: doc.filename })
        break
      }
    }
  } finally {
    moving.value = false
  }
  if (moved.length) emit('moved', moved)
  if (!errorMessage.value) emit('close')
}

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') close()
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
  if (!collabStore.workspacesLoaded) void collabStore.loadWorkspaces()
})
onBeforeUnmount(() => document.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
.collab-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--veil);
}

.collab-modal {
  display: flex;
  width: min(420px, 94vw);
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
}

.collab-modal-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  min-height: 54px;
  padding: 8px 10px 8px 18px;
  border-bottom: 1px solid var(--border);
}

.collab-modal-heading {
  min-width: 0;
  flex: 1;
}

.collab-modal-title {
  margin: 0;
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.collab-modal-subtitle {
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.collab-modal-close {
  margin-left: auto;
}

.collab-modal-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 18px;
}

.modal-error {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius);
  background: var(--error-muted);
  color: var(--error);
  font-size: 12px;
}

.field-group {
  display: flex;
  flex-direction: column;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
