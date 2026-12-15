<template>
  <div class="miss" data-e2e="chat-not-found">
    <p class="miss-title">{{ t('chat.notFound.title') }}</p>
    <p class="miss-lead">{{ t('chat.notFound.read') }}</p>
    <ul class="miss-list">
      <li
        v-for="document in sources?.byDocument ?? []"
        :key="document.documentId"
        class="miss-row"
        :style="documentPenStyle(document.label)"
        :data-label="document.label"
        data-e2e="chat-not-found-document"
      >
        <span class="ui-mono miss-mark">{{ document.label }}</span>
        <span class="miss-name">{{ titleOf(document.documentId) }}</span>
        <span class="ui-mono miss-count">
          {{
            plural('chat.notFound.coverage', document.sectionsTotal, {
              read: document.sectionsRead,
              percent: document.percent,
            })
          }}
        </span>
      </li>
      <li v-for="document in skipped" :key="document.documentId" class="miss-row">
        <span class="miss-name">{{ document.title }}</span>
        <span class="miss-count">{{ t(`chat.skipped.${document.reason}`) }}</span>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
/**
 * A turn that did not find: said as an outcome, with what was read of each
 * document, so the reader knows how far the "no" goes.
 */
import { useI18n } from '@/shared/i18n'
import { documentPenStyle } from '../colours'
import { useChatWords } from '../words'
import type { ChatSources, DocumentCandidate, SkippedDocument } from '../types'

const props = defineProps<{
  sources: ChatSources | null
  documents: readonly DocumentCandidate[]
  skipped: readonly SkippedDocument[]
}>()
const { t } = useI18n()
const { plural } = useChatWords()

const titleOf = (documentId: string): string =>
  props.documents.find((document) => document.documentId === documentId)?.title ?? ''
</script>

<style scoped>
.miss {
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-elevated);
}
.miss-title {
  margin: 0;
  color: var(--text);
  font-size: 15px;
  font-weight: 600;
}
.miss-lead {
  margin: 4px 0 10px;
  color: var(--text-secondary);
  font-size: 13px;
}
.miss-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.miss-row {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.miss-mark {
  display: inline-flex;
  width: 30px;
  height: 20px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: var(--pen);
  color: var(--pen-ink);
  font-size: 11px;
  font-weight: 600;
}
.miss-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.miss-count {
  flex: none;
  color: var(--text-muted);
  font-size: 12px;
}
</style>
