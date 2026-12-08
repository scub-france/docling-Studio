<template>
  <div class="chunk-panel" data-e2e="chunk-panel">
    <!-- Chunking config — collapsible. Karate reads the chevron's `open` class. -->
    <div class="chunk-config">
      <button
        type="button"
        class="config-toggle"
        data-e2e="config-toggle"
        :aria-expanded="configOpen"
        @click="configOpen = !configOpen"
      >
        <svg
          class="config-chevron"
          data-e2e="config-chevron"
          :class="{ open: configOpen }"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="m9 6 6 6-6 6" />
        </svg>
        <span class="ui-section-title">{{ t('chunking.settings') }}</span>
      </button>

      <div v-if="configOpen" class="config-body" data-e2e="config-body">
        <div class="config-row">
          <label class="ui-label" for="chunk-chunker-type">{{ t('chunking.chunkerType') }}</label>
          <select
            id="chunk-chunker-type"
            class="ui-select"
            data-e2e="config-select"
            v-model="options.chunker_type"
          >
            <option value="hybrid">Hybrid</option>
            <option value="hierarchical">Hierarchical</option>
          </select>
        </div>

        <div class="config-row">
          <label class="ui-label" for="chunk-max-tokens">{{ t('chunking.maxTokens') }}</label>
          <input
            id="chunk-max-tokens"
            type="number"
            class="ui-input config-input"
            data-e2e="config-input"
            v-model.number="options.max_tokens"
            min="64"
            max="8192"
            step="64"
          />
        </div>

        <div class="config-toggle-row" v-if="options.chunker_type === 'hybrid'">
          <label class="toggle-label">
            <input type="checkbox" v-model="options.merge_peers" class="toggle-input" />
            <span class="toggle-switch" />
            <span class="toggle-text">{{ t('chunking.mergePeers') }}</span>
          </label>
        </div>

        <div class="config-toggle-row" v-if="options.chunker_type === 'hybrid'">
          <label class="toggle-label">
            <input type="checkbox" v-model="options.repeat_table_header" class="toggle-input" />
            <span class="toggle-switch" />
            <span class="toggle-text">{{ t('chunking.repeatTableHeader') }}</span>
          </label>
        </div>

        <!-- The one orange button of the Prepare screen. -->
        <button
          type="button"
          class="ui-btn ui-btn--primary chunk-btn"
          data-e2e="chunk-btn"
          :disabled="!canRechunk || chunkingStore.rechunking"
          @click="doRechunk"
        >
          <span v-if="chunkingStore.rechunking" class="spinner-inline" aria-hidden="true" />
          {{ chunkingStore.rechunking ? t('chunking.chunking') : t('chunking.run') }}
        </button>

        <!-- Batch mode notice -->
        <div v-if="isBatchedAnalysis" class="batch-notice" data-e2e="batch-notice">
          <svg
            class="batch-notice-icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <path d="M12 11v5M12 8h.01" />
          </svg>
          <span>{{ t('chunking.batchNotice') }}</span>
        </div>
      </div>
    </div>

    <!-- Chunks list -->
    <div class="chunk-results" data-e2e="chunk-results" v-if="pageChunks.length">
      <div class="ui-section-title chunk-summary" data-e2e="chunk-summary">
        {{ activeChunks.length }} {{ t('chunking.chunks') }}
      </div>
      <div class="chunk-list">
        <div
          class="chunk-card"
          data-e2e="chunk-card"
          v-for="(chunk, localIdx) in pagination.paginatedItems.value"
          :key="toGlobalIndex(localIdx)"
          :class="{ highlighted: hoveredChunkIdx === toGlobalIndex(localIdx) }"
          @mouseenter="onChunkHover(chunk, localIdx)"
          @mouseleave="onChunkLeave"
        >
          <div class="chunk-header">
            <span class="chunk-index" data-e2e="chunk-index"
              >#{{ toGlobalIndex(localIdx) + 1 }}</span
            >
            <span class="ui-chip chunk-meta" data-e2e="chunk-tokens" v-if="chunk.tokenCount">
              {{ chunk.tokenCount }} tokens
            </span>
            <span class="ui-chip chunk-meta" v-if="chunk.sourcePage">
              p.{{ chunk.sourcePage }}
            </span>
            <span
              v-if="chunk.modified"
              class="ui-chip ui-chip--label ui-chip--warning"
              data-e2e="chunk-modified"
            >
              {{ t('chunking.modified') }}
            </span>
            <span class="chunk-actions">
              <button
                v-if="editingIdx !== toGlobalIndex(localIdx)"
                type="button"
                class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm chunk-action"
                data-e2e="chunk-edit-btn"
                :title="t('chunking.edit')"
                :aria-label="t('chunking.edit')"
                @click.stop="startEdit(toGlobalIndex(localIdx), chunk.text)"
              >
                <svg
                  class="chunk-action-icon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.8"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path d="M4 20h4L19 9l-4-4L4 16v4Z" />
                  <path d="m13.5 6.5 4 4" />
                </svg>
              </button>
              <button
                type="button"
                class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm chunk-action chunk-action--danger"
                data-e2e="chunk-delete-btn"
                :title="t('chunking.delete')"
                :aria-label="t('chunking.delete')"
                @click.stop="confirmDelete(toGlobalIndex(localIdx))"
              >
                <svg
                  class="chunk-action-icon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.8"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  aria-hidden="true"
                >
                  <path
                    d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"
                  />
                </svg>
              </button>
            </span>
          </div>
          <div class="chunk-headings" v-if="chunk.headings.length">
            <span class="ui-chip chunk-heading" v-for="h in chunk.headings" :key="h">{{ h }}</span>
          </div>

          <!-- Edit mode -->
          <div v-if="editingIdx === toGlobalIndex(localIdx)" class="chunk-edit">
            <textarea
              ref="editTextarea"
              class="ui-textarea chunk-edit-textarea"
              data-e2e="chunk-edit-textarea"
              :aria-label="t('chunking.edit')"
              v-model="editText"
              rows="6"
            />
            <div class="chunk-edit-actions">
              <button
                type="button"
                class="ui-btn ui-btn--ghost ui-btn--sm"
                data-e2e="chunk-edit-cancel"
                @click="cancelEdit"
              >
                {{ t('chunking.cancel') }}
              </button>
              <button
                type="button"
                class="ui-btn ui-btn--sm"
                data-e2e="chunk-edit-save"
                :disabled="chunkingStore.saving"
                @click="saveEdit(toGlobalIndex(localIdx))"
              >
                {{ chunkingStore.saving ? t('chunking.saving') : t('chunking.save') }}
              </button>
            </div>
          </div>

          <!-- Read mode -->
          <div
            v-else
            class="chunk-text"
            data-e2e="chunk-text"
            @dblclick="startEdit(toGlobalIndex(localIdx), chunk.text)"
          >
            {{ chunk.text }}
          </div>
        </div>
      </div>
    </div>

    <!-- Delete confirmation dialog -->
    <div v-if="deleteConfirmIdx !== -1" class="chunk-confirm-overlay" data-e2e="chunk-confirm">
      <div class="chunk-confirm-dialog ui-pop" role="alertdialog" aria-modal="true">
        <p class="chunk-confirm-text">{{ t('chunking.deleteConfirm') }}</p>
        <div class="chunk-confirm-actions">
          <button
            type="button"
            class="ui-btn ui-btn--ghost ui-btn--sm"
            data-e2e="chunk-confirm-no"
            @click="deleteConfirmIdx = -1"
          >
            {{ t('chunking.cancel') }}
          </button>
          <button
            type="button"
            class="ui-btn ui-btn--danger ui-btn--sm"
            data-e2e="chunk-confirm-yes"
            :disabled="chunkingStore.deleting"
            @click="doDelete"
          >
            {{ chunkingStore.deleting ? t('chunking.deleting') : t('chunking.delete') }}
          </button>
        </div>
      </div>
    </div>

    <div
      class="ui-empty chunk-empty"
      v-if="!pageChunks.length && !chunkingStore.rechunking && deleteConfirmIdx === -1"
    >
      <p>
        {{ chunks.length ? t('chunking.noChunksOnPage') : t('chunking.noChunks') }}
      </p>
    </div>

    <!-- Pagination -->
    <PaginationBar
      :page="pagination.page.value"
      :page-count="pagination.pageCount.value"
      :page-size="pagination.pageSize.value"
      @update:page="pagination.goTo($event)"
      @update:page-size="pagination.setPageSize($event)"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed } from 'vue'
