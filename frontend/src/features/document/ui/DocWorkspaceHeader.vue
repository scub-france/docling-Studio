<template>
  <header class="workspace-header ui-page-header" data-e2e="workspace-header">
    <div class="ui-page-header__main">
      <div class="ui-eyebrow">
        <RouterLink :to="{ name: ROUTES.DOCS_LIBRARY }">{{ t('docs.title') }}</RouterLink>
        <span class="eyebrow-sep" aria-hidden="true">/</span>
        <span v-if="doc.fileSize">{{ formatSize(doc.fileSize) }}</span>
        <span v-if="doc.fileSize" class="eyebrow-sep" aria-hidden="true">·</span>
        <span>{{ formatRelativeTime(doc.lifecycleStateAt ?? doc.createdAt, appLocale) }}</span>
      </div>
      <div class="workspace-title-row">
        <h1 class="ui-title" :title="doc.filename">{{ doc.filename }}</h1>
        <VisibilityBadge
          :visibility="authStore.isSingleUser ? undefined : doc.visibility"
          :show-org="!authStore.isSingleUser"
          :workspace-name="workspaceName"
        />
      </div>
    </div>
    <div class="workspace-header-actions">
      <button
        v-if="canShare"
        type="button"
        class="ui-btn ui-btn--sm"
        data-e2e="workspace-share-btn"
        @click="shareOpen = true"
      >
        <svg class="ui-icon ui-icon--14 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="18" cy="5" r="3" />
          <circle cx="6" cy="12" r="3" />
          <circle cx="18" cy="19" r="3" />
          <path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4" />
        </svg>
        {{ t('share.button') }}
      </button>
      <slot name="actions" />
    </div>
    <DocumentShareModal
      v-if="shareOpen"
      :doc="doc"
      @close="shareOpen = false"
      @updated="onDocumentUpdated"
    />
  </header>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useAuthStore } from '@/features/auth'
import {
  DocumentShareModal,
  VisibilityBadge,
  useCollaborationStore,
} from '@/features/collaboration'
import type { Document } from '../../../shared/types'
import { appLocale } from '../../../shared/appConfig'
import { formatSize, formatRelativeTime } from '../../../shared/format'
import { useI18n } from '../../../shared/i18n'
import { ROUTES } from '../../../shared/routing/names'

const props = defineProps<{
  doc: Document
}>()

const emit = defineEmits<{
  updated: [doc: Document]
}>()

const { t } = useI18n()
const authStore = useAuthStore()
const collabStore = useCollaborationStore()

const shareOpen = ref(false)
const canShare = computed(
  () => !authStore.isSingleUser && !props.doc.isSample && Boolean(props.doc.canManageAccess),
)
const workspaceName = computed(() =>
  props.doc.workspaceId
    ? (collabStore.workspaceById.get(props.doc.workspaceId)?.name ?? null)
    : null,
)

function onDocumentUpdated(updated: Document): void {
  emit('updated', updated)
  void collabStore.loadWorkspaces()
}
</script>

<style scoped>
.workspace-header {
  position: relative;
  z-index: 10;
}

.eyebrow-sep {
  color: var(--text-faint);
}

.workspace-title-row {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}

.workspace-header-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
</style>
