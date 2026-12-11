<template>
  <section
    class="editor-drawer editor-drawer--right"
    :aria-label="t('analysisEditor.historyTitle')"
    data-e2e="analysis-edit-history"
  >
    <header class="drawer-head">
      <h2 class="ui-section-title">{{ t('analysisEditor.historyTitle') }}</h2>
      <button
        type="button"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        data-e2e="analysis-editor-history-close"
        :aria-label="t('analysisEditor.closeHistory')"
        @click="emit('close')"
      >
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </header>
    <div class="drawer-body">
      <p v-if="history.length && !canChange" class="history-note">
        {{ t('analysisEditor.resolveDraftFirst') }}
      </p>
      <p v-if="!history.length" class="history-empty">{{ t('analysisEditor.historyEmpty') }}</p>
      <ol class="history-list">
        <li
          v-for="entry in newestFirst"
          :key="entry.id"
          class="history-entry"
          :class="{ 'history-entry--reverted': entry.active === false }"
        >
          <div class="history-text">
            <span class="history-title">{{ title(entry) }}</span>
            <span v-if="summary(entry)" class="history-sub">{{ summary(entry) }}</span>
            <span class="history-meta">
              #{{ entry.sequence }} ·
              <time :datetime="entry.createdAt">{{ formatDate(entry.createdAt) }}</time>
              <template v-if="entry.active !== null">
                ·
                <span :class="entry.active ? 'status-active' : 'status-reverted'">{{
                  entry.active ? t('analysisEditor.activeEdit') : t('analysisEditor.revertedEdit')
                }}</span>
              </template>
            </span>
          </div>
          <button
            v-if="entry.active !== null"
            type="button"
            class="ui-btn ui-btn--sm history-toggle"
            :data-e2e="`analysis-editor-history-toggle-${entry.sequence}`"
            :disabled="!canChange"
            :aria-label="
              entry.active
                ? t('analysisEditor.revertEditNumber', { n: entry.sequence })
                : t('analysisEditor.reapplyEditNumber', { n: entry.sequence })
            "
            :title="canChange ? undefined : t('analysisEditor.resolveDraftFirst')"
            @click="emit('setActive', entry.sequence, !entry.active)"
          >
            {{ entry.active ? t('analysisEditor.revertEdit') : t('analysisEditor.reapplyEdit') }}
          </button>
        </li>
      </ol>
    </div>
  </section>
</template>

<script setup lang="ts">
/** The saved edits of the analysis, newest first, each one revertible or reapplicable. */
import { computed } from 'vue'
import { useI18n } from '../../../shared/i18n'
import type { AnalysisEditHistoryEntry } from '../types'
import { columnName, slotName } from '../tableGrid'

const props = defineProps<{
  history: AnalysisEditHistoryEntry[]
  /** Saved edits can be toggled only with no draft pending and nothing saving. */
  canChange: boolean
  /** Short text of an element still in the document, to name what an edit touched. */
  labelOf: (elementId: string) => string | null
}>()

const emit = defineEmits<{
  setActive: [sequence: number, active: boolean]
  close: []
}>()

const { t } = useI18n()
const newestFirst = computed(() => [...props.history].reverse())

function excerpt(value: unknown, max = 60): string {
  const flat = String(value ?? '')
    .replace(/\s+/g, ' ')
    .trim()
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat
}

/** The translated command type, or the raw type when no translation exists. */
function title(entry: AnalysisEditHistoryEntry): string {
  if (entry.commandType === 'setCommandActive') {
    const verb = entry.payload.active ? t('analysisEditor.reapplied') : t('analysisEditor.reverted')
    return `${verb} #${String(entry.payload.targetSequence)}`
  }
  const key = `analysisEditor.commandType.${entry.commandType}`
  const label = t(key)
  return label === key ? entry.commandType : label
}

/** What the edit did, in a few words: the new text, the level, how many elements. */
function summary(entry: AnalysisEditHistoryEntry): string {
  const payload = entry.payload
  switch (entry.commandType) {
    case 'replaceText':
      return t('analysisEditor.history.text', { text: excerpt(payload.text) })
    case 'setHeadingLevel': {
      const level = Number(payload.level)
      if (level === -1) return t('analysisEditor.bodyText')
      if (level === 0) return t('analysisEditor.titleText')
      return t('analysisEditor.history.level', { n: level })
    }
    case 'mergeText':
    case 'deleteElements':
      return Array.isArray(payload.elementIds)
        ? t('analysisEditor.history.elements', { n: payload.elementIds.length })
        : ''
    case 'editTable': {
      const key = `tableEditor.history.${String(payload.operation)}`
      const label = t(key, {
        cell:
          typeof payload.row === 'number' && typeof payload.col === 'number'
            ? slotName({ row: payload.row, col: payload.col })
            : '',
        row: typeof payload.row === 'number' ? payload.row + 1 : '',
        col: typeof payload.col === 'number' ? columnName(payload.col) : '',
        text: excerpt(payload.text),
      })
      return label === key ? t('analysisEditor.structuralChange') : label
    }
    case 'deleteElement':
    case 'moveElement': {
      const label = typeof payload.elementId === 'string' ? props.labelOf(payload.elementId) : null
      return label ? excerpt(label) : t('analysisEditor.structuralChange')
    }
    default:
      return ''
  }
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'short', timeStyle: 'short' }).format(
    new Date(value),
  )
}
</script>

<style scoped>
.editor-drawer {
  position: relative;
  z-index: 8;
  display: flex;
  flex: none;
  width: 340px;
  max-width: 100%;
  box-sizing: border-box;
  flex-direction: column;
  background: var(--bg-surface);
}
.editor-drawer--right {
  border-left: 1px solid var(--border);
}
/* Narrow screens: the drawer covers the page instead of squeezing it. */
@media (max-width: 960px) {
  .editor-drawer--right {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    box-shadow: var(--shadow-lg);
  }
}
.drawer-head {
  display: flex;
  height: 48px;
  flex: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: space-between;
  padding: 0 10px 0 18px;
  border-bottom: 1px solid var(--border);
}
.drawer-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 6px 18px 18px;
}
.history-note {
  margin: 12px 0 4px;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  font-size: 13px;
}
.history-empty {
  margin: 12px 0 0;
  color: var(--text-secondary);
  font-size: 13px;
}
.history-list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.history-entry {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}
.history-entry:last-child {
  border-bottom: 0;
}
.history-text {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 2px;
}
.history-title {
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}
.history-entry--reverted .history-title {
  color: var(--text-secondary);
  text-decoration: line-through;
}
.history-sub {
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.history-meta {
  color: var(--text-muted);
  font: 12px var(--font-mono);
}
.status-active {
  color: var(--success);
  font-weight: 500;
}
.history-toggle {
  flex: none;
}
</style>