import { useChunkingStore } from '../store'
import { useAnalysisStore } from '@/features/analysis'
import { useI18n } from '../../../shared/i18n'
import { usePagination } from '../../../shared/composables/usePagination'
import { PaginationBar } from '../../../shared/ui'
import type { Chunk, ChunkBbox, ChunkingOptions } from '../../../shared/types'

const props = defineProps<{
  currentPage: number
  analysisId: string | null
  analysisStatus: string | null
  hasDocumentJson: boolean
  chunks: Chunk[]
}>()

const emit = defineEmits<{
  'highlight-bboxes': [bboxes: ChunkBbox[]]
}>()

const chunkingStore = useChunkingStore()
const analysisStore = useAnalysisStore()
const { t } = useI18n()

const configOpen = ref(true)

const options = reactive<Required<ChunkingOptions>>({
  chunker_type: 'hybrid',
  max_tokens: 512,
  merge_peers: true,
  repeat_table_header: true,
})

const canRechunk = computed(() => {
  return props.analysisStatus === 'COMPLETED' && props.hasDocumentJson
})

/** True when the analysis was batched (document_json unavailable). */
const isBatchedAnalysis = computed(() => {
  return props.analysisStatus === 'COMPLETED' && !props.hasDocumentJson
})

const activeChunks = computed(() => props.chunks.filter((c) => !c.deleted))
const pageChunks = computed(() =>
  activeChunks.value.filter((c) => c.sourcePage === props.currentPage),
)
const pagination = usePagination(pageChunks, { pageSize: 20 })

