<template>
  <nav class="workspace-bar" :aria-label="t('workspaces.barLabel')" data-e2e="workspace-bar">
    <div class="workspace-pills" role="group" :aria-label="t('workspaces.barLabel')">
      <button
        type="button"
        class="workspace-pill"
        :aria-pressed="activeFilter === 'all'"
        data-e2e="workspace-pill-all"
        @click="emit('select', 'all')"
      >
        <span>{{ t('workspaces.all') }}</span>
        <span v-if="totalCount !== undefined" class="ui-mono pill-count">{{ totalCount }}</span>
      </button>

      <button
        v-if="workspaces.length > 0"
        type="button"
        class="workspace-pill"
        :aria-pressed="activeFilter === 'unassigned'"
        data-e2e="workspace-pill-unassigned"
        @click="emit('select', 'unassigned')"
      >
        <span>{{ t('workspaces.unassigned') }}</span>
        <span v-if="unassignedCount !== undefined" class="ui-mono pill-count">{{
          unassignedCount
        }}</span>
      </button>

      <button
        v-for="ws in workspaces"
        :key="ws.id"
        type="button"
        class="workspace-pill"
        :aria-pressed="activeFilter === ws.id"
        :title="ws.description || ws.name"
        data-e2e="workspace-pill"
        :data-workspace-id="ws.id"
        @click="emit('select', ws.id)"
      >
        <svg
          v-if="ws.visibility === 'restricted'"
          class="ui-icon ui-icon--12 ui-icon--regular pill-lock"
          viewBox="0 0 24 24"
          :aria-label="t('workspaces.restrictedBadge')"
          data-e2e="workspace-restricted-icon"
        >
          <rect x="5" y="11" width="14" height="10" rx="2" />
          <path d="M8 11V7a4 4 0 0 1 8 0v4" />
        </svg>
        <span class="pill-name">{{ ws.name }}</span>
        <span class="ui-mono pill-count">{{ ws.documentCount }}</span>
      </button>
    </div>

    <div class="workspace-bar-actions">
      <button
        v-if="activeWorkspace?.canManage"
        type="button"
        class="ui-btn ui-btn--sm"
        data-e2e="workspace-manage-btn"
        @click="emit('manage', activeWorkspace)"
      >
        <svg class="ui-icon ui-icon--13 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="3" />
          <path
            d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"
          />
        </svg>
        {{ t('workspaces.manage') }}
      </button>

      <button
        v-if="canCreateWorkspace"
        type="button"
        class="ui-btn ui-btn--sm"
        data-e2e="workspace-create-btn"
        @click="emit('create')"
      >
        <svg class="ui-icon ui-icon--13" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        {{ t('workspaces.create') }}
      </button>
    </div>
  </nav>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useI18n } from '@/shared/i18n'
import type { Workspace, WorkspaceFilter } from '../types'

const props = withDefaults(
  defineProps<{
    workspaces: readonly Workspace[]
    activeFilter: WorkspaceFilter
    canCreate?: boolean
    totalCount?: number
    unassignedCount?: number
  }>(),
  {
    canCreate: undefined,
    totalCount: undefined,
    unassignedCount: undefined,
  },
)

const emit = defineEmits<{
  select: [filter: WorkspaceFilter]
  create: []
  manage: [workspace: Workspace]
}>()

const { t } = useI18n()
const authStore = useAuthStore()

const canCreateWorkspace = computed(() => props.canCreate ?? authStore.can('document:write'))

const activeWorkspace = computed<Workspace | null>(() => {
  if (props.activeFilter === 'all' || props.activeFilter === 'unassigned') return null
  return props.workspaces.find((ws) => ws.id === props.activeFilter) ?? null
})
</script>

<style scoped>
.workspace-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  margin-bottom: 14px;
}

.workspace-pills {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.workspace-pill {
  display: inline-flex;
  height: 28px;
  max-width: 220px;
  box-sizing: border-box;
  align-items: center;
  gap: 6px;
  padding: 0 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  transition:
    background-color var(--transition),
    border-color var(--transition),
    color var(--transition);
}

.workspace-pill:hover {
  border-color: var(--border-light);
  background: var(--bg-elevated);
  color: var(--text);
}

.workspace-pill[aria-pressed='true'] {
  border-color: var(--accent);
  background: var(--accent-muted);
  color: var(--accent-text);
}

.workspace-pill:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

.pill-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pill-lock {
  flex: none;
  opacity: 0.85;
}

.pill-count {
  flex: none;
  color: var(--text-muted);
  font-size: 11px;
}

.workspace-pill[aria-pressed='true'] .pill-count {
  color: var(--accent-text);
}

.workspace-bar-actions {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

@media (prefers-reduced-motion: reduce) {
  .workspace-pill {
    transition: none;
  }
}
</style>
