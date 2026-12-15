<template>
  <div class="convs">
    <div class="convs-head">
      <button
        type="button"
        class="convs-toggle"
        :aria-expanded="open"
        :aria-controls="listId"
        data-e2e="chat-conversations-toggle"
        @click="emit('update:open', !open)"
      >
        <svg class="ui-icon ui-icon--15 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M20 15a2 2 0 0 1-2 2H9l-5 4V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2z" />
        </svg>
        {{ t('chat.conversations.title') }}
        <span class="ui-mono convs-count">{{ conversations.length }}{{ hasMore ? '+' : '' }}</span>
        <svg class="ui-icon ui-icon--13 convs-chev" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>
      <RouterLink
        :to="{ name: ROUTES.CHAT }"
        class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
        :aria-label="t('chat.conversations.new')"
        :title="t('chat.conversations.new')"
        data-e2e="chat-new"
      >
        <svg class="ui-icon ui-icon--15" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
      </RouterLink>
    </div>

    <ol v-if="open" :id="listId" class="convs-list" @keydown="onArrows">
      <li v-if="!conversations.length" class="convs-empty">{{ t('chat.conversations.empty') }}</li>
      <li
        v-for="item in conversations"
        :key="item.id"
        class="conv"
        :class="{ 'conv--current': item.id === currentId }"
      >
        <form v-if="renaming === item.id" class="conv-rename" @submit.prevent="rename(item)">
          <input
            ref="field"
            v-model="title"
            class="ui-input conv-input"
            maxlength="120"
            :aria-label="t('chat.conversations.rename')"
            data-e2e="chat-rename-input"
            @keydown.esc.stop.prevent="renaming = null"
            @blur="renaming = null"
          />
        </form>
        <template v-else>
          <RouterLink
            :to="{ name: ROUTES.CHAT, params: { conversationId: item.id } }"
            class="conv-link"
            :aria-current="item.id === currentId ? 'page' : undefined"
            :title="item.title"
            :data-id="item.id"
            data-e2e="chat-conversation"
          >
            <span class="conv-title">{{ item.title || t('chat.conversations.untitled') }}</span>
            <span
              v-if="item.runningTurnId"
              class="conv-running"
              :title="t('chat.conversations.running')"
            >
              <span class="ui-sr-only">{{ t('chat.conversations.running') }}</span>
            </span>
            <span class="ui-mono conv-date">{{ formatRelativeTime(item.updatedAt, locale) }}</span>
          </RouterLink>
          <!-- The two things done to a conversation, on the one that is open. -->
          <template v-if="item.id === currentId">
            <button
              type="button"
              class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :aria-label="t('chat.conversations.rename')"
              :title="t('chat.conversations.rename')"
              data-e2e="chat-rename"
              @click="startRename(item)"
            >
              <svg class="ui-icon ui-icon--13" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4" />
              </svg>
            </button>
            <button
              type="button"
              class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm"
              :aria-label="t('chat.conversations.delete')"
              :title="t('chat.conversations.delete')"
              data-e2e="chat-delete"
              @click="remove(item)"
            >
              <TrashIcon class="conv-trash" />
            </button>
          </template>
        </template>
      </li>
      <li v-if="hasMore">
        <button
          type="button"
          class="conv-more"
          data-e2e="chat-conversations-more"
          @click="emit('more')"
        >
          {{ t('chat.conversations.more') }}
        </button>
      </li>
    </ol>
  </div>
</template>

<script setup lang="ts">
/**
 * The conversations, as one folded row at the top of the rail. Unfolded,
 * each is a row that opens it; the one on screen can be renamed and deleted.
 */
import { nextTick, ref, useId } from 'vue'
import { RouterLink } from 'vue-router'
import { appLocale as locale } from '@/shared/appConfig'
import { formatRelativeTime } from '@/shared/format'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { TrashIcon } from '@/shared/ui/icons'
import type { ConversationSummary } from '../types'

