<template>
  <div class="doc-list" v-if="store.documents.length">
    <div
      v-for="doc in store.documents"
      :key="doc.id"
      class="doc-item"
      data-e2e="doc-item"
      :class="{ selected: store.selectedId === doc.id }"
      @click="store.select(doc.id)"
    >
      <div class="doc-info">
        <svg class="doc-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
          <path d="M14 3v5h5" />
        </svg>
        <div class="doc-meta">
          <span class="doc-name" data-e2e="doc-name">{{ doc.filename }}</span>
          <span class="doc-size"
            >{{ formatSize(doc.fileSize)
            }}{{ doc.pageCount ? ` · ${doc.pageCount} pages` : '' }}</span
          >
        </div>
      </div>
      <button
        type="button"
        class="doc-delete ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        data-e2e="doc-delete"
        title="Delete"
        aria-label="Delete"
        @click.stop="store.remove(doc.id)"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 6l12 12M18 6 6 18" />
        </svg>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useDocumentStore } from '../store'
import { formatSize } from '../../../shared/format'
const store = useDocumentStore()
</script>

<style scoped>
.doc-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.doc-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 48px;
  padding: 0 6px 0 10px;
  border-radius: var(--radius);
  cursor: pointer;
  transition: background-color var(--transition);
}

.doc-item:hover {
  background: var(--bg-elevated);
}

.doc-item.selected {
  background: var(--accent-muted);
}

.doc-info {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.doc-icon {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: var(--text-muted);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.doc-item.selected .doc-icon {
  stroke: var(--accent-text);
}

.doc-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.doc-name {
  overflow: hidden;
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-size {
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

/* Shown on hover or focus only, so a long list stays quiet. */
.doc-delete {
  opacity: 0;
}

.doc-item:hover .doc-delete,
.doc-delete:focus-visible {
  opacity: 1;
}

.doc-delete:hover:not(:disabled) {
  background: var(--error-muted);
  color: var(--error);
}

.doc-delete svg {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
}

@media (hover: none) {
  .doc-delete {
    opacity: 1;
  }
}
</style>
