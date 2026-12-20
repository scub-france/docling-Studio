<template>
  <span v-if="hasAnyBadge" class="visibility-badges">
    <span
      v-if="visibility === 'private'"
      class="ui-chip ui-chip--label visibility-chip visibility-chip--private"
      :title="t('collab.visibility.private')"
      data-e2e="visibility-badge-private"
    >
      <svg class="ui-icon ui-icon--11 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
        <rect x="5" y="11" width="14" height="10" rx="2" />
        <path d="M8 11V7a4 4 0 0 1 8 0v4" />
      </svg>
      <span>{{ t('collab.visibility.private') }}</span>
    </span>
    <span
      v-else-if="showOrg && visibility === 'org'"
      class="ui-chip ui-chip--label visibility-chip visibility-chip--org"
      :title="t('collab.visibility.org')"
      data-e2e="visibility-badge-org"
    >
      <svg class="ui-icon ui-icon--11 ui-icon--regular" viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M3.6 9h16.8M3.6 15h16.8M12 3a13.5 13.5 0 0 0 0 18M12 3a13.5 13.5 0 0 1 0 18" />
      </svg>
      <span>{{ t('collab.visibility.org') }}</span>
    </span>
    <span
      v-if="workspaceName"
      class="ui-chip visibility-chip visibility-chip--workspace"
      :title="workspaceName"
      data-e2e="workspace-badge"
    >
      <svg class="ui-icon ui-icon--11 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
      </svg>
      <span class="workspace-badge-name">{{ workspaceName }}</span>
    </span>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '@/shared/i18n'
import type { DocumentVisibility } from '../types'

const props = withDefaults(
  defineProps<{
    visibility?: DocumentVisibility
    workspaceName?: string | null
    /** Show an Org chip when visibility is `'org'`. Private chip always shows when `'private'`. */
    showOrg?: boolean
  }>(),
  {
    visibility: undefined,
    workspaceName: null,
    showOrg: false,
  },
)

const { t } = useI18n()

const hasAnyBadge = computed(
  () =>
    props.visibility === 'private' ||
    (props.showOrg && props.visibility === 'org') ||
    Boolean(props.workspaceName),
)
</script>

<style scoped>
.visibility-badges {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

.visibility-chip {
  gap: 4px;
}

.visibility-chip--private {
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-secondary);
}

.visibility-chip--org {
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text-muted);
}

.visibility-chip--workspace {
  height: 20px;
  max-width: 148px;
  padding: 0 7px;
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 11px;
}

.workspace-badge-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
