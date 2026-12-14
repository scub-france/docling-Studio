<template>
  <div class="chat" data-e2e="chat-page">
    <header class="ui-page-header">
      <div class="ui-page-header__main">
        <div class="ui-eyebrow">
          <span>{{ t('nav.chat') }}</span>
          <template v-if="store.librarySize !== null">
            <span aria-hidden="true">·</span>
            <span>{{ t('chat.analysed', { documents: count(store.librarySize) }) }}</span>
          </template>
        </div>
        <h1 class="ui-title" data-e2e="chat-title">{{ title }}</h1>
      </div>
      <span v-if="model" class="chat-model" :title="t('chat.model')"><i />{{ model }}</span>
    </header>

    <div class="chat-body">
      <ChatRail
        :perimeter="perimeter"
        :turn="shownTurn"
        :locked="running"
        :focus="focus && focus.turnId === shownTurn?.id ? focus.n : null"
        @choose="choose"
        @cite="(n) => shownTurn && cite(shownTurn.id, n)"
      >
        <template #conversations>
          <ChatConversationList
            v-model:open="conversationsOpen"
            :conversations="store.conversations"
            :current-id="store.active?.conversation.id ?? null"
            :has-more="store.nextBefore !== null"
            @rename="store.rename"
            @remove="remove"
            @more="store.loadConversations(true)"
          />
        </template>
      </ChatRail>

      <section class="note" :aria-label="t('chat.note.label')">
        <div ref="scroll" class="note-scroll">
          <div class="note-in">
            <p v-if="store.error" class="note-error" role="alert" data-e2e="chat-error">
              {{ store.error }}
            </p>
            <ChatThread
              v-else-if="!store.loading"
              :turns="turns"
              :perimeter="perimeter"
              :shown-id="shownTurn?.id ?? null"
              :focus="focus"
              :busy="running"
              @cite="cite"
              @retry="retry"
              @show="(turnId) => (shownTurnId = turnId)"
            />
          </div>
        </div>

        <div class="note-foot">
          <p v-if="store.connectionLost" class="note-notice" role="alert" data-e2e="chat-lost">
            {{ t('chat.lost') }}
            <button
              type="button"
              class="ui-btn ui-btn--sm"
              data-e2e="chat-reconnect"
              @click="store.reload()"
            >
              {{ t('chat.turn.retry') }}
            </button>
          </p>
          <p
            v-if="store.refusal"
            class="note-notice"
            role="alert"
            :data-code="store.refusal.code ?? undefined"
            data-e2e="chat-refusal"
          >
            {{ refusalText }}
          </p>
          <AskComposer
            :scope="null"
            :running="running"
            :disabled="store.loading || Boolean(store.error)"
            :placeholder="t('chat.placeholder')"
            :hooks="COMPOSER_HOOKS"
            @ask="ask"
            @stop="store.stop()"
          >
            <template #scope>
              <div class="note-scope">
                <ChatPerimeterMenu
                  :current="perimeter"
                  :disabled="running"
                  variant="sentence"
                  @choose="choose"
                />
                <span class="scope-note">
                  {{
                    t(
                      perimeter.perimeter.kind === 'document'
                        ? 'chat.perimeter.noteDocument'
                        : 'chat.perimeter.noteRanked',
                    )
                  }}
                </span>
              </div>
            </template>
          </AskComposer>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The Chat tab: a rail (the conversations, the perimeter, the result of a
 * turn as a score) and the note (the thread, and where a question is
 * written). What belongs to this screen only lives here and is handed down:
 * which turn the rail shows, the citation in focus, the list folded or not,
 * and the perimeter of a conversation that has no question yet.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { AskComposer } from '@/features/ask'
import { useI18n } from '@/shared/i18n'
import { ROUTES } from '@/shared/routing/names'
import { LIBRARY } from '../perimeter'
import { useChatWords } from '../words'
import { useChatStore } from '../store'
import type { PerimeterChoice } from '../types'
import ChatConversationList from './ChatConversationList.vue'
import ChatPerimeterMenu from './ChatPerimeterMenu.vue'
import ChatRail from './ChatRail.vue'
import ChatThread from './ChatThread.vue'

const props = defineProps<{
  /** The conversation of the address; none for a new one. */
  conversationId?: string
}>()

const COMPOSER_HOOKS = { input: 'chat-composer-input', run: 'chat-run', stop: 'chat-stop' }

const store = useChatStore()
const router = useRouter()
const { t } = useI18n()
const { count } = useChatWords()

