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
      <h1 class="ui-title" :title="doc.filename">{{ doc.filename }}</h1>
    </div>
    <div class="workspace-header-actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
import type { Document } from '../../../shared/types'
import { appLocale } from '../../../shared/appConfig'
import { formatSize, formatRelativeTime } from '../../../shared/format'
import { useI18n } from '../../../shared/i18n'
import { ROUTES } from '../../../shared/routing/names'

defineProps<{
  doc: Document
}>()

const { t } = useI18n()
</script>

<style scoped>
.workspace-header {
  position: relative;
  z-index: 10;
}

.eyebrow-sep {
  color: var(--text-faint);
}

.workspace-header-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
</style>