defineProps<{
  conversations: ConversationSummary[]
  /** The conversation on screen, if any. */
  currentId: string | null
  open: boolean
  /** Older conversations are not listed yet. */
  hasMore: boolean
}>()
const emit = defineEmits<{
  'update:open': [open: boolean]
  rename: [id: string, title: string]
  remove: [id: string]
  more: []
}>()

const { t } = useI18n()
const listId = useId()
const renaming = ref<string | null>(null)
const title = ref('')
const field = ref<HTMLInputElement[]>([])

function startRename(item: ConversationSummary): void {
  title.value = item.title
  renaming.value = item.id
  void nextTick(() => field.value[0]?.select())
}

function rename(item: ConversationSummary): void {
  const next = title.value.trim()
  renaming.value = null
  if (next && next !== item.title) emit('rename', item.id, next)
}

function remove(item: ConversationSummary): void {
  if (window.confirm(t('chat.conversations.deleteConfirm'))) emit('remove', item.id)
}

/** Up and down move from one conversation to the next, as in a list. */
function onArrows(event: KeyboardEvent): void {
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
  const list = event.currentTarget as HTMLElement
  const links = Array.from(list.querySelectorAll<HTMLElement>('.conv-link, .conv-more'))
  const index = links.indexOf(document.activeElement as HTMLElement)
  if (index < 0) return
  event.preventDefault()
  links[(index + (event.key === 'ArrowDown' ? 1 : links.length - 1)) % links.length].focus()
}
</script>

<style scoped>
.convs {
  flex: none;
  border-bottom: 1px solid var(--border);
}
.convs-head {
  display: flex;
  height: 44px;
  align-items: center;
  gap: 4px;
  padding: 0 8px;
}
.convs-toggle {
  display: flex;
  min-width: 0;
  height: 32px;
  flex: 1;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
  border: 0;
  border-radius: var(--radius);
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--transition);
}
.convs-toggle:hover {
  background: var(--bg-elevated);
}
.convs-toggle:focus-visible,
.conv-link:focus-visible,
.conv-more:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
.convs-count {
  color: var(--text-muted);
  font-weight: 500;
}
.convs-chev {
  margin-left: auto;
  color: var(--text-muted);
  transition: transform 180ms var(--ease-out);
}
.convs-toggle[aria-expanded='true'] .convs-chev {
  transform: rotate(180deg);
}
.convs-list {
  max-height: min(280px, 36vh);
  margin: 0;
  padding: 0 8px 8px;
  overflow-y: auto;
  list-style: none;
}
.convs-empty {
  padding: 4px 8px 6px;
  color: var(--text-muted);
  font-size: 12px;
}
.conv {
  display: flex;
  min-height: 34px;
  align-items: center;
  gap: 2px;
  border-radius: var(--radius);
  transition: background-color var(--transition);
}
.conv:hover,
.conv--current {
  background: var(--bg-elevated);
}
/* The whole row opens the conversation. */
.conv-link {
  display: flex;
  min-width: 0;
  min-height: 34px;
  flex: 1;
  box-sizing: border-box;
  align-items: center;
  gap: 10px;
  padding: 5px 8px;
  border-radius: var(--radius);
  color: var(--text);
  text-decoration: none;
}
.conv-title {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conv--current .conv-title {
  font-weight: 600;
}
.conv-date {
  flex: none;
  color: var(--text-muted);
  font-size: 11px;
}
/* A turn runs in it: a dot, named for a screen reader. */
.conv-running {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: var(--accent);
}
.conv-trash {
  width: 13px;
  height: 13px;
}
.conv-rename {
  display: flex;
  flex: 1;
  padding: 2px;
}
.conv-input {
  width: 100%;
  height: 30px;
  font-size: 13px;
}
.conv-more {
  width: 100%;
  min-height: 30px;
  padding: 0 8px;
  border: 0;
  border-radius: var(--radius);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.conv-more:hover {
  background: var(--bg-elevated);
  color: var(--text);
}
@media (prefers-reduced-motion: reduce) {
  .convs-toggle,
  .convs-chev,
  .conv {
    transition: none;
  }
}
</style>