function toGlobalIndex(localIdx: number): number {
  const pageLocalIdx = (pagination.page.value - 1) * pagination.pageSize.value + localIdx
  const pageChunk = pageChunks.value[pageLocalIdx]
  return props.chunks.indexOf(pageChunk)
}

const deleteConfirmIdx = ref(-1)

function confirmDelete(chunkIndex: number) {
  deleteConfirmIdx.value = chunkIndex
}

async function doDelete() {
  if (!props.analysisId || deleteConfirmIdx.value === -1) return
  const chunks = await chunkingStore.deleteChunk(props.analysisId, deleteConfirmIdx.value)
  deleteConfirmIdx.value = -1
  analysisStore.updateChunks(chunks)
}

const editingIdx = ref(-1)
const editText = ref('')

function startEdit(idx: number, text: string) {
  editingIdx.value = idx
  editText.value = text
}

function cancelEdit() {
  editingIdx.value = -1
  editText.value = ''
}

async function saveEdit(chunkIndex: number) {
  if (!props.analysisId) return
  const allChunks = props.chunks
  const originalText = allChunks[chunkIndex]?.text
  if (editText.value === originalText) {
    cancelEdit()
    return
  }
  const chunks = await chunkingStore.updateChunkText(props.analysisId, chunkIndex, editText.value)
  analysisStore.updateChunks(chunks)
  cancelEdit()
}

const hoveredChunkIdx = ref(-1)

function onChunkHover(chunk: Chunk, localIdx: number) {
  hoveredChunkIdx.value = toGlobalIndex(localIdx)
  const pageBboxes = chunk.bboxes.filter((b) => b.page === props.currentPage)
  emit('highlight-bboxes', pageBboxes)
}

function onChunkLeave() {
  hoveredChunkIdx.value = -1
  emit('highlight-bboxes', [])
}

async function doRechunk() {
  if (!props.analysisId) return
  const chunks = await chunkingStore.rechunk(props.analysisId, { ...options })
  analysisStore.updateChunks(chunks)
}
</script>

<style scoped>
.chunk-panel {
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* --- Settings --- */
.chunk-config {
  flex-shrink: 0;
  border-bottom: 1px solid var(--border);
}

.config-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  height: 44px;
  padding: 0 16px;
  border: 0;
  background: none;
  color: var(--text-muted);
  font: inherit;
  cursor: pointer;
  transition: color var(--transition);
}

.config-toggle:hover {
  color: var(--text);
}

.config-toggle:hover .ui-section-title {
  color: var(--text-secondary);
}

.config-toggle:focus-visible {
  outline: none;
  box-shadow: inset var(--focus-ring);
}

.config-chevron {
  width: 14px;
  height: 14px;
  transition: transform 180ms var(--ease-out);
}

.config-chevron.open {
  transform: rotate(90deg);
}

.config-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 0 16px 16px;
}

