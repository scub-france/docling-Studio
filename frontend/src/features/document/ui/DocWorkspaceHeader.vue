<template>
  <header class="workspace-header" data-e2e="workspace-header">
    <div class="workspace-header-main">
      <DocumentIcon class="doc-icon" />
      <h1 class="workspace-title" :title="doc.filename">{{ doc.filename }}</h1>
      <div class="workspace-header-actions">
        <slot name="actions" />
      </div>
    </div>
    <div class="workspace-header-meta">
      <span v-if="doc.fileSize" class="meta-item">{{ formatSize(doc.fileSize) }}</span>
      <span class="meta-item">{{ formatRelativeTime(doc.lifecycleStateAt ?? doc.createdAt) }}</span>
    </div>
  </header>
</template>

<script setup lang="ts">
import type { Document } from '../../../shared/types'
import { formatSize, formatRelativeTime } from '../../../shared/format'
import { DocumentIcon } from '@/shared/ui/icons'

defineProps<{
  doc: Document
}>()
</script>

<style scoped>
.workspace-header {
  position: sticky;
  top: 0;
  z-index: 10;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  padding: 12px 20px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.workspace-header-main {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.doc-icon {
  width: 16px;
  height: 16px;
  color: var(--accent);
  flex-shrink: 0;
}

.workspace-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.workspace-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  flex-shrink: 0;
}

.workspace-header-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.meta-item {
  font-size: 11px;
  color: var(--text-muted);
  font-family: 'IBM Plex Mono', monospace;
}
</style>