const conversationsOpen = ref(false)
/** The turn the rail shows; the last one unless another was picked. */
const shownTurnId = ref<string | null>(null)
const focus = ref<{ turnId: string; n: number } | null>(null)
/** What a conversation not started yet will be asked over. */
const draft = ref<PerimeterChoice>({ perimeter: LIBRARY, label: '', size: null })
const scroll = ref<HTMLElement | null>(null)

const turns = computed(() => store.active?.turns ?? [])
const running = computed(() => store.runningTurn !== null)
const shownTurn = computed(
  () =>
    turns.value.find((turn) => turn.id === shownTurnId.value) ??
    turns.value[turns.value.length - 1] ??
    null,
)
const perimeter = computed<PerimeterChoice>(() => {
  if (store.perimeter) return store.perimeter
  const library = draft.value.perimeter.kind === 'library'
  return library ? { ...draft.value, size: store.librarySize } : draft.value
})
const title = computed(() => store.active?.conversation.title || t('chat.conversations.new'))
const model = computed(() => turns.value[turns.value.length - 1]?.modelId ?? null)

/** A refusal in the reader's language when it has a code we know, else as the server said it. */
const refusalText = computed(() => {
  const refusal = store.refusal
  if (!refusal?.code) return refusal?.message ?? ''
  const key = `chat.refusal.${refusal.code}${refusal.reason ? `.${refusal.reason}` : ''}`
  const text = t(key)
  return text === key ? refusal.message : text
})

function resetView(): void {
  shownTurnId.value = null
  focus.value = null
}

/** A first question opens the conversation and gives it its address. */
async function ask(question: string): Promise<void> {
  resetView()
  if (!store.active) {
    const id = await store.create(perimeter.value)
    if (!id) return
    await router.replace({ name: ROUTES.CHAT, params: { conversationId: id } })
  }
  await store.ask(question)
}

function retry(turnId: string): void {
  resetView()
  void store.retry(turnId)
}

function choose(choice: PerimeterChoice): void {
  if (store.active) void store.setPerimeter(choice)
  else draft.value = choice
}

/** Point at a citation: its turn comes to the rail. Pointing at it again lets go. */
function cite(turnId: string, n: number): void {
  const same = focus.value?.turnId === turnId && focus.value.n === n
  focus.value = same ? null : { turnId, n }
  shownTurnId.value = turnId
}

async function remove(id: string): Promise<void> {
  const current = store.active?.conversation.id === id
  await store.remove(id)
  if (current && !store.active) await router.replace({ name: ROUTES.CHAT })
}

watch(
  () => props.conversationId,
  (id) => {
    resetView()
    if (id) void store.open(id)
    else {
      store.close()
      draft.value = { perimeter: LIBRARY, label: '', size: null }
    }
  },
  { immediate: true },
)

// A conversation opens on its last turn, and the turn that runs stays in view as it grows.
watch(
  () => [store.loading, turns.value.length, store.runningTurn?.lastEventId],
  () => void nextTick(() => scroll.value?.scrollTo?.({ top: scroll.value.scrollHeight })),
)

onMounted(() => {
  void store.loadConversations()
  void store.loadLibrary()
})
// Leaving the tab stops listening; the turn goes on, and is found again on return.
onBeforeUnmount(() => store.close())
</script>

<style scoped>
.chat {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}
.chat-body {
  display: flex;
  min-height: 0;
  flex: 1;
  overflow: hidden;
}
.chat-model {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  color: var(--text-muted);
  font:
    500 11px/1 var(--font-mono),
    monospace;
  white-space: nowrap;
}
.chat-model i {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: var(--success);
  box-shadow: 0 0 0 3px var(--success-muted);
}
/* The note: the thread at the centre, under a wash of the highlighters. */
.note {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  background:
    radial-gradient(
      90% 240px at 70% -80px,
      rgba(255, 225, 77, 0.22),
      rgba(255, 158, 196, 0.1) 45%,
      transparent 75%
    ),
    var(--bg-surface);
}
.note-scroll {
  min-height: 0;
  flex: 1;
  overflow-x: hidden;
  overflow-y: auto;
}
.note-in {
  display: flex;
  min-height: 100%;
  max-width: 900px;
  box-sizing: border-box;
  flex-direction: column;
  margin: 0 auto;
  padding: 24px 28px 20px;
}
.note-foot {
  width: 100%;
  max-width: 900px;
  flex: none;
  box-sizing: border-box;
  margin: 0 auto;
  padding: 0 14px;
}
.note-error,
.note-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0 16px 8px;
  color: var(--error);
  font-size: 13px;
}
.note-error {
  padding: 0;
}
.note-scope {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}
.scope-note {
  min-width: 0;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