.config-row .ui-label {
  margin-bottom: 5px;
}

/* Token counts are machine values. */
.config-input {
  font-family: var(--font-mono);
}

.config-toggle-row {
  display: flex;
  align-items: center;
  min-height: 28px;
}

.toggle-label {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
  user-select: none;
}

/* Visually hidden but still focusable: the switch below draws its state. */
.toggle-input {
  position: absolute;
  width: 0;
  height: 0;
  opacity: 0;
}

/* Same switch as the pipeline options: neutral off, accent on, white knob. */
.toggle-switch {
  position: relative;
  flex-shrink: 0;
  width: 30px;
  height: 18px;
  border-radius: var(--radius-pill);
  background: var(--text-faint);
  transition:
    background-color 160ms var(--ease-out),
    box-shadow var(--transition);
}

.toggle-switch::after {
  content: '';
  position: absolute;
  top: 2px;
  left: 2px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--on-accent);
  box-shadow: var(--shadow-sm);
  transition: transform 160ms var(--ease-out);
}

.toggle-input:checked + .toggle-switch {
  background: var(--accent);
}

.toggle-input:checked + .toggle-switch::after {
  transform: translateX(12px);
}

.toggle-input:focus-visible + .toggle-switch {
  box-shadow: var(--focus-ring);
}

.chunk-btn {
  width: 100%;
  margin-top: 4px;
}

/* Spinner in the button's own ink. */
.spinner-inline {
  width: 13px;
  height: 13px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

.batch-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--info-muted);
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.batch-notice-icon {
  flex-shrink: 0;
  width: 16px;
  height: 16px;
  margin-top: 1px;
  color: var(--info);
}

/* --- Results --- */
.chunk-results {
  flex: 1;
  min-height: 0;
  padding: 14px 16px;
  overflow-y: auto;
}

.chunk-summary {
  margin-bottom: 10px;
}

.chunk-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* A card per chunk; hovered, it turns amber like its boxes on the page. */
.chunk-card {
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-sm);
  cursor: default;
  transition:
    border-color var(--transition),
    background-color var(--transition),
    box-shadow var(--transition);
}

.chunk-card.highlighted {
  border-color: var(--chunk-highlight);
  background: var(--highlight-muted);
  box-shadow: 0 0 0 3px var(--highlight-ring);
}

.chunk-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  margin-bottom: 6px;
}

.chunk-index {
  margin-right: 2px;
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
}

.chunk-meta {
  height: 20px;
  padding: 0 7px;
  font-family: var(--font-mono);
  font-size: 11px;
}

.chunk-actions {
  display: inline-flex;
  gap: 2px;
  margin-left: auto;
}

/* Edit and delete show on hover of the card, or when reached by keyboard. */
.chunk-action {
  opacity: 0;
  transition:
    opacity var(--transition),
    background-color var(--transition),
    color var(--transition);
}

.chunk-card:hover .chunk-action,
.chunk-action:focus-visible {
  opacity: 1;
}

.chunk-action--danger:hover:not(:disabled) {
  background: var(--error-muted);
  color: var(--error);
}

.chunk-action-icon {
  width: 15px;
  height: 15px;
}

.chunk-headings {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-bottom: 8px;
}

.chunk-heading {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.chunk-text {
  max-height: 120px;
  overflow-y: auto;
  color: var(--text);
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
  cursor: text;
}

.chunk-edit {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.chunk-edit-textarea {
  font-size: 13px;
}

.chunk-edit-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.chunk-empty {
  flex: 1;
  justify-content: center;
}

/* --- Delete confirmation: a card over a veil of the page colour --- */
.chunk-confirm-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
}

.chunk-confirm-overlay::before {
  content: '';
  position: absolute;
  inset: 0;
  background: var(--bg);
  opacity: 0.72;
}

.chunk-confirm-dialog {
  position: relative;
  width: 90%;
  max-width: 300px;
  padding: 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  box-shadow: var(--shadow-lg);
}

.chunk-confirm-text {
  margin: 0 0 16px;
  color: var(--text);
  font-size: 13px;
  line-height: 1.5;
}

.chunk-confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

@media (prefers-reduced-motion: reduce) {
  .config-toggle,
  .config-chevron,
  .toggle-switch,
  .toggle-switch::after,
  .chunk-card,
  .chunk-action {
    transition: none;
  }
}
</style>
